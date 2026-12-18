from loguru import logger as _logger
_CSS_PREFIX_DEFAULT = ".ant-"
import json as _json
import asyncio as _asyncio
from loguru import logger as _logger
_intent = _json.loads('{"action": "fill", "target": {"type": "input", "semantic_locator": {"label": "Test"}, "value": "val"}, "project": "testing_coworker"}')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = str(_target.get("type", "input")).strip().lower()
_type_aliases = {"error": "text", "error_message": "text", "validation": "text", "validation_error": "text", "message": "text", "help": "text"}
_target_type = _type_aliases.get(_target_type, _target_type)
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "form")
_label = _semantic.get("label", "")
_placeholder = _semantic.get("placeholder", "")
_text = _semantic.get("text", "") or _semantic.get("message", "")
_field_label = _semantic.get("field", "") or _semantic.get("field_label", "")
_index_raw = _semantic.get("index") or _semantic.get("ordinal") or _semantic.get("nth") or _semantic.get("row")
try:
    _field_index = int(_index_raw) - 1 if _index_raw is not None else None
except (ValueError, TypeError):
    _field_index = None
_ORDINAL_MAP = {
    "first": 1, "1st": 1, "1": 1,
    "second": 2, "2nd": 2, "2": 2,
    "third": 3, "3rd": 3, "3": 3,
    "fourth": 4, "4th": 4, "4": 4,
    "fifth": 5, "5th": 5, "5": 5,
    "sixth": 6, "6th": 6, "6": 6,
    "seventh": 7, "7th": 7, "7": 7,
    "eighth": 8, "8th": 8, "8": 8,
    "ninth": 9, "9th": 9, "9": 9,
    "tenth": 10, "10th": 10, "10": 10,
}
if _field_index is None and _index_raw is not None:
    _index_word = str(_index_raw).strip().lower()
    if _index_word in _ORDINAL_MAP:
        _field_index = _ORDINAL_MAP[_index_word] - 1
if _field_index is None and _field_label:
    _label_lower = _field_label.lower().strip()
    for _ord_word, _ord_num in _ORDINAL_MAP.items():
        _prefix_word = _ord_word + " "
        _prefix_the = "the " + _ord_word + " "
        if _label_lower.startswith(_prefix_the):
            _field_index = _ord_num - 1
            _field_label = _field_label[len("the " + _ord_word + " "):].strip()
            break
        if _label_lower.startswith(_prefix_word):
            _field_index = _ord_num - 1
            _field_label = _field_label[len(_ord_word + " "):].strip()
            break
    if _field_index is None:
        import re as _re_ord
        _match = _re_ord.match(r"^(the\s+)?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|4th|5th|6th|7th|8th|9th|10th|[1-9]|10)\s+(.+)$", _field_label, _re_ord.IGNORECASE)
        if _match:
            _ord_val = _match.group(2).lower()
            if _ord_val in _ORDINAL_MAP:
                _field_index = _ORDINAL_MAP[_ord_val] - 1
                _field_label = _match.group(3).strip().strip("'\"")
_value_raw = _target.get("value", "") or _intent.get("value", "")
_expected_raw = _intent.get("expected", None)
if not _value_raw and _expected_raw is not None and not isinstance(_expected_raw, bool):
    _value_raw = _expected_raw
elif not _value_raw and _expected_raw is not None and isinstance(_expected_raw, bool):
    if _target_type not in ("text",):
        _value_raw = _expected_raw
_value = _value_raw
if isinstance(_value, bool):
    _value = "true" if _value else "false"
elif _value is None:
    _value = ""
else:
    _value = str(_value)
_verify_type = (_target.get("verify_type") or _target.get("check_type") or _intent.get("verify_type") or _intent.get("check_type") or "").strip().lower()
if isinstance(_expected_raw, bool):
    _should_be = _expected_raw
elif isinstance(_expected_raw, str):
    _should_be = _expected_raw.strip().lower() not in ("false", "0", "no", "off")
else:
    _should_be = True
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)
_wait_load = _post.get("wait_load", True)
_key = _target.get("key", "") or _intent.get("key", "")
if not _key and _action == "keyboard" and _value:
    _key = _value
