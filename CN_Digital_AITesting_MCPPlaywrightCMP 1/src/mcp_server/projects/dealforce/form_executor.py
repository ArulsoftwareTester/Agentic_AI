"""Dealforce form executor — Tailwind CSS + Ant Design forms."""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "form_template.py.tpl"
# B2: Prepend shared UI helpers (radio/checkbox unified selected-state judgment
# via _is_choice_checked). Ant Design Checkbox/Switch and Tailwind checkbox
# state judgment is delegated to _is_choice_checked in shared_ui_helpers.py.tpl.
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_dealforce_form_executor_sample_code(intent_json: str,
                                              semantic_snapshot: dict = None) -> str:
    # P-Fix-SharedHelpersMissing: use _SAMPLE_CODE_TEMPLATE (with shared helpers)
    # instead of re-reading _TEMPLATE_PATH (which bypasses shared helpers prepend).
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_intent)
    import json as _json_mod
    snapshot_json = _json_mod.dumps(semantic_snapshot or {})
    safe_snapshot = snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    return code.replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snapshot)


_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "fill":')
_SELECT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "select":')
_SUBMIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "submit":')
_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "click":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_KEYBOARD_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "keyboard":')
_TOGGLE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "toggle":')
_CLEAR_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "clear":')
_ELSE_START = next(i for i, line in enumerate(_TEMPLATE_LINES) if i > _CLEAR_START and line == 'else:')

# Auto-discovered from the template's async def _ definitions (shared helpers
# included — _SAMPLE_CODE_TEMPLATE prepends shared_ui_helpers.py.tpl).
# See ExecutorBase.discover_helpers — eliminates manual _ALL_HELPERS maintenance.
# RC-fix (2026-09-06): the previous manual list was stale — RC2/RC4/RC6b added
# _count_validation_errors/_submit_validation_gate/_locate_date_picker/
# _fill_date_value/_first_visible_row/_anchor_scope/_locate_input_in_anchor/
# _locate_button_in_anchor to form_template.py.tpl but not here, so the inline
# helper path never emitted them (P2 namespace path was fixed separately by
# regenerating externalization_plan.json).
_ALL_HELPERS = ExecutorBase.discover_helpers(_SAMPLE_CODE_TEMPLATE)

_FORM_ACTION_FILL = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_FILL_START:_SELECT_START]))
_FORM_ACTION_SELECT = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_SELECT_START:_SUBMIT_START]))
_FORM_ACTION_SUBMIT = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_SUBMIT_START:_CLICK_START]))
_FORM_ACTION_CLICK = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_CLICK_START:_VERIFY_START]))
_FORM_ACTION_VERIFY = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_VERIFY_START:_KEYBOARD_START]))
_FORM_ACTION_KEYBOARD = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_KEYBOARD_START:_TOGGLE_START]))
_FORM_ACTION_TOGGLE = BaseExecutor.normalize_block_first_line('\n'.join(_TEMPLATE_LINES[_TOGGLE_START:_CLEAR_START]))
_FORM_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

_ACTION_HELPER_NAMES = {
    # fill now calls _locate_combobox + _select_combobox_option for combobox fallback (P-ComboboxFallback)
    # P-Fix-SearchComboboxSuggestionPick (2026-09-09): fill on a search-style
    # combobox input probes the suggestion dropdown and picks the matching
    # row (_is_search_combobox_input → _pick_search_suggestion →
    # _visible_suggestion_rows) — typing alone never commits React form
    # state (submit stayed disabled, 11 batch cases).
    'fill': ['_locate_input', '_locate_combobox', '_select_combobox_option',
             '_is_search_combobox_input', '_pick_search_suggestion',
             '_visible_suggestion_rows'],
    # select path calls _locate_combobox → _locate_form; both must be emitted
    'select': ['_locate_form', '_locate_combobox', '_select_combobox_option'],
    'submit': ['_locate_button', '_wait_for_content_ready', '_locate_form'],
    'click': ['_locate_button'],
    'verify': ['_locate_form'],
    'keyboard': [],
    # P-Fix-ToggleManifest: toggle action needs _locate_form + _is_choice_checked
    # (shared helper for Tailwind/Ant Design Switch/Checkbox state judgment).
    'toggle': ['_locate_form', '_is_choice_checked'],
}


class DealforceFormExecutor(ExecutorBase):
    CONTEXT = 'dealforce_form'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'fill': _FORM_ACTION_FILL,
        'select': _FORM_ACTION_SELECT,
        'submit': _FORM_ACTION_SUBMIT,
        'click': _FORM_ACTION_CLICK,
        'verify': _FORM_ACTION_VERIFY,
        'keyboard': _FORM_ACTION_KEYBOARD,
        'toggle': _FORM_ACTION_TOGGLE,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _FORM_ACTION_FALLBACK


DealforceFormExecutor.register()

# P-Fix-ToggleManifest (2026-07-23): toggle action now has its own ACTION_BLOCKS
# entry (see _FORM_ACTION_TOGGLE above) and ACTION_HELPERS entry ('toggle' →
# ['_locate_form', '_is_choice_checked']). The old _register_action_builder
# override that aliased toggle→click has been REMOVED because:
#   1. form_template.py.tpl has a dedicated `elif _action == "toggle":` branch
#      that uses _is_choice_checked for Tailwind/Ant Design Switch/Checkbox
#      state judgment — routing toggle→click bypassed this branch.
#   2. The old override caused "Unsupported form action 'toggle'" because
#      build("click", intent) only emits the click block, not the toggle block,
#      and the click block's _locate_button doesn't find role="switch" elements.
#   3. Unlike page_template (which normalizes toggle→click at runtime via
#      P-NormalizeToggle L38), form_template does NOT normalize — it expects
#      toggle as a distinct action with its own handler.
