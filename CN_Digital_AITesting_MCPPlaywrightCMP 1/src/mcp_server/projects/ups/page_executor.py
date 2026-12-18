"""
UpsPageExecutor — Ups 平台页面级执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    Ups 项目的 page template 隔离在 projects/ups/templates/。
    修改 Ups template 不影响 Flow / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 PageExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "ups" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Ups 专属 template + 共享 UI helpers
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "page_template.py.tpl"
# B1: Prepend shared UI helpers (deduplicated across oneforma/flow/ups page templates).
# _wait_for_content_ready is defined once here and spliced into trimmed sample_code
# via HELPER_NAMES. See spec: template-common-logic-extraction/spec.md
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")


def build_ups_page_executor_sample_code(intent_json: str) -> str:
    """构建 Ups page executor 的全量 sample_code（fallback）。"""
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)


# ============================================================
# 2. 从 template 计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS
# ============================================================

_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

# 6 个 action 起始行
_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_NAVIGATE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "navigate":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
_KEYBOARD_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "keyboard":')
_WAIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "wait":')
_ELSE_START = next(
    i for i, line in enumerate(_TEMPLATE_LINES)
    if i > _WAIT_START and line == 'else:'
)

# 12 个 helper 函数名 + UPS 隐藏式侧边栏 helpers
_ALL_HELPERS = [
    '_wait_for_content_ready',
    '_search_all_frames',
    '_locate_by_recorded_locator',
    '_locate_page_button',
    '_locate_collapse_header',
    '_locate_page_link',
    '_collect_icon_failure_diagnosis',
    '_locate_page_icon',
    '_click_with_spa_wait',
    '_is_hierarchical_menu_path',
    '_locate_ofb_header_trigger',
    '_locate_ofb_header_menu_item',
    '_normalize_ups_menu_text',
    '_ups_menu_text_matches',
    '_navigate_ups_sidebar',
    '_try_ups_hidden_sidebar_click',
    '_navigate_menu',
]

# 6 个 ACTION_BLOCK（首行归一化为 if）
_PAGE_ACTION_CLICK = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLICK_START:_NAVIGATE_START])
)
_PAGE_ACTION_NAVIGATE = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_NAVIGATE_START:_VERIFY_START])
)
_PAGE_ACTION_VERIFY = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_VERIFY_START:_FILL_START])
)
_PAGE_ACTION_FILL = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_FILL_START:_KEYBOARD_START])
)
_PAGE_ACTION_KEYBOARD = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_KEYBOARD_START:_WAIT_START])
)
_PAGE_ACTION_WAIT = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_WAIT_START:_ELSE_START])
)

# FALLBACK
_PAGE_ACTION_FALLBACK = '\n'.join(_TEMPLATE_LINES[_ELSE_START:])

# 每个 action 需要的 helper 列表（含间接依赖）
_ACTION_HELPER_NAMES = {
    # === Base click (fallback — includes all helpers for unknown target types) ===
    'click': [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_collapse_header',
        '_locate_page_link',
        '_collect_icon_failure_diagnosis',
        '_locate_page_icon',
        '_click_with_spa_wait',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_normalize_ups_menu_text',
        '_ups_menu_text_matches',
        '_navigate_ups_sidebar',
        '_try_ups_hidden_sidebar_click',
        '_navigate_menu',
    ],
    # === P-Trim: Sub-action click builders ===
    # Fix: 所有 click 子类型共享同一个 _PAGE_ACTION_CLICK block，该 block 调用了
    # 9 个通用 helper + 4 个 ups 专用 helper。若裁剪 helper 会导致
    # "name '_xxx' is not defined" 运行时错误。因此所有 click 子类型必须包含
    # _PAGE_ACTION_CLICK 调用的全部 helper。
    'click:button': [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_collapse_header',
        '_locate_page_link',
        '_collect_icon_failure_diagnosis',
        '_locate_page_icon',
        '_click_with_spa_wait',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_normalize_ups_menu_text',
        '_ups_menu_text_matches',
        '_navigate_ups_sidebar',
        '_try_ups_hidden_sidebar_click',
        '_navigate_menu',
    ],
    'click:link': [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_collapse_header',
        '_locate_page_link',
        '_collect_icon_failure_diagnosis',
        '_locate_page_icon',
        '_click_with_spa_wait',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_normalize_ups_menu_text',
        '_ups_menu_text_matches',
        '_navigate_ups_sidebar',
        '_try_ups_hidden_sidebar_click',
        '_navigate_menu',
    ],
    'click:icon': [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_collapse_header',
        '_locate_page_link',
        '_collect_icon_failure_diagnosis',
        '_locate_page_icon',
        '_click_with_spa_wait',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_normalize_ups_menu_text',
        '_ups_menu_text_matches',
        '_navigate_ups_sidebar',
        '_try_ups_hidden_sidebar_click',
        '_navigate_menu',
    ],
    'click:menu_item': [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_collapse_header',
        '_locate_page_link',
        '_collect_icon_failure_diagnosis',
        '_locate_page_icon',
        '_click_with_spa_wait',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_normalize_ups_menu_text',
        '_ups_menu_text_matches',
        '_navigate_ups_sidebar',
        '_try_ups_hidden_sidebar_click',
        '_navigate_menu',
    ],
    'click:tab': [
        '_wait_for_content_ready',
        '_search_all_frames',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_collapse_header',
        '_locate_page_link',
        '_collect_icon_failure_diagnosis',
        '_locate_page_icon',
        '_click_with_spa_wait',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_normalize_ups_menu_text',
        '_ups_menu_text_matches',
        '_navigate_ups_sidebar',
        '_try_ups_hidden_sidebar_click',
        '_navigate_menu',
    ],
    # click:text = fallback for text/breadcrumb/unknown — needs all text strategies
    'click:text': [
        '_wait_for_content_ready',
        '_try_ups_hidden_sidebar_click',
        '_navigate_ups_sidebar',
        '_normalize_ups_menu_text',
        '_ups_menu_text_matches',
        '_locate_collapse_header',
        '_click_with_spa_wait',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_page_link',
        '_locate_page_icon',
        '_search_all_frames',
        '_collect_icon_failure_diagnosis',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_navigate_menu',
    ],
    'navigate': [
        '_navigate_ups_sidebar',
        '_click_with_spa_wait',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_navigate_menu',
        '_ups_menu_text_matches',
    ],
    'verify': [
        '_search_all_frames',
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_page_link',
        '_locate_page_icon',
        # P-Fix-VerifyTextWithSplits (2026-08-14): required by verify-text branch.
        # P-Fix-VerifyTabWithContent (2026-08-14): required by verify-tab branch.
        # _verify_single_text/_split_respecting_parens/_extract_keywords are
        # transitive deps of _verify_text_with_splits (auto-included by closure).
        '_verify_text_with_splits',
        '_verify_tab_with_content',
    ],
    'fill': ['_locate_by_recorded_locator'],
    'keyboard': [],
    'wait': [],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，不依赖公用 PageExecutor
# ============================================================

class UpsPageExecutor(ExecutorBase):
    """Ups page executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'ups_page'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    # P-Trim: sub-action keys (click:button etc.) share the same _PAGE_ACTION_CLICK block,
    # but use focused helper subsets from ACTION_HELPERS for smaller scripts.
    ACTION_BLOCKS = {
        'click': _PAGE_ACTION_CLICK,
        'click:button': _PAGE_ACTION_CLICK,
        'click:link': _PAGE_ACTION_CLICK,
        'click:icon': _PAGE_ACTION_CLICK,
        'click:menu_item': _PAGE_ACTION_CLICK,
        'click:tab': _PAGE_ACTION_CLICK,
        'click:text': _PAGE_ACTION_CLICK,
        'navigate': _PAGE_ACTION_NAVIGATE,
        'verify': _PAGE_ACTION_VERIFY,
        'fill': _PAGE_ACTION_FILL,
        'keyboard': _PAGE_ACTION_KEYBOARD,
        'wait': _PAGE_ACTION_WAIT,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _PAGE_ACTION_FALLBACK


UpsPageExecutor.register()

# P-Fix-ToggleRoute (cross-project): LLM standardizer emits action="toggle" for
# switch/checkbox, but ACTION_BLOCKS above has no "toggle" key. Without this
# alias, build_sample_code() falls back to the direct __INTENT_JSON__ replace
# path, which BYPASSES ExecutorBase.build() → shared_ui_helpers.py.tpl is NOT
# prepended → _wait_for_toggle_state_change / _toggle_switch_via_chained_locator
# are undefined → NameError swallowed by try/except → snapshot before==after →
# state_changed verify fails. Same root cause as centrifuge_pricing P-Fix.
# The template internally normalizes toggle→click at runtime (P-NormalizeToggle),
# so passing intent with action="toggle" is safe — the click branch handles it.
from ...action_codegen import register_action_builder as _register_action_builder

_register_action_builder(
    "ups_page", "toggle",
    lambda intent: UpsPageExecutor.build("click", intent),
)
