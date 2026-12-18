"""
FlowModalExecutor — Flow 平台弹窗执行器（P5 项目隔离 v3）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    专门处理 modal/弹窗场景：
    - Confirm/Cancel/OK 按钮点击（Step9 失败修复核心）
    - modal 内表单填充
    - modal 内容验证
    - modal 关闭
    - modal 等待

为什么独立于 form_executor：
    form_executor 在 <form>/.ant-form-item 容器内查找元素，
    而 modal 的按钮在 .ant-modal-footer 内，form 找不到。
    Step9 "点击Confirm按钮" 失败正是因为 LLM 路由 context=form 但按钮在 modal 内。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 executor
    - Flow 项目的 modal template 隔离在 projects/flow/templates/modal_template.py.tpl
    - nl_tools_registry.py 中 effective_project == "flow" 且 context == "modal" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Flow 专属 template
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "modal_template.py.tpl"
# B2: Prepend shared UI helpers (radio/checkbox 统一选中态判定 _is_choice_checked)
# 注意：modal_template 已有自己的 _wait_for_content_ready 定义（历史遗留），
# shared prepend 后 Python 后定义覆盖前定义，行为等价，无需删除 template 内副本。
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_flow_modal_executor_sample_code(intent_json: str) -> str:
    """构建 Flow modal executor 的全量 sample_code（fallback）。"""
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
    # B2: 共享 helper（radio/checkbox 统一选中态判定）
    '_is_choice_checked',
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
        # B2: radio/checkbox 选中态判定
        '_is_choice_checked',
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

class FlowModalExecutor(ExecutorBase):
    """Flow modal executor — 直接继承 ExecutorBase，独立维护常量。

    专门处理 modal/弹窗场景，解决 form_executor 找不到 modal footer 按钮的问题。
    """

    CONTEXT = 'flow_modal'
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


FlowModalExecutor.register()
