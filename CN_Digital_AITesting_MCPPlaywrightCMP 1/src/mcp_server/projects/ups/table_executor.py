"""
UpsTableExecutor — Ups 平台表格执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    Ups 项目的 table template 隔离在 projects/ups/templates/。
    修改 Ups template 不影响 Flow / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 TableExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "ups" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Ups 专属 template
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "table_template.py.tpl"
# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl so that sync def
# helpers (e.g., _resolve_value_and_column, _css_prefix_from_snapshot) and
# shared async def helpers (e.g., _locate_table_with_anchor, _locate_cell,
# _locate_row_by_key, _click_ellipsis_menu_item, _locate_column) are available
# to the table executor.
# Evidence: ups/table_template.py.tpl calls _locate_table_with_anchor (line 63),
# _locate_cell (line 589/962/1211/1233/1320/1365), _locate_row_by_key (line 565),
# _click_ellipsis_menu_item (line 738/748/795), _locate_column (line 993) — these
# were deduped to shared in v8 ("removed — byte-identical body deduped to shared")
# but _SAMPLE_CODE_TEMPLATE never loaded them.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_ups_table_executor_sample_code(intent_json: str) -> str:
    """构建 Ups table executor 的全量 sample_code（fallback）。"""
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)


# ============================================================
# 2. 从 template 计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS
# ============================================================

_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

# 3 个 action 起始行
_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_ELSE_START = next(
    i for i, line in enumerate(_TEMPLATE_LINES)
    if i > _VERIFY_START and line == 'else:'
)

# Auto-discovered from the template's async def _ definitions.
# See ExecutorBase.discover_helpers — eliminates manual _ALL_HELPERS maintenance.
_ALL_HELPERS = ExecutorBase.discover_helpers(_SAMPLE_CODE_TEMPLATE)

# 3 个 ACTION_BLOCK（首行归一化为 if）
_TABLE_ACTION_CLICK = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLICK_START:_FILL_START])
)
_TABLE_ACTION_FILL = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_FILL_START:_VERIFY_START])
)
_TABLE_ACTION_VERIFY = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_VERIFY_START:_ELSE_START])
)

# FALLBACK
_TABLE_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

# 每个 action 需要的 helper 列表（含间接依赖）
_ACTION_HELPER_NAMES = {
    'click': [
        '_locate_table',
        '_locate_row',
        '_locate_row_by_key',
        '_locate_row_by_text',
        '_locate_cell',
        '_find_cell_click_target',
        '_find_clickable_link',
        '_click_with_spa_wait',
        '_click_ellipsis_menu_item',
    ],
    'fill': [
        '_locate_table',
        '_locate_row',
        '_locate_row_by_key',
        '_locate_row_by_text',
        '_locate_cell',
        '_find_cell_click_target',
    ],
    'verify': [
        '_locate_table',
        '_locate_row',
        '_locate_row_by_key',
        '_locate_row_by_text',
        '_locate_cell',
    ],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，不依赖公用 TableExecutor
# ============================================================

class UpsTableExecutor(ExecutorBase):
    """Ups table executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'ups_table'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'click': _TABLE_ACTION_CLICK,
        'fill': _TABLE_ACTION_FILL,
        'verify': _TABLE_ACTION_VERIFY,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _TABLE_ACTION_FALLBACK


UpsTableExecutor.register()
