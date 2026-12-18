"""
IntunePageExecutor — Intune 平台页面级执行器。

设计目标：
    统一处理 Intune (FxDashboard + Fluent UI) 平台的页面级操作。
    替代 intune_tools.py 中 navigate_hierarchical_menu / click_button / click_icon 等旧式 sample_code。

Intune 前端框架特征：
    - 侧边栏：nav.fxs-sidebar-bar > ul.fxs-sidebar-favorites > li.fxs-sidebar-item > a.fxs-sidebar-item-link
    - 顶部栏：div.fxs-topbar > a.fxs-topbar-button / button.fxs-topbar-wafflemenu
    - Blade：div.fxs-blade > div.fxs-blade-title > div.fxs-blade-actions
    - 按钮：button.fui-Button (Fluent UI React) / button.ms-Button (Fluent UI v7)
    - 下拉菜单：div.ms-ContextualMenu-Callout / div.fxs-dropmenu
    - 命令栏：div.azc-toolbarButton / fxs-commandBar
    - 子菜单列表：div.azc-listView-list > div

支持操作：
    1. navigate — 侧边栏导航 + Blade 子菜单导航
    2. click    — 点击按钮/链接/图标/面包屑
    3. verify   — 校验页面级元素
    4. wait     — 等待元素/加载状态

调用方式：
    from .intune_pageexecutor import build_intune_page_executor_sample_code
    sample_code = build_intune_page_executor_sample_code(intent_json)

缩进规则（关键！）：
    _SAMPLE_CODE_TEMPLATE 使用普通三引号字符串 ('''...''')。
    - 第一行代码紧贴引号，无前导空格
    - 后续行缩进保持一致
    - 花括号在普通字符串中就是字面量，直接写 { 和 }
    - 超时常量占位符：{FAST_TIMEOUT} / {LOAD_TIMEOUT} / {NAV_TIMEOUT}
      （由 encode_custom_code() 替换为实际值）
    - 模板内嵌的 f-string（如 f"...{variable}..."）中的变量在运行时解析，
      变量用单花括号 {variable}，字面量花括号用双花括号 {{ 和 }}
"""

from typing import Dict, Any
import json as _json


from pathlib import Path


def _load_template() -> str:
    """从 .py.tpl 文件加载 _SAMPLE_CODE_TEMPLATE（P3.4.3 抽出，避免 executor 文件膨胀）。"""
    tpl_path = Path(__file__).parent / "templates" / "page_template.py.tpl"
    return tpl_path.read_text(encoding="utf-8")


# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl for architectural
# consistency. intune/page_template.py.tpl currently uses only _intune_* prefixed
# helpers (LATENT_RISK), but future shared helper additions (e.g., _locate_page_button,
# _wait_for_content_ready) would silently fail without this prepend.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _load_template()


def build_intune_page_executor_sample_code(intent_json: str) -> str:
    """Build Intune page executor sample_code from StructuredIntent JSON.

    Args:
        intent_json: StructuredIntent JSON string

    Returns:
        sample_code string with __INTENT_JSON__ placeholder
    """
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)
    return code


# ============================================================
# P3.4.3 v2 builder — ExecutorBase 子类
# ============================================================

from ...template_base import ExecutorBase


