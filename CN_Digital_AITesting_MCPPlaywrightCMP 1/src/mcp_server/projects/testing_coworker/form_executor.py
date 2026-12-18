"""
TestingCoworkerFormExecutor — Testing Coworker 平台表单执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    Testing Coworker 项目的 form template 隔离在 projects/testing_coworker/templates/。
    修改 Testing Coworker template 不影响 Flow / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 FormExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "testing_coworker" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Testing Coworker 专属 template + 共享 UI helpers (Plan-B: Chained Locators)
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "form_template.py.tpl"
# Plan-B: prepend shared UI helpers (label-less switch locator) so the
# _locate_switch_by_container_anchor helper is available in the trimmed
# sample_code when toggle action is routed. Same pattern as page_executor.py.
# B2: Prepend shared UI helpers (radio/checkbox 统一选中态判定 _is_choice_checked)
# 注意：testing_coworker form_template 原有自己的 _is_choice_checked 定义（逻辑较完整），
# shared prepend 后 Python 后定义覆盖前定义；为避免重复，已删除 template 内本地定义。
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_testing_coworker_form_executor_sample_code(intent_json: str,
                                             semantic_snapshot: dict = None) -> str:
    """构建 Testing Coworker form executor 的全量 sample_code（fallback）。"""
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_intent)

    # P1: Inject semantic_snapshot for fast-path form location
    # The snapshot provides project-specific selectors that bypass the 6-layer fallback cascade.
    # If no snapshot is defined, _semantic_snapshot is an empty dict and the fast-path is skipped.
    if semantic_snapshot is None:
        try:
            import json as _snap_json
            _intent = _snap_json.loads(intent_json)
            _project = _intent.get("project", "testing_coworker")
            from ...config_loader import get_semantic_snapshot
            semantic_snapshot = get_semantic_snapshot(_project)
        except Exception:
            semantic_snapshot = {}

    import json as _json_mod
    snapshot_json = _json_mod.dumps(semantic_snapshot or {}, ensure_ascii=False)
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

# 14 个原有 helper + 2 个 P-Modal 防误关 helper + 2 个 P1 懒打分 helper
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
    '_normalize_field_label',
    '_normalize_placeholder_label',
    '_try_reveal_conditional_select_row',
    '_locate_select_by_placeholder',
    '_locate_visible_modal_scope',
    '_locate_topmost_modal_form',
    '_pin_form_to_modal_if_open',
    '_accept_select_in_modal_scope',
    '_locate_input',
    '_resolve_input',  # P1-推广: 懒打分定位 input（_locate_input 调用）
    '_is_inside_modal_el',  # P1-推广: modal 内判断（_resolve_input 调用）
    '_is_tinymce_el',
    '_locate_select',
    '_locate_select_inner',
    '_find_select_in_container',
    '_locate_conditional_select_after_question',
    '_locate_select_by_instruction_block',
    '_select_option',
    '_get_select_aria_controls_id',
    '_active_dropdown_root',
    '_select_panel_visible',
    '_read_select_display_text',
    '_select_value_matches',
    '_wait_for_select_commit',
    '_parse_month_token',
    '_normalize_date_string',
    '_date_input_matches',
    '_is_date_field_intent',
    '_format_date_for_input',
    '_is_date_picker_input',
    '_locate_date_input',
    '_set_picker_input_native',
    '_confirm_ant_picker',
    '_read_ant_picker_month_year',
    '_navigate_ant_picker_to_date',
    '_fill_ant_date_picker',
    '_read_el_picker_month_year',
    '_navigate_el_picker_to_date',
    '_fill_el_date_picker',
    '_fill_date_field',
    '_try_dismiss_modal_and_locate',
    '_locate_button',
    '_locate_radio_or_checkbox',
    '_find_radio_option_in_container',
    '_locate_choice_near_field_option',
    '_locate_radio_by_field_and_option',
    '_locate_checkbox_by_field_label',
    '_locate_checkbox_by_field_and_option',
    '_is_choice_checked',
    '_locate_form_item',
    '_normalize_text',
    '_text_visible_in_scope',
    '_collect_dropdown_options',
    '_field_exists_in_form',
    '_normalize_keyboard_key',
    # P-Modal: 防误关 modal（ant-modal/el-dialog 通用）
    '_modal_is_open',
    '_safe_escape_for_dropdown',
    # v9 consolidation: nested helpers moved to shared_ui_helpers.py.tpl
    '_match_option_text',
    '_pick_nth_label',
    # P-Fix-ExternalizeUploadLocator: upload input locator (4-project shared,
    # has_override=true; project-local version uses _SEL snapshot selectors)
    '_locate_upload_input',
    # P-Fix-ExternalizeSelectHelpers: select clear-all + generic-value branches
    # (project-specific — uses _SEL snapshot selectors + Testing Coworker
    # INVALID_OPTION_VALUE wording). Moved out of select ACTION_BLOCK so the
    # ~3KB combined logic is externalized via helper_bundle (Phase D).
    '_clear_all_select_options',
    '_resolve_generic_select_value',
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
        '_locate_form', '_locate_visible_modal_scope', '_locate_topmost_modal_form',
        '_pin_form_to_modal_if_open',
        '_locate_input',
        '_resolve_input', '_is_inside_modal_el',
        '_is_tinymce_el',
        '_modal_is_open', '_safe_escape_for_dropdown',
        '_normalize_field_label',
        '_parse_month_token', '_normalize_date_string', '_date_input_matches',
        '_is_date_field_intent', '_format_date_for_input', '_is_date_picker_input',
        '_set_picker_input_native', '_confirm_ant_picker', '_read_ant_picker_month_year',
        '_navigate_ant_picker_to_date', '_fill_ant_date_picker',
        '_read_el_picker_month_year', '_navigate_el_picker_to_date', '_fill_el_date_picker',
        '_fill_date_field',
    ],
    'clear': [
        '_locate_form', '_pin_form_to_modal_if_open',
        '_locate_input', '_resolve_input', '_is_inside_modal_el', '_modal_is_open',
        '_locate_visible_modal_scope', '_locate_topmost_modal_form',
    ],
    'select': [
        '_locate_form', '_normalize_field_label', '_normalize_placeholder_label',
        '_try_reveal_conditional_select_row', '_locate_select_by_placeholder',
        '_locate_visible_modal_scope',
        '_locate_topmost_modal_form', '_pin_form_to_modal_if_open', '_accept_select_in_modal_scope',
        '_locate_input', '_resolve_input', '_is_inside_modal_el',
        '_locate_select', '_find_select_in_container', '_locate_conditional_select_after_question',
        '_locate_select_by_instruction_block',
        '_locate_select_inner', '_select_option', '_get_select_aria_controls_id', '_active_dropdown_root',
        '_select_panel_visible', '_read_select_display_text', '_select_value_matches', '_wait_for_select_commit',
        '_parse_month_token', '_normalize_date_string', '_date_input_matches',
        '_is_date_field_intent', '_format_date_for_input', '_is_date_picker_input',
        '_locate_date_input', '_set_picker_input_native', '_confirm_ant_picker',
        '_read_ant_picker_month_year', '_navigate_ant_picker_to_date', '_fill_ant_date_picker',
        '_read_el_picker_month_year', '_navigate_el_picker_to_date', '_fill_el_date_picker',
        '_fill_date_field',
        '_find_radio_option_in_container', '_locate_choice_near_field_option',
        '_locate_radio_by_field_and_option', '_locate_checkbox_by_field_label', '_locate_checkbox_by_field_and_option',
        '_locate_radio_or_checkbox',
        '_is_choice_checked', '_locate_form_item',
        # P-Modal: _select_option 内部多处用 _safe_escape_for_dropdown；
        # select action 块用 _safe_escape_for_dropdown 替换内联 modal 检测
        '_modal_is_open', '_safe_escape_for_dropdown',
        # Plan-B: select:radio / select:checkbox / select:dropdown with container_anchor
        '_toggle_radio_in_container_via_chained_locator',
        '_toggle_checkbox_in_container_via_chained_locator',
        '_select_option_in_dropdown_via_chained_locator',
        # P-Fix-ExternalizeSelectHelpers: clear-all + generic-value branches
        # (called from select ACTION_BLOCK; externalized via helper_bundle)
        '_clear_all_select_options',
        '_resolve_generic_select_value',
    ],
    'submit': [
        '_locate_form', '_pin_form_to_modal_if_open',
        '_try_dismiss_modal_and_locate', '_locate_button',
        '_locate_visible_modal_scope', '_locate_topmost_modal_form', '_modal_is_open',
    ],
    'click': [
        '_locate_form', '_pin_form_to_modal_if_open',
        '_locate_input', '_resolve_input', '_is_inside_modal_el',
        '_modal_is_open',
        '_locate_visible_modal_scope', '_locate_topmost_modal_form', '_is_date_picker_input',
        '_try_dismiss_modal_and_locate', '_locate_button',
        # P-Fix-Case1Step9: click+dropdown 类型需要 _locate_select 及其依赖
        '_locate_select', '_find_select_in_container', '_locate_select_inner',
        '_select_option', '_get_select_aria_controls_id', '_active_dropdown_root',
        '_locate_radio_or_checkbox', '_safe_escape_for_dropdown',
        # Plan-B: click:icon / click:stepper with container_anchor
        '_click_icon_in_row_via_chained_locator',
        '_click_stepper_step_via_chained_locator',
    ],
    'toggle': [
        '_locate_form', '_pin_form_to_modal_if_open',
        '_locate_visible_modal_scope', '_locate_topmost_modal_form', '_modal_is_open',
        # Plan-B: shared switch locator for label-less controls
        '_locate_switch_by_container_anchor',
        '_toggle_switch_via_chained_locator',
        '_toggle_checkbox_in_container_via_chained_locator',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    'verify': [
        '_locate_form', '_normalize_field_label', '_normalize_placeholder_label',
        '_try_reveal_conditional_select_row', '_locate_select_by_placeholder',
        '_locate_visible_modal_scope',
        '_locate_topmost_modal_form', '_pin_form_to_modal_if_open', '_accept_select_in_modal_scope',
        '_locate_input', '_resolve_input', '_is_inside_modal_el',
        '_locate_select', '_find_select_in_container', '_locate_conditional_select_after_question',
        '_locate_select_by_instruction_block',
        '_locate_select_inner', '_get_select_aria_controls_id', '_active_dropdown_root',
        '_select_panel_visible',
        '_locate_button', '_locate_radio_or_checkbox', '_locate_form_item',
        '_text_visible_in_scope', '_normalize_text',
        '_collect_dropdown_options', '_field_exists_in_form',
        '_modal_is_open', '_safe_escape_for_dropdown',
        # Plan-B: verify:cell with container_anchor
        '_verify_cell_in_column_via_chained_locator',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    'upload': [
        '_locate_form', '_pin_form_to_modal_if_open',
        '_locate_visible_modal_scope', '_locate_topmost_modal_form', '_modal_is_open',
        # P-Fix-ExternalizeUploadLocator: _locate_upload_input is now externalized
        # via helper_bundle (top-level def, parameterize_externalize). Receives
        # local_path via parameter to break upload-branch closure dependency.
        '_locate_upload_input',
    ],
    'keyboard': [
        '_locate_form', '_pin_form_to_modal_if_open',
        '_locate_input', '_resolve_input', '_is_inside_modal_el', '_modal_is_open',
        '_locate_visible_modal_scope', '_locate_topmost_modal_form', '_normalize_keyboard_key',
    ],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，不依赖公用 FormExecutor
# ============================================================

class TestingCoworkerFormExecutor(ExecutorBase):
    """Testing Coworker form executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'testing_coworker_form'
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


TestingCoworkerFormExecutor.register()
