"""
FlowFormExecutor — Flow 平台表单执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    Flow 项目的 form template 隔离在 projects/flow/templates/。
    修改 Flow template 不影响 OneForma / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 FormExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "flow" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Flow 专属 template + 共享 UI helpers (Plan-B: Chained Locators)
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "form_template.py.tpl"
# Plan-B: prepend shared UI helpers (label-less switch locator) so the
# _locate_switch_by_container_anchor helper is available in the trimmed
# sample_code when toggle action is routed. Same pattern as page_executor.py.
# B2: Prepend shared UI helpers (radio/checkbox 统一选中态判定 _is_choice_checked)
# 与 page_executor 一致：shared helpers prepend 到 template 前，HELPER_NAMES 注册后
# 会被 ExecutorBase.build() 按 action 依赖裁剪保留。
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_flow_form_executor_sample_code(intent_json: str,
                                         semantic_snapshot: dict = None) -> str:
    """构建 Flow form executor 的全量 sample_code（fallback）。"""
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

# HEADER 区域结束于第一个 action（fill）之前
_HEADER_END = _FILL_START

# 14 原有 + 10 modal + 9 date + 1 _resolve_input + 4 Plan-B shared + 6 Plan-B action builders = 44
# Plan-B shared helpers (from shared_ui_helpers.py.tpl):
#   _wait_for_content_ready — currently unused by form actions (kept for parity)
#   _locate_switch_by_container_anchor — used by toggle action (Chained Locator)
#   _toggle_switch_via_chained_locator — full toggle action builder (delegated by templates)
#   _is_choice_checked — B2 unified radio/checkbox checked-state detection
# Plan-B action builders (one per action+target_type scenario):
#   _toggle_radio_in_container_via_chained_locator — select:radio with container_anchor
#   _toggle_checkbox_in_container_via_chained_locator — select:checkbox with container_anchor
#   _select_option_in_dropdown_via_chained_locator — select:dropdown with container_anchor
#   _click_icon_in_row_via_chained_locator — click:icon with container_anchor
#   _click_stepper_step_via_chained_locator — click:stepper with container_anchor
#   _verify_cell_in_column_via_chained_locator — verify:cell with container_anchor
# Internal helpers (_locate_control_in_container / _resolve_container_tags /
# _resolve_heading_tags) are NOT listed — they stay in HEADER_BASE (always present).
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
    '_resolve_input',  # P1-推广: _locate_input 的包装函数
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
    # P-Modal: Create Project modal 字段保护（7 个, dead code removed 2026-08-10）
    # ── MERGE NOTE (2026-08-10) ──────────────────────────────────────────
    # 3 dead-code helpers were removed from flow/form_template.py.tpl and
    # this HELPER_NAMES whitelist:
    #   - _resolve_element_by_id  (defined but never called — no call site in
    #     any template)
    #   - _assert_modal_still_open_after_action  (defined but never called —
    #     was a post-action guard stub, never wired into _fill/_select flow)
    #   - _pin_form_for_modal_field  (defined but never called — was a form
    #     root pinner, superseded by _active_dropdown_root's modal-aware path)
    #
    # WHY removed: Check 14 (manifest_duplicate_linter) detected these as
    # dead code. They add maintenance burden and confuse AST analysis.
    #
    # MERGE DIRECTION: When merging other developers' changes to
    # flow/form_template.py.tpl, if they re-introduce calls to these 3
    # helpers, you MUST either:
    #   (a) re-add the helper definitions to form_template.py.tpl, OR
    #   (b) re-add them to HELPER_NAMES whitelist so the shared layer's
    #       version (if consolidated in v9) is included.
    # Do NOT silently keep calls without definitions — Check 13
    # (template_ast_linter) will catch this as UNDEFINED_REFERENCE.
    '_modal_is_open',
    '_is_inside_modal_el',
    '_label_requires_create_project_modal',
    '_guard_modal_form_field',
    '_dismiss_open_dropdown',
    '_safe_escape_for_dropdown',
    # P2-B4 dedup: _active_dropdown_root definition moved to shared_ui_helpers.py.tpl,
    # but KEEP in HELPER_NAMES so build() includes the shared version in trimmed sample_code.
    '_active_dropdown_root',
    # P-Date: Ant Design date picker 填充（9 个）
    '_normalize_date_string',
    '_date_input_matches',
    '_compose_flow_datetime_value',
    '_parse_ant_month_abbr',
    '_read_picker_month_year',
    '_confirm_ant_picker',
    '_set_ant_picker_input_native',
    '_navigate_ant_picker_to_date',
    '_fill_ant_date_picker',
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

# FALLBACK（else 分支到结尾）
_FORM_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

# 每个 action 需要的 helper 列表（含间接依赖）
_ACTION_HELPER_NAMES = {
    'fill': [
        '_locate_form', '_locate_input',
        # P1-推广: _locate_input → _resolve_input
        '_resolve_input',
        # P-Modal: _locate_input 内部用 _label_requires_create_project_modal；fill 块用 _guard/_dismiss
        '_label_requires_create_project_modal', '_modal_is_open', '_is_inside_modal_el',
        '_guard_modal_form_field', '_dismiss_open_dropdown', '_active_dropdown_root',
        # P-Date: fill 块的 date picker 分支
        '_fill_ant_date_picker', '_normalize_date_string', '_compose_flow_datetime_value',
        '_navigate_ant_picker_to_date', '_read_picker_month_year', '_parse_ant_month_abbr',
        '_confirm_ant_picker', '_date_input_matches', '_set_ant_picker_input_native',
    ],
    'clear': [
        '_locate_form', '_locate_input', '_resolve_input', '_modal_is_open', '_is_inside_modal_el',
        '_label_requires_create_project_modal',
    ],
    'select': [
        '_locate_form', '_locate_input', '_resolve_input',
        '_locate_select',
        '_locate_select_inner', '_select_option', '_locate_radio_or_checkbox',
        # P-Modal: _locate_select 内部用 _label_requires_create_project_modal；select 块用 _guard/_dismiss
        '_label_requires_create_project_modal', '_modal_is_open', '_is_inside_modal_el',
        '_guard_modal_form_field', '_dismiss_open_dropdown', '_active_dropdown_root',
        '_safe_escape_for_dropdown',
        # P-Date: select 块的 date 分支（LLM 可能将 Due Date 路由为 select）
        '_fill_ant_date_picker', '_normalize_date_string', '_compose_flow_datetime_value',
        '_navigate_ant_picker_to_date', '_read_picker_month_year', '_parse_ant_month_abbr',
        '_confirm_ant_picker', '_date_input_matches', '_set_ant_picker_input_native',
        # Plan-B: select:radio / select:checkbox / select:dropdown with container_anchor
        '_toggle_radio_in_container_via_chained_locator',
        '_toggle_checkbox_in_container_via_chained_locator',
        '_select_option_in_dropdown_via_chained_locator',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    # P-Trim: select:dropdown — 只需要 dropdown 相关 helper（脚本体积从 114KB 降至 ~25KB）
    'select:dropdown': [
        '_locate_form', '_locate_input', '_resolve_input',
        '_locate_select',
        '_locate_select_inner', '_select_option', '_locate_radio_or_checkbox',
        '_label_requires_create_project_modal', '_modal_is_open', '_is_inside_modal_el',
        '_guard_modal_form_field', '_dismiss_open_dropdown', '_active_dropdown_root',
        '_safe_escape_for_dropdown',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    'submit': [
        '_locate_form', '_try_dismiss_modal_and_locate', '_locate_button',
    ],
    'click': [
        '_locate_form', '_locate_input', '_resolve_input', '_modal_is_open', '_is_inside_modal_el',
        '_label_requires_create_project_modal',
        '_try_dismiss_modal_and_locate', '_locate_button',
        # P-Fix-Case1Step9: click+dropdown 类型需要 _locate_select 及其依赖
        '_locate_select', '_locate_select_inner', '_select_option', '_locate_radio_or_checkbox',
        '_guard_modal_form_field', '_dismiss_open_dropdown', '_active_dropdown_root',
        '_safe_escape_for_dropdown',
        # Plan-B: click:icon / click:stepper with container_anchor
        '_click_icon_in_row_via_chained_locator',
        '_click_stepper_step_via_chained_locator',
    ],
    'toggle': ['_locate_form', '_locate_switch_by_container_anchor', '_toggle_switch_via_chained_locator', '_toggle_checkbox_in_container_via_chained_locator', '_is_choice_checked'],
    'verify': [
        '_locate_form', '_locate_input', '_resolve_input', '_locate_select', '_locate_select_inner',
        '_locate_button', '_locate_radio_or_checkbox', '_locate_form_item',
        '_text_visible_in_scope', '_normalize_text',
        '_collect_dropdown_options', '_field_exists_in_form',
        # P-Fix: _locate_select_inner 内部调用 _label_requires_create_project_modal
        '_label_requires_create_project_modal', '_modal_is_open', '_is_inside_modal_el',
        '_guard_modal_form_field', '_dismiss_open_dropdown', '_active_dropdown_root',
        '_safe_escape_for_dropdown',
        # Plan-B: verify:cell with container_anchor
        '_verify_cell_in_column_via_chained_locator',
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
    ],
    'upload': ['_locate_form'],
    'keyboard': [
        '_locate_form', '_locate_input', '_resolve_input', '_modal_is_open', '_is_inside_modal_el',
        '_label_requires_create_project_modal', '_normalize_keyboard_key',
    ],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，不依赖公用 FormExecutor
# ============================================================

class FlowFormExecutor(ExecutorBase):
    """Flow form executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'flow_form'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'fill': _FORM_ACTION_FILL,
        'clear': _FORM_ACTION_CLEAR,
        'select': _FORM_ACTION_SELECT,
        'select:dropdown': _FORM_ACTION_SELECT,  # P-Trim: 复用 select block，helper 列表不同
        'submit': _FORM_ACTION_SUBMIT,
        'click': _FORM_ACTION_CLICK,
        'toggle': _FORM_ACTION_TOGGLE,
        'verify': _FORM_ACTION_VERIFY,
        'upload': _FORM_ACTION_UPLOAD,
        'keyboard': _FORM_ACTION_KEYBOARD,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _FORM_ACTION_FALLBACK


FlowFormExecutor.register()
