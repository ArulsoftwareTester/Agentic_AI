"""
TestingCoworkerModalExecutor — Testing Coworker 平台弹窗执行器（P5 项目隔离 v3）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    专门处理 Testing Coworker (Element UI) 平台的 modal/弹窗场景：
    - el-dialog / el-message-box 容器定位
    - el-dialog-footer 内的 button 查找
    - Confirm/Cancel/OK 按钮点击
    - modal 内表单填充与验证

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 executor
    - Testing Coworker 项目的 modal template 隔离在 projects/testing_coworker/templates/modal_template.py.tpl
    - template 中 selector 已覆盖 Element UI (.el-dialog / .el-message-box / .el-dialog-footer)
    - nl_tools_registry.py 中 effective_project == "testing_coworker" 且 context == "modal" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Testing Coworker 专属 template
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "modal_template.py.tpl"
# P6 (v6 Spec): Prepend shared UI helpers so _normalize_text / _wait_for_content_ready
# / _is_choice_checked etc. can be referenced by HELPER_NAMES without each template
# defining its own copy. Same pattern as flow/modal_executor.py.
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_testing_coworker_modal_executor_sample_code(intent_json: str,
                                                semantic_snapshot: dict = None) -> str:
    """构建 Testing Coworker modal executor 的全量 sample_code（fallback）。"""
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)

    # P1: Inject semantic_snapshot for fast-path modal location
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

class TestingCoworkerModalExecutor(ExecutorBase):
    """Testing Coworker modal executor — 直接继承 ExecutorBase，独立维护常量。

    专门处理 Testing Coworker (Element UI) 弹窗场景。
    """

    CONTEXT = 'testing_coworker_modal'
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


TestingCoworkerModalExecutor.register()