_logger.info(f"[CSS-Prefix] From snapshot: {_CSS_PREFIX}")
_SELECT_OPT_NOT_SEL_DIS = (
    _CSS_PREFIX + "select-item-option:not(" + _CSS_PREFIX + "select-item-option-selected):not(" + _CSS_PREFIX + "select-item-option-disabled)"
)
_SELECT_OPT_NOT_GRP_SEL_DIS = (
    _CSS_PREFIX + "select-item-option:not(" + _CSS_PREFIX + "select-item-option-group):not(" + _CSS_PREFIX + "select-item-option-selected):not(" + _CSS_PREFIX + "select-item-option-disabled)"
)
_SELECT_OPT_NOT_DIS = (
    _CSS_PREFIX + "select-item-option:not(" + _CSS_PREFIX + "select-item-option-disabled)"
)
_PICKER_OK_BUTTON_SEL_DUAL = _CSS_PREFIX + "picker-ok button"
_PICKER_RANGES_OK_BTN_SEL_DUAL = _CSS_PREFIX + "picker-ranges " + _CSS_PREFIX + "picker-ok " + _CSS_PREFIX + "btn"
_PICKER_FOOTER_BTN_PRIMARY_SEL_DUAL = _CSS_PREFIX + "picker-footer " + _CSS_PREFIX + "btn-primary"
_LABEL_RADIO_WRAPPER_SEL = "label" + _CSS_PREFIX + "radio-wrapper"
try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass
try:
    _spinner = page.locator(_CSS_PREFIX + "spin-spinning, .el-loading-mask")
    if await _spinner.first.count() > 0:
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass
_XPATH_UP_ANT_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ')][1]"
_XPATH_UP_EL_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ')][1]"
_XPATH_UP_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ') or contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ')][1]"
_MODAL_SCOPE_SELECTORS = (
    ".el-overlay:visible .el-dialog",
    ".el-dialog:visible",
    _SEL["modal_wrap_content"],
    _SEL["modal_content_visible"],
    _SEL["drawer_content_visible"],
    ".el-drawer:visible",
)
_form_type, _form = await _locate_form()
_form_type, _form = await _pin_form_to_modal_if_open(_form_type, _form)
if _action == "fill":
    _fill_trail = []
    _input_el = await _locate_input(_form_type, _form, _label, _placeholder, trail=_fill_trail, index=_field_index)
    # Fallback: form 内未找到 → 扩大到 page 级搜索（modal/drawer 内字段可能不在 form 标签内）
    if not _input_el and _form_type != "page":
        _input_el = await _locate_input("page", page, _label, _placeholder, trail=_fill_trail, index=_field_index)
    # P3.2: Extract actual_label discovered by probe (if any)
    _actual_label_learn = _extract_actual_label_from_trail(_fill_trail)
    if not _input_el:
        _result = {"status": "failed", "error": f"Input not found (label='{_label}', placeholder='{_placeholder}')"}
        _attach_probe_meta(_result, _actual_label_learn, _label, _fill_trail)
        return _json.dumps(_result)

    try:
        await _input_el.scroll_into_view_if_needed(timeout=500)
    except Exception:
        pass

    # Pre-fill visibility check — prevent false passes on hidden/disabled inputs
    try:
        _vis = await _input_el.is_visible(timeout=200)
        _ena = await _input_el.is_enabled(timeout=200)
        if not _vis:
            return _json.dumps({"status": "failed", "error": f"Input not visible for label='{_label}'"})
        if not _ena:
            return _json.dumps({"status": "failed", "error": f"Input not enabled for label='{_label}'"})
    except Exception:
        pass

    # Date picker: ant-picker + Element Plus el-date-editor (Hiring Deadline, PSA dates, etc.)
    if _is_date_field_intent(_label, _value) or await _is_date_picker_input(_input_el):
        _date_ok, _date_via, _date_str = await _fill_date_field(_input_el, _value)
        if _date_ok:
            return _json.dumps(_attach_probe_meta({"status": "passed", "filled": {"label": _label, "value": _date_str or _value, "via": _date_via, "captured_value": _date_str or _value}}, _actual_label_learn, _label, _fill_trail))
        return _json.dumps({"status": "failed", "error": f"Date picker fill failed: {_date_via}"})

    # TinyMCE rich text editor: fill via iframe's contenteditable body
    if await _is_tinymce_el(_input_el):
        try:
            _body = _input_el.frame_locator("iframe.tox-edit-area__iframe, iframe").locator("body[contenteditable='true'], body").first
            await _body.wait_for(state="visible", timeout={FAST_TIMEOUT})
            await _body.click(timeout={FAST_TIMEOUT})
            await page.keyboard.press("Control+a")
            await page.keyboard.press("Delete")
            await _body.fill(_value, timeout={FAST_TIMEOUT})
            _actual_text = (await _body.inner_text(timeout=1000) or "").strip()
            if str(_value).strip() and str(_value).strip() not in _actual_text:
                return _json.dumps({"status": "failed", "error": f"TinyMCE fill verification failed: expected '{_value}', actual '{_actual_text}'"})
            try:
                _dom_sig = await _extract_dom_signature(_input_el)
            except Exception:
                _dom_sig = None
            _result = _attach_probe_meta({"status": "passed", "filled": {"label": _label, "value": _value, "via": "tinymce", "field_index": _field_index, "captured_value": _value}}, _actual_label_learn, _label, _fill_trail, dom_signature=_dom_sig)
            return _json.dumps(_result)
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"TinyMCE fill failed: {_e}"})

    # Clear existing value (Ctrl+A → Delete)
    try:
        await _input_el.click(timeout={FAST_TIMEOUT})
        await page.keyboard.press("Control+a")
        await page.keyboard.press("Delete")
    except Exception:
        pass

    # Fill new value
    try:
        await _input_el.fill(_value, timeout={FAST_TIMEOUT})
    except Exception:
        try:
            await _input_el.click(timeout={FAST_TIMEOUT})
            await page.keyboard.type(_value, delay=30)
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Fill failed: {_e}"})

    # Ensure frontend frameworks observe the change before reporting success.
    try:
        await _input_el.evaluate(
            """(el) => {
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            }"""
        )
    except Exception:
        pass

    # Verify the selected field actually received the requested value.
    # P-Fix-ClearVerify: _value="" (clear) must also be verified, not short-circuited
    try:
        _actual_value = (await _input_el.input_value(timeout=500) or "").strip()
        _expected_value = (str(_value).strip() if _value is not None else "")
        if _actual_value != _expected_value:
            return _json.dumps({"status": "failed", "error": f"Fill verification failed: expected '{_expected_value}', actual '{_actual_value}'"})
    except Exception:
        pass

    # Testing Coworker/Element UI: keep focus on input so subsequent Enter triggers search.
    # Tab would blur the field and break keyboard-submit flows on this site.
    try:
        await _input_el.focus(timeout={FAST_TIMEOUT})
    except Exception:
        try:
            await _input_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            pass

    # P2-Fix: 填写完成后关闭可能残留的下拉框
    # 原因：autocomplete 组件的 click 会触发下拉框打开，fill 不会关闭它
    # 残留的下拉框会遮挡后续元素（如 Upload Files 按钮）
    # P-Modal: 用 _safe_escape_for_dropdown 避免误关 Create Project / 业务 modal
    try:
        await _safe_escape_for_dropdown()
    except Exception:
        pass

    # P4.7: Extract structural DOM signature for EAD learning
    # (only on success path where element reference is available)
    try:
        _dom_sig = await _extract_dom_signature(_input_el)
    except Exception:
        _dom_sig = None

    # P2-2: 轻量验证（<200ms）— 减少假阳性 passed
    _result = _attach_probe_meta({"status": "passed", "filled": {"label": _label, "value": _value, "field_index": _field_index, "captured_value": _value}}, _actual_label_learn, _label, _fill_trail, dom_signature=_dom_sig)
    _lw_warn = await _lightweight_verify_el(_input_el)
    if _lw_warn:
        _result["_verify_warning"] = _lw_warn
    return _json.dumps(_result)

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported action for form context: {_action}"})
