"""
OneFormaTableExecutor — OneForma 平台表格执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    OneForma 项目的 table template 隔离在 projects/oneforma/templates/。
    修改 OneForma template 不影响 Flow / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 TableExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "oneforma" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 OneForma 专属 template
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "table_template.py.tpl"
# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl so that sync def
# helpers (e.g., _resolve_value_and_column, _css_prefix_from_snapshot) and
# shared async def helpers (e.g., _locate_table_with_anchor, _locate_cell,
# _find_cell_click_target, _find_clickable_link, _click_ellipsis_menu_item,
# _locate_column) are available to the table executor.
# Evidence: oneforma/table_template.py.tpl calls _locate_table_with_anchor
# (line 69), _locate_cell (line 294/587/1092/1311/1333/1420/1465),
# _find_cell_click_target (line 590/1015/1026), _find_clickable_link
# (line 662/1035), _click_ellipsis_menu_item (line 783/793/861),
# _locate_column (line 1123) — these were deduped to shared in v8 ("removed —
# byte-identical body deduped to shared") but _SAMPLE_CODE_TEMPLATE never
# loaded them.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_oneforma_table_executor_sample_code(intent_json: str,
                                               semantic_snapshot: dict = None) -> str:
    """构建 OneForma table executor 的全量 sample_code（fallback）。"""
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)

    # P1: Inject semantic_snapshot for fast-path table location
    if semantic_snapshot is None:
        try:
            import json as _snap_json
            _intent = _snap_json.loads(intent_json)
            _project = _intent.get("project", "oneforma")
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
        '_verify_click_effect',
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

class OneFormaTableExecutor(ExecutorBase):
    """OneForma table executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'oneforma_table'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'click': _TABLE_ACTION_CLICK,
        'fill': _TABLE_ACTION_FILL,
        'verify': _TABLE_ACTION_VERIFY,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _TABLE_ACTION_FALLBACK


OneFormaTableExecutor.register()
