"""Centrifuge Pricing modal executor — Radix/shadcn [role=dialog]."""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "modal_template.py.tpl"
# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl for architectural
# consistency. centrifuge_pricing/modal_template.py.tpl currently defines local
# overrides for _wait_for_content_ready and _click_with_spa_wait (LATENT_RISK),
# but future shared helper additions (e.g., _dismiss_popups, _normalize_text)
# would silently fail without this prepend.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_centrifuge_modal_executor_sample_code(intent_json: str) -> str:
    # P-Fix-SharedHelpersMissing: use _SAMPLE_CODE_TEMPLATE (with shared helpers)
    # instead of re-reading the template without shared helpers.
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)


_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_SUBMIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "submit":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
_CLOSE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "close":')
_WAIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "wait":')
_ELSE_START = next(i for i, line in enumerate(_TEMPLATE_LINES) if i > _WAIT_START and line == 'else:')

# Auto-discovered from the template's async def _ definitions.
# See ExecutorBase.discover_helpers — eliminates manual _ALL_HELPERS maintenance.
_ALL_HELPERS = ExecutorBase.discover_helpers(_SAMPLE_CODE_TEMPLATE)

_MODAL_ACTION_CLICK = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_CLICK_START:_SUBMIT_START]))
_MODAL_ACTION_SUBMIT = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_SUBMIT_START:_VERIFY_START]))
_MODAL_ACTION_VERIFY = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_VERIFY_START:_FILL_START]))
_MODAL_ACTION_FILL = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_FILL_START:_CLOSE_START]))
_MODAL_ACTION_CLOSE = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_CLOSE_START:_WAIT_START]))
_MODAL_ACTION_WAIT = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_WAIT_START:_ELSE_START]))
_MODAL_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

_ACTION_HELPER_NAMES = {
    'click': ['_locate_dialog', '_wait_for_dialog', '_locate_dialog_button', '_click_with_spa_wait'],
    'submit': ['_locate_dialog', '_wait_for_dialog', '_locate_dialog_button', '_wait_for_content_ready'],
    'verify': ['_locate_dialog', '_wait_for_dialog', '_locate_dialog_button'],
    'fill': ['_locate_dialog', '_wait_for_dialog'],
    'close': ['_locate_dialog', '_wait_for_dialog', '_locate_dialog_button'],
    'wait': ['_locate_dialog', '_wait_for_dialog'],
}


class CentrifugeModalExecutor(ExecutorBase):
    CONTEXT = 'centrifuge_modal'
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


CentrifugeModalExecutor.register()
