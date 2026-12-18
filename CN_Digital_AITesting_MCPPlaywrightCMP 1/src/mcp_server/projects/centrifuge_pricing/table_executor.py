"""Centrifuge Pricing table/list executor — card-based quotation list."""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "table_template.py.tpl"
# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl so that sync def
# helpers (e.g., _resolve_value_and_column, _css_prefix_from_snapshot) and
# shared async def helpers (e.g., _locate_table_with_anchor, _locate_button_in_row,
# _locate_icon_button, _locate_best_row_by_values, _locate_column) are available
# to the table executor.
# Evidence: centrifuge_pricing/table_template.py.tpl calls _locate_table_with_anchor
# (line 58), _locate_button_in_row (line 495), _locate_icon_button (line 501),
# _locate_best_row_by_values (line 492), _locate_column (line 530) — these are
# defined in shared_ui_helpers.py.tpl but were missing from _SAMPLE_CODE_TEMPLATE.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_centrifuge_table_executor_sample_code(intent_json: str) -> str:
    # P-Fix-SharedHelpersMissing: use _SAMPLE_CODE_TEMPLATE (with shared helpers)
    # instead of re-reading the template without shared helpers.
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)


_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_ELSE_START = next(i for i, line in enumerate(_TEMPLATE_LINES) if i > _VERIFY_START and line == 'else:')

# Auto-discovered from the template's async def _ definitions.
# See ExecutorBase.discover_helpers — eliminates manual _ALL_HELPERS maintenance.
_ALL_HELPERS = ExecutorBase.discover_helpers(_SAMPLE_CODE_TEMPLATE)

_TABLE_ACTION_CLICK = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_CLICK_START:_FILL_START]))
_TABLE_ACTION_FILL = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_FILL_START:_VERIFY_START]))
_TABLE_ACTION_VERIFY = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_VERIFY_START:_ELSE_START]))
_TABLE_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

_ACTION_HELPER_NAMES = {
    'click': [
        '_locate_list_container',
        '_locate_card_row',
        '_locate_row_by_text',
        '_resolve_table_row',
        '_locate_column_scope',
        '_find_card_action_button',
        '_find_row_icon_button',
        '_click_with_spa_wait',
        '_locate_input',
    ],
    'fill': [
        '_locate_list_container',
        '_locate_card_row',
        '_locate_row_by_text',
        '_resolve_table_row',
        '_locate_cell_input',
    ],
    'verify': [
        '_locate_list_container',
        '_locate_card_row',
        '_locate_row_by_text',
        '_resolve_table_row',
    ],
}


class CentrifugeTableExecutor(ExecutorBase):
    CONTEXT = 'centrifuge_table'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'click': _TABLE_ACTION_CLICK,
        'fill': _TABLE_ACTION_FILL,
        'verify': _TABLE_ACTION_VERIFY,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _TABLE_ACTION_FALLBACK


CentrifugeTableExecutor.register()
