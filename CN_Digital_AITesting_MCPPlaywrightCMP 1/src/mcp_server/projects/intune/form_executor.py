"""
IntuneFormExecutor — Intune 平台表单级执行器。

设计目标：
    统一处理 Intune (Fluent UI) 平台的表单操作。
    替代 intune_tools.py 中 fill_input_by_label_or_placeholder / select_option_from_dropdown_or_radio 等旧式 sample_code。

Intune Fluent UI 表单组件特征：
    - 输入框：.ms-TextField > input.ms-TextField-field / .ms-SearchBox > input.ms-SearchBox-field
    - 下拉框：.ms-Dropdown > button.ms-Dropdown-select > span.ms-Dropdown-title
    - 开关：.ms-Toggle > button[role="switch"][aria-checked]
    - 单选：.ms-ChoiceGroup > input[type="radio"]
    - 日期：.ms-DatePicker > input.ms-DatePicker-input
    - 标签：label.ms-Label / [data-automation-id="xxx"]
    - 弹窗：.ms-Dialog / .ms-Modal / .fxs-popup
    - Blade 表单：.fxs-blade-content form / .fxs-blade-content

支持操作：
    1. fill   — 输入框填充
    2. select — 下拉框选择 / 单选 / 开关
    3. clear  — 输入框清空
    4. toggle — 开关切换

调用方式：
    from .intune_formexecutor import build_intune_form_executor_sample_code
    sample_code = build_intune_form_executor_sample_code(intent_json)

缩进规则（关键！）：
    _SAMPLE_CODE_TEMPLATE 使用普通三引号字符串 ('''...''')。
    - 第一行代码紧贴引号，无前导空格
    - 后续行缩进保持一致
    - 花括号在普通字符串中就是字面量，直接写 { 和 }
    - 超时常量占位符：{FAST_TIMEOUT} / {LOAD_TIMEOUT} / {NAV_TIMEOUT}
      （由 encode_custom_code() 替换为实际值）
    - 模板内嵌的 f-string（如 f"...{variable}..."）中的变量在运行时解析，
      其中的字面量花括号需要双写 {{ 和 }}
"""

from typing import Dict, Any
import json as _json


from pathlib import Path


def _load_template() -> str:
    """从 .py.tpl 文件加载 _SAMPLE_CODE_TEMPLATE（P3.4.3 抽出，避免 executor 文件膨胀）。"""
    tpl_path = Path(__file__).parent / "templates" / "form_template.py.tpl"
    return tpl_path.read_text(encoding="utf-8")


# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl for architectural
# consistency. intune/form_template.py.tpl currently uses only _intune_* prefixed
# helpers (LATENT_RISK), but future shared helper additions would silently fail
# without this prepend.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + _load_template()


def build_intune_form_executor_sample_code(intent_json: str) -> str:
    """Build Intune form executor sample_code from StructuredIntent JSON.

    Args:
        intent_json: StructuredIntent JSON string

    Returns:
        sample_code string with __INTENT_JSON__ and __SEMANTIC_SNAPSHOT_JSON__ placeholders
    """
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)

    # P1: Inject semantic_snapshot for fast-path form location
    # The snapshot provides project-specific selectors that bypass the 6-8 layer fallback cascade.
    # If no snapshot is defined, _semantic_snapshot is an empty dict and the fast-path is skipped.
    try:
        import json as _snap_json
        _intent = _snap_json.loads(intent_json)
        _project = _intent.get("project", "intune")
        from ...config_loader import get_semantic_snapshot
        _snapshot = get_semantic_snapshot(_project)
        _snapshot_json = _snap_json.dumps(_snapshot, ensure_ascii=False)
    except Exception:
        _snapshot_json = "{}"
    _safe_snapshot = _snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", _safe_snapshot)
    return code


# ============================================================
# P3.4.3 v2 builder — ExecutorBase 子类
# ============================================================

from ...template_base import ExecutorBase


