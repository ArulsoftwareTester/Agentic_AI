"""
IntuneModalExecutor — Intune/WCX 平台弹窗执行器（P5 项目隔离 v3）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    专门处理 Intune/WCX (Fluent UI) 平台的 modal/弹窗场景：
    - Fluent UI Dialog / Panel 定位
    - ms-Button / fui-Button 按钮查找
    - Confirm/Cancel/OK 按钮点击

Intune 前端框架特征：
    - Dialog: .ms-Dialog / [role='dialog']
    - Panel: .ms-Panel / .ms-Panel-main
    - Button: .ms-Button / .fui-Button
    - Primary: .ms-Button--primary / .fui-Button-primary

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 executor
    - WCX 项目共用 intune executor（effective_project in ("intune","wcx") 时路由到本模块）
    - template 中 [role='dialog']:visible 已覆盖 Fluent UI Dialog
    - nl_tools_registry.py 中 context == "modal" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Intune 专属 template
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "modal_template.py.tpl"
# P6 (v6 Spec): Prepend shared UI helpers so _normalize_text / _wait_for_content_ready
# / _is_choice_checked etc. can be referenced by HELPER_NAMES without each template
# defining its own copy. Same pattern as flow/modal_executor.py.
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_intune_modal_executor_sample_code(intent_json: str) -> str:
    """构建 Intune modal executor 的全量 sample_code（fallback）。"""
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)


# ============================================================
# 2. 从 template 计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS
# ============================================================

_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

# 6 个 action 起始行
_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_SUBMIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "submit":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
_CLOSE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "close":')
_WAIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "wait":')
_ELSE_START = next(
    i for i, line in enumerate(_TEMPLATE_LINES)
    if i > _WAIT_START and line == 'else:'
)

# 7 个 helper 函数名
_ALL_HELPERS = [
    '_wait_for_content_ready',
    '_locate_modal',
    '_locate_modal_button',
    '_normalize_text',
    '_click_with_spa_wait',
    '_collect_modal_tags',
]

# 6 个 ACTION_BLOCK（首行归一化为 if）
_MODAL_ACTION_CLICK = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLICK_START:_SUBMIT_START])
)
_MODAL_ACTION_SUBMIT = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_SUBMIT_START:_VERIFY_START])
)
_MODAL_ACTION_VERIFY = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_VERIFY_START:_FILL_START])
)
_MODAL_ACTION_FILL = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_FILL_START:_CLOSE_START])
)
_MODAL_ACTION_CLOSE = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLOSE_START:_WAIT_START])
)
_MODAL_ACTION_WAIT = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_WAIT_START:_ELSE_START])
)

# FALLBACK
_MODAL_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

# 每个 action 需要的 helper 列表（含间接依赖）
_ACTION_HELPER_NAMES = {
    'click': [
        '_wait_for_content_ready',
        '_locate_modal',
        '_locate_modal_button',
        '_click_with_spa_wait',
        '_collect_modal_tags',
    ],
    'submit': [
        '_wait_for_content_ready',
        '_locate_modal',
        '_locate_modal_button',
        '_click_with_spa_wait',
        '_collect_modal_tags',
    ],
    'verify': [
        '_wait_for_content_ready',
        '_locate_modal',
        '_collect_modal_tags',
    ],
    'fill': [
        '_wait_for_content_ready',
        '_locate_modal',
    ],
    'close': [
        '_locate_modal',
        '_locate_modal_button',
        '_click_with_spa_wait',
    ],
    'wait': [
        '_locate_modal',
    ],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，独立维护常量
# ============================================================

class IntuneModalExecutor(ExecutorBase):
    """Intune/WCX modal executor — 直接继承 ExecutorBase，独立维护常量。

    专门处理 Intune/WCX (Fluent UI) 弹窗场景。
    WCX 项目共用本 executor（effective_project in ("intune","wcx")）。
    """

    CONTEXT = 'intune_modal'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'click': _MODAL_ACTION_CLICK,
        'submit': _MODAL_ACTION_SUBMIT,
        'verify': _MODAL_ACTION_VERIFY,
        'fill': _MODAL_ACTION_FILL,
        'close': _MODAL_ACTION_CLOSE,
        'wait': _MODAL_ACTION_WAIT,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _MODAL_ACTION_FALLBACK


IntuneModalExecutor.register()
