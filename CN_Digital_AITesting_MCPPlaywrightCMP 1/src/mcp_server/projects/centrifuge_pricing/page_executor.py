"""Centrifuge Pricing page executor — shadcn/ui (Tailwind) isolated stack."""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "page_template.py.tpl"
# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl so that sync def
# helpers (e.g., _resolve_value_and_column, _css_prefix_from_snapshot) and
# shared async def helpers (e.g., _locate_icon_button, _locate_button_in_row,
# _wait_for_toggle_state_change, _locate_by_recorded_locator) are available
# to the page executor.
# Evidence: centrifuge_pricing/page_template.py.tpl calls _locate_icon_button
# (line 569/571/798), _locate_button_in_row (line 783), _wait_for_toggle_state_change
# (line 746), _locate_by_recorded_locator (line 777/883/940) — these are defined
# in shared_ui_helpers.py.tpl but were missing from _SAMPLE_CODE_TEMPLATE
# because page_executor.py only loaded the project template.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_centrifuge_page_executor_sample_code(intent_json: str) -> str:
    # P-Fix-SharedHelpersMissing: use _SAMPLE_CODE_TEMPLATE (with shared helpers)
    # instead of re-reading the template without shared helpers.
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)


_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_NAVIGATE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "navigate":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
_CLEAR_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "clear":')
_KEYBOARD_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "keyboard":')
_WAIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "wait":')
_ELSE_START = next(i for i, line in enumerate(_TEMPLATE_LINES) if i > _WAIT_START and line == 'else:')

# Auto-discovered from the template's async def _ definitions.
# See ExecutorBase.discover_helpers — eliminates manual _ALL_HELPERS maintenance.
_ALL_HELPERS = ExecutorBase.discover_helpers(_SAMPLE_CODE_TEMPLATE)

_PAGE_ACTION_CLICK = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_CLICK_START:_NAVIGATE_START]))
_PAGE_ACTION_NAVIGATE = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_NAVIGATE_START:_VERIFY_START]))
_PAGE_ACTION_VERIFY = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_VERIFY_START:_FILL_START]))
_PAGE_ACTION_FILL = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_FILL_START:_CLEAR_START]))
_PAGE_ACTION_CLEAR = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_CLEAR_START:_KEYBOARD_START]))
_PAGE_ACTION_KEYBOARD = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_KEYBOARD_START:_WAIT_START]))
_PAGE_ACTION_WAIT = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_WAIT_START:_ELSE_START]))
_PAGE_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

_ACTION_HELPER_NAMES = {
    'click': _ALL_HELPERS,
    'navigate': ['_locate_tab', '_locate_shadcn_button', '_click_with_spa_wait'],
    'verify': ['_wait_for_content_ready'],
    'fill': ['_locate_by_recorded_locator'],
    'clear': ['_locate_by_recorded_locator'],
    'keyboard': [],
    'wait': ['_wait_for_content_ready'],
}


class CentrifugePageExecutor(ExecutorBase):
    CONTEXT = 'centrifuge_page'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'click': _PAGE_ACTION_CLICK,
        'navigate': _PAGE_ACTION_NAVIGATE,
        'verify': _PAGE_ACTION_VERIFY,
        'fill': _PAGE_ACTION_FILL,
        'clear': _PAGE_ACTION_CLEAR,
        'keyboard': _PAGE_ACTION_KEYBOARD,
        'wait': _PAGE_ACTION_WAIT,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _PAGE_ACTION_FALLBACK

CentrifugePageExecutor.register()

# P-Fix-ToggleRoute: LLM standardizer emits action="toggle" for switch/checkbox,
# but ACTION_BLOCKS above has no "toggle" key (only click/navigate/verify/...).
# Without this alias, build_sample_code() falls back to
# build_centrifuge_page_executor_sample_code() (direct __INTENT_JSON__ replace),
# which BYPASSES ExecutorBase.build() → shared_ui_helpers.py.tpl is NOT prepended
# → _wait_for_toggle_state_change is undefined → NameError swallowed by try/except
# → snapshot before==after → state_changed verify fails (Step 5 regression).
#
# Fix: register "toggle" as an alias that delegates to the click builder.
# ExecutorBase.build("click", intent) will inject shared helpers + project helpers
# + the click ACTION_BLOCK. The template internally normalizes toggle→click at
# runtime (_action = "click" if (_action == "toggle" and _target_type in ...)),
# so passing intent with action="toggle" is safe — the click branch handles it.
from ...action_codegen import register_action_builder as _register_action_builder

_register_action_builder(
    "centrifuge_page", "toggle",
    lambda intent: CentrifugePageExecutor.build("click", intent),
)
