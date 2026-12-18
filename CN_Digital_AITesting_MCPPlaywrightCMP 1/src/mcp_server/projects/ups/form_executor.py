"""
UpsFormExecutor — Ups 平台表单执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    Ups 项目的 form template 隔离在 projects/ups/templates/。
    修改 Ups template 不影响 Flow / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 FormExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "ups" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Ups 专属 template + 共享 UI helpers (Plan-B: Chained Locators)
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "form_template.py.tpl"
# Plan-B: prepend shared UI helpers (label-less switch locator) so the
# _locate_switch_by_container_anchor helper is available in the trimmed
# sample_code when toggle action is routed. Same pattern as page_executor.py.
# B2: Prepend shared UI helpers (radio/checkbox 统一选中态判定 _is_choice_checked)
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_ups_form_executor_sample_code(intent_json: str,
                                             semantic_snapshot: dict = None) -> str:
    """构建 Ups form executor 的全量 sample_code（fallback）。"""
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_intent)

    import json as _json_mod
    snapshot_json = _json_mod.dumps(semantic_snapshot or {})
    safe_snapshot = snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    return code.replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snapshot)


# ============================================================
# 2. 从 template 计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS
# ============================================================

_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

# 9 个 action 起始行
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "fill":')
_CLEAR_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "clear":')
_SELECT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "select":')
_SUBMIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "submit":')
_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "click":')
_TOGGLE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "toggle":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_UPLOAD_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "upload":')
_KEYBOARD_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "keyboard":')
_ELSE_START = next(
    i for i, line in enumerate(_TEMPLATE_LINES)
    if i > _KEYBOARD_START and line == 'else:'
)

# 14 个原有 helper + 2 个 P-Modal 防误关 helper + 6 个 UPS 专用 helper
# Plan-B: + 3 shared helpers + 6 action builders from shared_ui_helpers.py.tpl
#   _wait_for_content_ready — currently unused by form actions (kept for parity)
#   _locate_switch_by_container_anchor — used by toggle action (Plan-B)
#   _toggle_switch_via_chained_locator — toggle:switch builder
#   _toggle_radio_in_container_via_chained_locator — select:radio with container_anchor
#   _toggle_checkbox_in_container_via_chained_locator — select:checkbox with container_anchor
#   _select_option_in_dropdown_via_chained_locator — select:dropdown with container_anchor
#   _click_icon_in_row_via_chained_locator — click:icon with container_anchor
#   _click_stepper_step_via_chained_locator — click:stepper with container_anchor
#   _verify_cell_in_column_via_chained_locator — verify:cell with container_anchor
_ALL_HELPERS = [
    # Plan-B shared helpers
    '_wait_for_content_ready',
    '_locate_switch_by_container_anchor',
    '_toggle_switch_via_chained_locator',
    # Plan-B action builders (6 scenarios)
    '_toggle_radio_in_container_via_chained_locator',
    '_toggle_checkbox_in_container_via_chained_locator',
    '_select_option_in_dropdown_via_chained_locator',
    '_click_icon_in_row_via_chained_locator',
    '_click_stepper_step_via_chained_locator',
    '_verify_cell_in_column_via_chained_locator',
    '_locate_form',
    '_locate_input',
    '_resolve_input',  # P1-推广: 懒打分定位 input（_locate_input 调用）
    '_is_inside_modal_el',  # P1-推广: modal 内判断（_resolve_input 调用）
    '_locate_select',
    '_locate_select_inner',
    '_select_option',
    '_try_dismiss_modal_and_locate',
    '_locate_button',
    '_locate_radio_or_checkbox',
    '_locate_form_item',
    '_normalize_text',
    '_text_visible_in_scope',
    '_collect_dropdown_options',
    '_field_exists_in_form',
    '_normalize_keyboard_key',
    # P-Modal: 防误关 modal（ant-modal/el-dialog 通用）
    '_modal_is_open',
    '_safe_escape_for_dropdown',
    # UPS: Filter 手风琴 / dialog 作用域 / filterable 下拉 / operation-status switch
    '_ups_norm_text',
    '_ups_section_matches',
    '_locate_ups_submenu_section',
    '_locate_ups_scoped_root',
    '_ups_type_filterable',
    '_locate_ups_operation_switch',
    '_locate_ups_filter_checkbox',
    '_ups_scroll_in_filter_panel',
    '_ups_click_filter_checkbox',
    '_ups_want_checked',
    # B2: 共享 helper（radio/checkbox 统一选中态判定）
    '_is_choice_checked',
]

# 9 个 ACTION_BLOCK（首行归一化为 if）
_FORM_ACTION_FILL = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_FILL_START:_CLEAR_START])
)
_FORM_ACTION_CLEAR = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLEAR_START:_SELECT_START])
)
_FORM_ACTION_SELECT = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_SELECT_START:_SUBMIT_START])
)
_FORM_ACTION_SUBMIT = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_SUBMIT_START:_CLICK_START])
)
_FORM_ACTION_CLICK = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLICK_START:_TOGGLE_START])
)
_FORM_ACTION_TOGGLE = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_TOGGLE_START:_VERIFY_START])
)
_FORM_ACTION_VERIFY = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_VERIFY_START:_UPLOAD_START])
)
_FORM_ACTION_UPLOAD = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_UPLOAD_START:_KEYBOARD_START])
)
_FORM_ACTION_KEYBOARD = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_KEYBOARD_START:_ELSE_START])
)

# FALLBACK
_FORM_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

# 每个 action 需要的 helper 列表（含间接依赖）
_ACTION_HELPER_NAMES = {
    'fill': [
        '_locate_form', '_locate_input',
        '_resolve_input', '_is_inside_modal_el',
        '_locate_ups_submenu_section',
        '_ups_norm_text', '_ups_section_matches',
        '_modal_is_open', '_safe_escape_for_dropdown',
    ],
    'clear': [
        '_locate_form', '_locate_input', '_resolve_input', '_is_inside_modal_el', '_modal_is_open',
        '_locate_ups_submenu_section', '_ups_norm_text', '_ups_section_matches',
    ],
    'select': [
        '_locate_form', '_locate_input', '_resolve_input', '_is_inside_modal_el',
        '_locate_select',
        '_locate_select_inner', '_select_option', '_locate_radio_or_checkbox',
        '_ups_norm_text', '_ups_section_matches',
        '_locate_ups_submenu_section', '_locate_ups_scoped_root',
        '_ups_type_filterable', '_locate_ups_operation_switch', '_locate_ups_filter_checkbox',
        '_ups_scroll_in_filter_panel', '_ups_click_filter_checkbox',
        '_modal_is_open', '_safe_escape_for_dropdown',
        # Plan-B: select:radio / select:checkbox / select:dropdown with container_anchor
        '_toggle_radio_in_container_via_chained_locator',
        '_toggle_checkbox_in_container_via_chained_locator',
        '_select_option_in_dropdown_via_chained_locator',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    'submit': [
        '_locate_form', '_try_dismiss_modal_and_locate', '_locate_button',
    ],
    'click': [
        '_locate_form', '_locate_input', '_resolve_input', '_is_inside_modal_el',
        '_modal_is_open',
        '_locate_ups_submenu_section', '_ups_norm_text', '_ups_section_matches',
        '_try_dismiss_modal_and_locate', '_locate_button',
        # P-Fix-Case1Step9: click+dropdown 类型需要 _locate_select 及其依赖
        '_locate_select', '_locate_select_inner', '_select_option', '_locate_radio_or_checkbox',
        '_safe_escape_for_dropdown',
        # Plan-B: click:icon / click:stepper with container_anchor
        '_click_icon_in_row_via_chained_locator',
        '_click_stepper_step_via_chained_locator',
    ],
    'toggle': [
        '_locate_form',
        '_ups_norm_text', '_ups_section_matches',
        '_locate_ups_operation_switch', '_locate_ups_submenu_section',
        '_locate_ups_filter_checkbox', '_ups_scroll_in_filter_panel',
        '_ups_click_filter_checkbox', '_ups_want_checked',
        # Plan-B: shared switch locator for label-less controls
        '_locate_switch_by_container_anchor',
        '_toggle_switch_via_chained_locator',
        '_toggle_checkbox_in_container_via_chained_locator',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    'verify': [
        '_locate_form', '_locate_input', '_resolve_input', '_is_inside_modal_el',
        '_locate_select', '_locate_select_inner',
        '_locate_button', '_locate_radio_or_checkbox', '_locate_form_item',
        '_text_visible_in_scope', '_normalize_text',
        '_collect_dropdown_options', '_field_exists_in_form',
        '_locate_ups_submenu_section', '_locate_ups_operation_switch',
        '_locate_ups_scoped_root', '_locate_ups_filter_checkbox',
        '_ups_norm_text', '_ups_section_matches',
        '_modal_is_open', '_safe_escape_for_dropdown',
        # Plan-B: verify:cell with container_anchor
        '_verify_cell_in_column_via_chained_locator',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    'upload': ['_locate_form'],
    'keyboard': [
        '_locate_form', '_locate_input', '_resolve_input', '_is_inside_modal_el', '_modal_is_open',
        '_locate_ups_submenu_section', '_normalize_keyboard_key',
        '_ups_norm_text', '_ups_section_matches',
    ],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，不依赖公用 FormExecutor
# ============================================================

class UpsFormExecutor(ExecutorBase):
    """Ups form executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'ups_form'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'fill': _FORM_ACTION_FILL,
        'clear': _FORM_ACTION_CLEAR,
        'select': _FORM_ACTION_SELECT,
        'submit': _FORM_ACTION_SUBMIT,
        'click': _FORM_ACTION_CLICK,
        'toggle': _FORM_ACTION_TOGGLE,
        'verify': _FORM_ACTION_VERIFY,
        'upload': _FORM_ACTION_UPLOAD,
        'keyboard': _FORM_ACTION_KEYBOARD,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _FORM_ACTION_FALLBACK


UpsFormExecutor.register()