class IntunePageExecutor(ExecutorBase):
    """intune_page executor 的 ExecutorBase 子类（P3.4.3）。

    通过声明类属性接入 ExecutorBase 契约，按 action 裁剪 sample_code。
    """

    CONTEXT = 'intune_page'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = ['_intune_detect_frame', '_intune_expand_sidebar', '_intune_navigate_sidebar', '_intune_click_button', '_intune_click_icon']
    ACTION_BLOCKS = {
        'navigate': 'if _action == "navigate":\n    if not _menu_path:\n        _menu_path = _target_text\n    if _menu_path:\n        # P5-Fix=>: 处理 "=>" 分隔符（如 "Group=>New group"），必须在 replace(">", ",") 之前\n        _menu_names = _menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",").split(",")\n        return await _intune_navigate_sidebar(_menu_names)\n    else:\n        return _json.dumps({"status": "failed", "error": "Navigate requires menu_path but none provided"})',
        'click': 'if _action == "click":\n    # P5-Fix-menu_item: menu_item 类型也要走 sidebar 导航（如 "Group=>New group"）\n    if _target_type in ("menu", "menu_item") and _menu_path:\n        # P5-Fix=>: 同样处理 "=>" 分隔符\n        _menu_names = _menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",").split(",")\n        return await _intune_navigate_sidebar(_menu_names)\n    elif _icon:\n        return await _intune_click_icon(_icon, _target_text)\n    else:\n        return await _intune_click_button(_target_text)',
        # P-Trim: sub-action keys share the same click block, focused helpers
        'click:menu_item': 'if _action == "click":\n    # P5-Fix-menu_item: menu_item 类型也要走 sidebar 导航（如 "Group=>New group"）\n    if _target_type in ("menu", "menu_item") and _menu_path:\n        # P5-Fix=>: 同样处理 "=>" 分隔符\n        _menu_names = _menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",").split(",")\n        return await _intune_navigate_sidebar(_menu_names)\n    elif _icon:\n        return await _intune_click_icon(_icon, _target_text)\n    else:\n        return await _intune_click_button(_target_text)',
        'click:icon': 'if _action == "click":\n    # P5-Fix-menu_item: menu_item 类型也要走 sidebar 导航（如 "Group=>New group"）\n    if _target_type in ("menu", "menu_item") and _menu_path:\n        # P5-Fix=>: 同样处理 "=>" 分隔符\n        _menu_names = _menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",").split(",")\n        return await _intune_navigate_sidebar(_menu_names)\n    elif _icon:\n        return await _intune_click_icon(_icon, _target_text)\n    else:\n        return await _intune_click_button(_target_text)',
        'click:button': 'if _action == "click":\n    # P5-Fix-menu_item: menu_item 类型也要走 sidebar 导航（如 "Group=>New group"）\n    if _target_type in ("menu", "menu_item") and _menu_path:\n        # P5-Fix=>: 同样处理 "=>" 分隔符\n        _menu_names = _menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",").split(",")\n        return await _intune_navigate_sidebar(_menu_names)\n    elif _icon:\n        return await _intune_click_icon(_icon, _target_text)\n    else:\n        return await _intune_click_button(_target_text)',
        'verify': 'if _action == "verify":\n    _v_locator = None\n    try:\n        _v_locator = page.get_by_text(_target_text, exact=False).first\n    except Exception:\n        pass\n    if _v_locator and await _v_locator.is_visible(timeout={FAST_TIMEOUT}):\n        return _json.dumps({"status": "passed"})\n    else:\n        return _json.dumps({"status": "failed", "error": f"\'{_target_text}\' not visible"})',
        'wait': 'if _action == "wait":\n    try:\n        await page.wait_for_load_state("networkidle", timeout={NAV_TIMEOUT})\n        return _json.dumps({"status": "passed"})\n    except Exception:\n        return _json.dumps({"status": "passed"})',
    }
    ACTION_HELPERS = {
        'navigate': ['_intune_navigate_sidebar', '_intune_expand_sidebar', '_intune_detect_frame'],
        'click': ['_intune_navigate_sidebar', '_intune_expand_sidebar', '_intune_click_icon', '_intune_click_button', '_intune_detect_frame'],
        # Sub-actions share the same click block — include all branches to avoid NameError at runtime.
        'click:menu_item': ['_intune_navigate_sidebar', '_intune_expand_sidebar', '_intune_click_icon', '_intune_click_button', '_intune_detect_frame'],
        'click:icon': ['_intune_navigate_sidebar', '_intune_expand_sidebar', '_intune_click_icon', '_intune_click_button', '_intune_detect_frame'],
        'click:button': ['_intune_navigate_sidebar', '_intune_expand_sidebar', '_intune_click_icon', '_intune_click_button', '_intune_detect_frame'],
        'verify': [],
        'wait': [],
    }
    FALLBACK_BLOCK = 'else:\n    return _json.dumps({"status": "failed", "error": f"Unknown action \'{_action}\'"})\n'


IntunePageExecutor.register()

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
    "intune_page", "toggle",
    lambda intent: IntunePageExecutor.build("click", intent),
)
