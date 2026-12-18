"""
TestingCoworkerPageExecutor — Testing Coworker 平台页面级执行器（P5 项目隔离重构 v2）。

设计目标：
    完全独立于公用 executors/，直接继承 ExecutorBase。
    Testing Coworker 项目的 page template 隔离在 projects/testing_coworker/templates/。
    修改 Testing Coworker template 不影响 Flow / Intune / WCX 等其他项目。

架构说明：
    - 直接继承 ExecutorBase（template_base.py），不依赖公用 PageExecutor
    - 自己计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS 等常量
    - nl_tools_registry.py 中 effective_project == "testing_coworker" 时路由到本模块
"""

from pathlib import Path

from ...base_executor import BaseExecutor
from ...template_base import ExecutorBase


# ============================================================
# 1. 加载 Testing Coworker 专属 template + 共享 UI helpers
# ============================================================

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "page_template.py.tpl"
# B1: Prepend shared UI helpers (deduplicated across testing_coworker/flow/ups page templates).
# _wait_for_content_ready is defined once here and spliced into trimmed sample_code
# via HELPER_NAMES. See spec: template-common-logic-extraction/spec.md
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")

# P-Fix-MenuURLFallback (2026-08-23): Load nav_menu_config at module load time
# (not at runtime in exec() environment). Injected into sample_code as JSON
# to fix wrong URL fallback for multi-word menu labels like "Test Case Library".
import json as _nav_json_mod
try:
    import importlib.util as _nav_ilu
    _nav_cfg_path = (
        Path(__file__).resolve().parents[4]
        / "scripts" / "semantic_harness" / "_00_config" / "nav_menu_config.py"
    )
    _nav_spec = _nav_ilu.spec_from_file_location("nav_menu_config", _nav_cfg_path)
    _nav_cfg_mod = _nav_ilu.module_from_spec(_nav_spec)
    _nav_spec.loader.exec_module(_nav_cfg_mod)
    _NAV_MENU_TO_ROUTE_JSON = _nav_json_mod.dumps(
        _nav_cfg_mod.MENU_TO_ROUTE, ensure_ascii=False
    )
    _NAV_ROUTE_TO_URL_JSON = _nav_json_mod.dumps(
        _nav_cfg_mod.ROUTE_TO_URL, ensure_ascii=False
    )
except Exception as _nav_load_err:
    # Fallback: empty dicts (legacy fallback in .tpl will still work)
    _NAV_MENU_TO_ROUTE_JSON = "{}"
    _NAV_ROUTE_TO_URL_JSON = "{}"

# P-Fix-NAVPlaceholderPreReplace (Phase 0, 2026-08-29): NAV data is a module-
# level constant computed above, so replace the placeholders into
# _SAMPLE_CODE_TEMPLATE NOW (at import time). This guarantees that:
#   1. ExecutorBase.build() (P2-HelperBundle path, fingerprint match) sees the
#      NAV JSON literals in HEADER_BASE and emits a runnable script.
#   2. build_testing_coworker_page_executor_sample_code (fallback path) does
#      not need to re-replace them (no-op below).
# Before this fix, ExecutorBase.build() routed through
# compose_action_sample_code_v2 which only replaces __INTENT_JSON__ and
# __SEMANTIC_SNAPSHOT_JSON__ — leaving __NAV_*_JSON__ as literal text, so
# _json.loads('__NAV_MENU_TO_ROUTE_JSON__') raised
# "Expecting value: line 1 column 1 (char 0)" at runtime (Phase 0 case
# 1013725217803079680 step 3, runGuid=464a5221-dff5-49ad-aefc-77dd15722589).
_TEMPLATE_RAW = _TEMPLATE_PATH.read_text(encoding="utf-8")
_TEMPLATE_RAW = _TEMPLATE_RAW.replace("__NAV_MENU_TO_ROUTE_JSON__", _NAV_MENU_TO_ROUTE_JSON)
_TEMPLATE_RAW = _TEMPLATE_RAW.replace("__NAV_ROUTE_TO_URL_JSON__", _NAV_ROUTE_TO_URL_JSON)
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_RAW


def build_testing_coworker_page_executor_sample_code(intent_json: str,
                                              semantic_snapshot: dict = None) -> str:
    """构建 Testing Coworker page executor 的全量 sample_code（fallback）。"""
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)

    # P1: Inject semantic_snapshot for fast-path button/menu location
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
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snapshot)
    # P-Fix-MenuURLFallback (2026-08-23): NAV placeholders are now pre-replaced
    # into _SAMPLE_CODE_TEMPLATE at import time (see P-Fix-NAVPlaceholderPreReplace
    # above). These two lines are no-ops kept as defensive coverage in case the
    # template is reloaded from disk without the pre-replace step.
    code = code.replace("__NAV_MENU_TO_ROUTE_JSON__", _NAV_MENU_TO_ROUTE_JSON)
    code = code.replace("__NAV_ROUTE_TO_URL_JSON__", _NAV_ROUTE_TO_URL_JSON)
    return code


