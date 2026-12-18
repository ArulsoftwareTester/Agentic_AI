"""
TestingCoworkerTableExecutor — Testing Coworker 平台表格执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    Testing Coworker 项目的 table template 隔离在 projects/testing_coworker/templates/。
    修改 Testing Coworker template 不影响 Flow / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 TableExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "testing_coworker" 时路由到本模块
"""

from pathlib import Path
import logging

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase

_logger = logging.getLogger(__name__)


# ============================================================
# 1. 加载 Testing Coworker 专属 template
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "table_template.py.tpl"
# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl so that sync def
# helpers (e.g., _resolve_value_and_column, _css_prefix_from_snapshot) and
# shared async def helpers (e.g., _locate_row, _click_with_spa_wait) are
# available to the table executor.
# Evidence: runGuid=b94efd7c Step3 failed with
#   "name '_resolve_value_and_column' is not defined"
# because table_template.py.tpl:18 calls _resolve_value_and_column() in the
# HEADER region, but _SAMPLE_CODE_TEMPLATE was loading only table_template.py.tpl
# (without shared_ui_helpers.py.tpl where _resolve_value_and_column is defined).
# Other testing_coworker executors (modal/form/page) already prepend shared
# helpers — only table_executor was missing this, causing 6+ case failures.
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_testing_coworker_table_executor_sample_code(intent_json: str,
                                               semantic_snapshot: dict = None) -> str:
    """构建 Testing Coworker table executor 的全量 sample_code（fallback）。"""
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)

    # P1: Inject semantic_snapshot for fast-path table location
    if semantic_snapshot is None:
        try:
            import json as _snap_json
            _intent = _snap_json.loads(intent_json)
            _project = _intent.get("project", "testing_coworker")
            from ...config_loader import get_semantic_snapshot
            semantic_snapshot = get_semantic_snapshot(_project)
            _logger.info(
                f"[InjectTrace] step=table_executor.fallback, project={_project}, "
                f"snapshot_keys={list((semantic_snapshot or {}).keys())}"
            )
        except Exception as _fb_err:
            semantic_snapshot = {}
            _logger.warning(
                f"[InjectTrace] step=table_executor.fallback, snapshot load FAILED: {_fb_err} "
                f"→ snapshot={{}} → .ant- prefix fallback"
            )

    import json as _json_mod
    snapshot_json = _json_mod.dumps(semantic_snapshot or {}, ensure_ascii=False)
    safe_snapshot = snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    return code.replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snapshot)


# ============================================================
# 2. 从 template 计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS
# ============================================================

_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

# 4 个 action 起始行（click/fill/verify/toggle）
# P-Fix-VerifyToggleLeak: previously _ELSE_START logic scanned for the first
# top-level `else:` after _VERIFY_START, which incorrectly included the
# `elif _action == "toggle":` branch in _TABLE_ACTION_VERIFY (~3.5 KB of dead
# code for verify intents). Now we explicitly locate _TOGGLE_START so verify
# stops at toggle, and toggle gets its own ACTION_BLOCK.
_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_TOGGLE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "toggle":')
_ELSE_START = next(
    i for i, line in enumerate(_TEMPLATE_LINES)
    if i > _VERIFY_START and line == 'else:'
)

# Auto-discovered from the template's async def _ definitions.
# See ExecutorBase.discover_helpers — eliminates manual _ALL_HELPERS maintenance.
_ALL_HELPERS = ExecutorBase.discover_helpers(_SAMPLE_CODE_TEMPLATE)

# 4 个 ACTION_BLOCK（首行归一化为 if）
# verify stops at _TOGGLE_START (or _ELSE_START if toggle absent — defensive)
_VERIFY_END = _TOGGLE_START if _TOGGLE_START != -1 else _ELSE_START
_TABLE_ACTION_CLICK = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLICK_START:_FILL_START])
)
_TABLE_ACTION_FILL = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_FILL_START:_VERIFY_START])
)
_TABLE_ACTION_VERIFY = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_VERIFY_START:_VERIFY_END])
)
_TABLE_ACTION_TOGGLE = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_TOGGLE_START:_ELSE_START])
) if _TOGGLE_START != -1 else ''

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
    'toggle': [
        '_locate_table',
        '_locate_row',
    ],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，不依赖公用 TableExecutor
# ============================================================

class TestingCoworkerTableExecutor(ExecutorBase):
    """Testing Coworker table executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'testing_coworker_table'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'click': _TABLE_ACTION_CLICK,
        'fill': _TABLE_ACTION_FILL,
        'verify': _TABLE_ACTION_VERIFY,
        'toggle': _TABLE_ACTION_TOGGLE,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _TABLE_ACTION_FALLBACK


TestingCoworkerTableExecutor.register()