class IntuneFormExecutor(ExecutorBase):
    """intune_form executor 的 ExecutorBase 子类（P3.4.3）。

    通过声明类属性接入 ExecutorBase 契约，按 action 裁剪 sample_code。
    """

    CONTEXT = 'intune_form'
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = ['_intune_locate_form', '_intune_locate_input', '_intune_locate_dropdown', '_intune_select_option', '_intune_locate_toggle', '_intune_locate_radio', '_intune_locate_template_item', '_modal_is_open', '_safe_escape_for_dropdown']
    ACTION_BLOCKS = {
        'fill': 'if _action == "fill":\n    _input_el = await _intune_locate_input(_form_type, _form, _label, _placeholder)\n    if not _input_el:\n        return _json.dumps({"status": "failed", "error": f"Input not found (label=\'{_label}\', placeholder=\'{_placeholder}\')"})\n\n    try:\n        await _input_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})\n    except Exception:\n        pass\n\n    try:\n        await _input_el.click(timeout={FAST_TIMEOUT})\n        await page.keyboard.press("Control+a")\n        await page.keyboard.press("Delete")\n    except Exception:\n        pass\n\n    try:\n        await _input_el.fill(_value, timeout={FAST_TIMEOUT})\n    except Exception:\n        try:\n            await _input_el.click(timeout={FAST_TIMEOUT})\n            await page.keyboard.type(_value, delay=30)\n        except Exception as _e:\n            return _json.dumps({"status": "failed", "error": f"Fill failed: {_e}"})\n\n    try:\n        await _input_el.press("Tab")\n    except Exception:\n        pass\n\n    return _json.dumps({"status": "passed", "filled": {"label": _label, "value": _value}})\n',
        'clear': 'if _action == "clear":\n    _input_el = await _intune_locate_input(_form_type, _form, _label, _placeholder)\n    if not _input_el:\n        return _json.dumps({"status": "failed", "error": f"Input not found (label=\'{_label}\', placeholder=\'{_placeholder}\')"})\n\n    try:\n        await _input_el.click(timeout={FAST_TIMEOUT})\n        await page.keyboard.press("Control+a")\n        await page.keyboard.press("Delete")\n        await _input_el.press("Tab")\n    except Exception as _e:\n        return _json.dumps({"status": "failed", "error": f"Clear failed: {_e}"})\n\n    return _json.dumps({"status": "passed", "cleared": {"label": _label}})\n',
        'select': 'if _action == "select":\n    if _target_type in ("radio", "card"):\n        _radio_el = await _intune_locate_radio(_form_type, _form, _value)\n        if not _radio_el:\n            return _json.dumps({"status": "failed", "error": f"Radio/Card \'{_value}\' not found"})\n        try:\n            await _radio_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})\n            await _radio_el.click(timeout={FAST_TIMEOUT})\n            await _asyncio.sleep(1)\n            return _json.dumps({"status": "passed", "selected": {"label": _value, "type": "radio_or_card"}})\n        except Exception as _e:\n            return _json.dumps({"status": "failed", "error": f"Radio/Card click failed: {_e}"})\n\n    elif _target_type in ("template",):\n        _template_el = await _intune_locate_template_item(_form_type, _form, _value)\n        if not _template_el:\n            return _json.dumps({"status": "failed", "error": f"Template \'{_value}\' not found"})\n        try:\n            await _template_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})\n            await _template_el.click(timeout={FAST_TIMEOUT})\n            await _asyncio.sleep(1)\n            return _json.dumps({"status": "passed", "selected": {"label": _value, "type": "template"}})\n        except Exception as _e:\n            return _json.dumps({"status": "failed", "error": f"Template click failed: {_e}"})\n\n    elif _target_type in ("toggle", "switch"):\n        _toggle_el = await _intune_locate_toggle(_form_type, _form, _label)\n        if not _toggle_el:\n            return _json.dumps({"status": "failed", "error": f"Toggle \'{_label}\' not found"})\n        try:\n            await _toggle_el.click(timeout={FAST_TIMEOUT})\n            return _json.dumps({"status": "passed", "toggled": {"label": _label}})\n        except Exception as _e:\n            return _json.dumps({"status": "failed", "error": f"Toggle click failed: {_e}"})\n\n    else:\n        _dd_btn = await _intune_locate_dropdown(_form_type, _form, _label, value=_value)\n        if not _dd_btn:\n            return _json.dumps({"status": "failed", "error": f"Dropdown not found (label=\'{_label}\')", "exploration_trail": _trail})\n\n        if not _value or str(_value).strip() == "":\n            return _json.dumps({"status": "passed", "cleared": {"label": _label, "note": "no_value_provided"}})\n\n        # P2-CascadeSuccess: 检查 cascade-probe 是否已成功选中选项（避免重复选择导致失败）\n        _cascade_already_selected = False\n        try:\n            for _trail_item in _trail:\n                if isinstance(_trail_item, dict) and _trail_item.get("cascade_success"):\n                    _cascade_already_selected = True\n                    break\n        except Exception:\n            pass\n\n        if _cascade_already_selected:\n            # cascade-probe 已成功选中，直接返回 passed\n            _cascade_result = {"status": "passed", "selected": {"label": _label, "value": _value, "layer": "cascade-probe"}}\n            try:\n                _cascade_result["current_url"] = page.url\n            except Exception:\n                pass\n            return _json.dumps(_cascade_result)\n\n        _ok, _layer = await _intune_select_option(_dd_btn, _value, root=_root)\n        if _ok:\n            # P3: 从 trail 中提取 value-reverse-match / cascade-probe 记录的 actual_label，供自动学习使用\n            _actual_label_for_learn = ""\n            try:\n                for _trail_item in _trail:\n                    if isinstance(_trail_item, dict) and _trail_item.get("found") == 1:\n                        _strat = _trail_item.get("strategy", "")\n                        if _strat in ("value-reverse-match", "cascade-probe"):\n                            _actual_label_for_learn = _trail_item.get("actual_label", "")\n                            if _actual_label_for_learn:\n                                break\n            except Exception:\n                pass\n            _result = {"status": "passed", "selected": {"label": _label, "value": _value, "layer": _layer}}\n            if _actual_label_for_learn and _actual_label_for_learn != _label:\n                _result["actual_label"] = _actual_label_for_learn\n                _result["label_mismatch"] = True\n            try:\n                _result["current_url"] = page.url\n            except Exception:\n                pass\n            return _json.dumps(_result)\n        else:\n            return _json.dumps({"status": "failed", "error": _layer})\n',
        'toggle': 'if _action == "toggle":\n    _toggle_el = await _intune_locate_toggle(_form_type, _form, _label)\n    if not _toggle_el:\n        return _json.dumps({"status": "failed", "error": f"Toggle \'{_label}\' not found"})\n    try:\n        await _toggle_el.click(timeout={FAST_TIMEOUT})\n        return _json.dumps({"status": "passed", "toggled": {"label": _label}})\n    except Exception as _e:\n        return _json.dumps({"status": "failed", "error": f"Toggle click failed: {_e}"})\n',
        'click': 'if _action == "click":\n    _click_text = _label or _value\n    if not _click_text:\n        return _json.dumps({"status": "failed", "error": "No label/value for click action"})\n\n    _click_root = _form if _form_type != "page" else page\n    _click_el = None\n\n    try:\n        _role_btn = _click_root.get_by_role("button", name=_click_text, exact=False).first\n        if await _role_btn.is_visible(timeout=1500):\n            _click_el = _role_btn\n    except Exception:\n        pass\n\n    if not _click_el:\n        try:\n            _fui_btn = _click_root.locator(f"button.fui-Button[aria-label*=\'{_click_text}\']").first\n            if await _fui_btn.is_visible(timeout=1000):\n                _click_el = _fui_btn\n        except Exception:\n            pass\n\n    if not _click_el:\n        try:\n            _text_btn = _click_root.get_by_text(_click_text, exact=True).first\n            if await _text_btn.is_visible(timeout=1000):\n                _click_el = _text_btn\n        except Exception:\n            pass\n\n    if not _click_el:\n        try:\n            _link = _click_root.get_by_role("link", name=_click_text, exact=False).first\n            if await _link.is_visible(timeout=1000):\n                _click_el = _link\n        except Exception:\n            pass\n\n    if not _click_el:\n        try:\n            _tab = _click_root.locator(f"[role=\'tab\']:has-text(\'{_click_text}\')").first\n            if await _tab.is_visible(timeout=1000):\n                _click_el = _tab\n        except Exception:\n            pass\n\n    if _click_el:\n        try:\n            await _click_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})\n            # P2-FalsePass: 记录 click 前的页面状态，用于检测假通过\n            _url_before = page.url\n            _blade_before = ""\n            try:\n                _blade_before = await _root.locator(".fxs-blade").first.get_attribute("id", timeout=500) or ""\n            except Exception:\n                pass\n\n            await _click_el.click(timeout={FAST_TIMEOUT})\n            await _asyncio.sleep(1)\n\n            # P2-FalsePass: 检测假通过 — click 成功但页面状态未变化\n            # 适用于导航类按钮（Next/Create/Submit 等），如果 URL 和 blade 都没变，可能是假通过\n            _url_after = page.url\n            _blade_after = ""\n            try:\n                _blade_after = await _root.locator(".fxs-blade").first.get_attribute("id", timeout=500) or ""\n            except Exception:\n                pass\n\n            _is_nav_button = any(_kw in _click_text.lower() for _kw in\n                ["next", "create", "submit", "save", "ok", "confirm", "review", "go", "continue"])\n            _url_changed = _url_before != _url_after\n            _blade_changed = _blade_before != _blade_after\n\n            if _is_nav_button and not _url_changed and not _blade_changed:\n                # 假通过：导航按钮点击成功但页面没变化\n                return _json.dumps({\n                    "status": "warning",\n                    "error": f"False-pass detected: click \'{_click_text}\' succeeded but URL and blade unchanged (possible dialog dismissed, loading spinner, or wrong button)",\n                    "clicked": {"label": _click_text, "url_before": _url_before, "url_after": _url_after},\n                    "false_pass": True\n                })\n\n            return _json.dumps({"status": "passed", "clicked": {"label": _click_text, "url_changed": _url_changed}})\n        except Exception as _e:\n            return _json.dumps({"status": "failed", "error": f"Click failed: {_e}"})\n    else:\n        return _json.dumps({"status": "failed", "error": f"\'{_click_text}\' not found in form context"})\n',
    }
    ACTION_HELPERS = {
        'fill': ['_intune_locate_form', '_intune_locate_input'],
        'clear': ['_intune_locate_form', '_intune_locate_input'],
        # P-Modal: _intune_select_option 内部 7 处用 _safe_escape_for_dropdown（cascade/value-reverse/失败兜底）
        'select': ['_intune_locate_form', '_intune_locate_dropdown', '_intune_select_option', '_intune_locate_radio', '_intune_locate_template_item', '_intune_locate_toggle', '_modal_is_open', '_safe_escape_for_dropdown'],
        'toggle': ['_intune_locate_form', '_intune_locate_toggle'],
        'click': ['_intune_locate_form'],
    }
    FALLBACK_BLOCK = 'else:\n    return _json.dumps({"status": "failed", "error": f"Unknown action \'{_action}\'"})\n'


IntuneFormExecutor.register()