# ============================================================
# 2. 从 template 计算 ACTION_BLOCKS / HELPER_NAMES / ACTION_HELPERS
# ============================================================

_TEMPLATE_LINES = _SAMPLE_CODE_TEMPLATE.split('\n')

# 6 个 action 起始行
_CLICK_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'if _action == "click":')
_NAVIGATE_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "navigate":')
_VERIFY_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "verify":')
_FILL_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "fill":')
# P-Fix-PageClear (2026-08-09): clear action inserted between fill and keyboard.
_CLEAR_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "clear":')
_KEYBOARD_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "keyboard":')
_WAIT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "wait":')
# ── P-Fix-SelectMenuItemRoute (2026-08-11) ───────────────────────────────
# Background:
#   page_template.py.tpl contains 8 action branches: click, navigate, verify,
#   fill, clear, keyboard, wait, select, hover, else. Previously the executor
#   only split out 7 ACTION_BLOCKs (click/navigate/verify/fill/clear/keyboard/wait)
#   and bundled the trailing `wait + select + hover + else` into _PAGE_ACTION_WAIT.
#
# Why split was needed:
#   - After nl_tools_registry.py routes select+menu_item to page_executor (see
#     P-Fix-SelectMenuItemRoute comment in nl_tools_registry.py), page_executor
#     must have 'select' in ACTION_BLOCKS — otherwise ExecutorBase.build() raises
#     KeyError when action='select' is requested.
#   - Bundling select into _PAGE_ACTION_WAIT meant every `wait` action script
#     included the select branch code (bloat) AND made it impossible to register
#     'select' as a standalone action key.
#   - Same issue for hover — bundled into wait, couldn't be registered standalone.
#
# Approach:
#   - Add _SELECT_START and _HOVER_START line markers (same pattern as other
#     action markers: BaseExecutor.find_template_line).
#   - Split _PAGE_ACTION_WAIT to end at _SELECT_START (no longer includes select/hover).
#   - Add _PAGE_ACTION_SELECT (select branch: _SELECT_START to _HOVER_START).
#   - Add _PAGE_ACTION_HOVER (hover branch: _HOVER_START to _ELSE_START).
#   - Register 'select' and 'hover' in ACTION_BLOCKS and ACTION_HELPERS.
#   - Add _normalize_text to _ALL_HELPERS (used by hover branch L2633).
#
# Side benefit:
#   - `wait` action scripts are now smaller (no select/hover code bloat).
#   - `hover` action can now be called directly (previously only worked via
#     the bundled fallback in `wait`).
#
# Verification:
#   - 24 unit tests in tests/adhoc/test_p_fix_select_menu_item_route.py
#   - test_page_executor_has_select_action_block
#   - test_page_executor_has_hover_action_block
#   - test_wait_action_block_excludes_select_branch
#   - test_wait_action_block_excludes_hover_branch
#   - test_build_wait_does_not_contain_select_branch (script size regression guard)
# ─────────────────────────────────────────────────────────────────────────
_SELECT_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "select":')
_HOVER_START = BaseExecutor.find_template_line(_TEMPLATE_LINES, 'elif _action == "hover":')
_ELSE_START = next(
    i for i, line in enumerate(_TEMPLATE_LINES)
    if i > _HOVER_START and line == 'else:'
)

# 12 个 helper 函数名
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
    '_navigate_menu',
    # P-Fix-SelectMenuItemRoute (2026-08-11): _normalize_text used by hover branch
    # (page_template L2633 _normalize_text(_name)). Shared helper (shared_ui_helpers.py.tpl L1897).
    '_normalize_text',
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
# P-Fix-PageClear: fill block now ends at _CLEAR_START (clear action inserted between).
_PAGE_ACTION_FILL = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_FILL_START:_CLEAR_START])
)
# P-Fix-PageClear: clear block — page-level input clear (e.g., reset search filter).
_PAGE_ACTION_CLEAR = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_CLEAR_START:_KEYBOARD_START])
)
_PAGE_ACTION_KEYBOARD = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_KEYBOARD_START:_WAIT_START])
)
# P-Fix-SelectMenuItemRoute (2026-08-11): wait block now ends at _SELECT_START
# (previously spanned wait+select+hover — bloated script with unused helpers).
# This is a side benefit of the split: smaller wait scripts → faster LLM context.
_PAGE_ACTION_WAIT = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_WAIT_START:_SELECT_START])
)
# P-Fix-SelectMenuItemRoute (2026-08-11): select block — page-level select action.
# Handles three target_type paths:
#   - menu_item: _navigate_menu fast-path (menu navigation, e.g., project navigator)
#   - text: _click_with_spa_wait (SPA-aware text click)
#   - row: _click_with_spa_wait on tbody tr (table row selection)
# See page_template.py.tpl L2574 for the full select branch implementation.
_PAGE_ACTION_SELECT = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_SELECT_START:_HOVER_START])
)
# P-Fix-SelectMenuItemRoute (2026-08-11): hover block — page-level hover action.
# Used for expanding dropdown menus (hover to reveal) and tooltip verification.
# Previously only accessible via bundled fallback in wait; now standalone.
_PAGE_ACTION_HOVER = BaseExecutor.normalize_block_first_line(
    '\n'.join(_TEMPLATE_LINES[_HOVER_START:_ELSE_START])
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
        '_navigate_menu',
    ],
    # === P-Trim: Sub-action click builders ===
    # Fix: 所有 click 子类型共享同一个 _PAGE_ACTION_CLICK block，该 block 调用了
    # 9 个 helper (_locate_page_button/_link/_icon, _locate_collapse_header,
    # _collect_icon_failure_diagnosis, _click_with_spa_wait, _wait_for_content_ready,
    # _is_hierarchical_menu_path, _navigate_menu)。若裁剪 helper 会导致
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
        '_navigate_menu',
    ],
    # click:text = fallback for text/breadcrumb/unknown — needs all text strategies
    'click:text': [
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
        '_navigate_menu',
    ],
    'navigate': [
        '_click_with_spa_wait',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_navigate_menu',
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
    # P-Fix-PageClear: clear uses the same locator strategy as fill.
    'clear': ['_locate_by_recorded_locator'],
    'keyboard': [],
    'wait': [],
    # ── P-Fix-SelectMenuItemRoute (2026-08-11) ───────────────────────────────
    # select action helpers — covers three target_type paths in page_template:
    #   - menu_item: _navigate_menu (with _is_hierarchical_menu_path for menu_path
    #     detection, _locate_ofb_header_trigger/menu_item for header menu navigation)
    #   - text: _click_with_spa_wait (SPA-aware text click)
    #   - row: _click_with_spa_wait + _locate_page_button/link (row click fallback)
    # _locate_page_button/link included for fallback when _navigate_menu fails.
    'select': [
        '_click_with_spa_wait',
        '_is_hierarchical_menu_path',
        '_locate_ofb_header_trigger',
        '_locate_ofb_header_menu_item',
        '_navigate_menu',
        '_locate_page_button',
        '_locate_page_link',
    ],
    # ── P-Fix-SelectMenuItemRoute (2026-08-11) ───────────────────────────────
    # hover action helpers — covers menu_item hover (uses _locate_ofb_header_menu_item
    # for header menu hover) and generic element hover (uses _locate_page_button/link/icon
    # with _normalize_text for icon name normalization).
    'hover': [
        '_locate_by_recorded_locator',
        '_locate_page_button',
        '_locate_page_link',
        '_locate_page_icon',
        '_normalize_text',
        '_locate_ofb_header_menu_item',
    ],
}


# ============================================================
# 3. ExecutorBase 子类 — 直接继承，不依赖公用 PageExecutor
# ============================================================

class TestingCoworkerPageExecutor(ExecutorBase):
    """Testing Coworker page executor — 直接继承 ExecutorBase，独立维护常量。"""

    CONTEXT = 'testing_coworker_page'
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
        # P-Fix-PageClear (2026-08-09): clear action for page-level input clearing
        # (e.g., reset search filter). Without this, P4 Search/Filter precheck fails
        # with KeyError "action 'clear' not in ACTION_BLOCKS".
        'clear': _PAGE_ACTION_CLEAR,
        'keyboard': _PAGE_ACTION_KEYBOARD,
        'wait': _PAGE_ACTION_WAIT,
        # ── P-Fix-SelectMenuItemRoute (2026-08-11) ───────────────────────────────
        # Register 'select' and 'hover' as standalone ACTION_BLOCKs.
        # Previously these branches were bundled into _PAGE_ACTION_WAIT, which meant:
        #   1. 'select' couldn't be called directly (KeyError in ExecutorBase.build)
        #   2. Every 'wait' script included select+hover code (bloat)
        # After nl_tools_registry.py routes select+menu_item to page_executor,
        # 'select' MUST be in ACTION_BLOCKS — otherwise build() raises KeyError.
        'select': _PAGE_ACTION_SELECT,
        'hover': _PAGE_ACTION_HOVER,
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES
    FALLBACK_BLOCK = _PAGE_ACTION_FALLBACK


TestingCoworkerPageExecutor.register()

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
    "testing_coworker_page", "toggle",
    lambda intent: TestingCoworkerPageExecutor.build("click", intent),
)
