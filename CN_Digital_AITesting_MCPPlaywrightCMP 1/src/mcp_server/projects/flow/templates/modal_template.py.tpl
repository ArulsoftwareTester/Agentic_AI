import json as _json
import asyncio as _asyncio
import re as _re
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "button")
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "modal")
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_title = _semantic.get("title", "")
_value = _target.get("value", "") or _intent.get("value", "")
_key = _target.get("key", "") or _intent.get("key", "")
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)
_wait_load = _post.get("wait_load", True)
_wait_state = _post.get("wait_state", "visible")

# Resolve target text: priority label > text > title > value
_target_text = _label or _text or _title or _value

# Diagnostic dict (P5-ModalDiag) — 回传给 OutputSnapshot 用于 trace 面板展示
_diag = {
    "modal_found": False,
    "modal_selector": None,
    "modal_type": None,
    "before_action_tags": [],
    "after_action_tags": [],
    "button_found": False,
    "button_selector": None,
    "action_taken": None,
}

# Wait for page load
try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

# Fast spinner check
try:
    _spinner = page.locator("//div[contains(@class,'ant-spin-spinning') or contains(@class,'el-loading-mask')]")
    if await _spinner.first.is_visible(timeout=1000):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# ============================================================
# Helper: 等待内容就绪
# ============================================================
# OVERRIDDEN (P3-Cluster6 v8): flow modal uses shorter skeleton-wait (no collapse polling) for fast modal render; differs from shared canonical (domcontentloaded + skeleton + collapse polling) and centrifuge_pricing (networkidle for React API-driven render)
async def _wait_for_content_ready(target_text=None):
    # P-Speed: use domcontentloaded (fast) instead of networkidle (10s空等)
    try:
        await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
    except Exception:
        pass
    for _skel_sel in [".el-skeleton", ".ant-skeleton", ".skeleton-box", "[class*='skeleton']"]:
        try:
            _skel = page.locator(_skel_sel)
            if await _skel.first.is_visible(timeout=500):
                await _skel.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
    if target_text:
        try:
            await page.get_by_text(target_text, exact=False).first.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            pass


# P1-Cluster5 (v8): _locate_modal removed — byte-identical body deduped to
# shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared, so
# find_helper_block finds shared version. HELPER_NAMES still lists _locate_modal.


# P1-Cluster5 (v8): _locate_modal_button removed — byte-identical body deduped
# to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared, so
# find_helper_block finds shared version. HELPER_NAMES still lists _locate_modal_button.


# P6 (v6 Spec): _normalize_text removed — shared_ui_helpers.py.tpl
# canonical version is auto-prepended via _SHARED_HELPERS_STR (ExecutorBase.build L439).
# ============================================================
# Helper: 点击 + SPA 等待
# ============================================================
# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._click_with_spa_wait is a simple
# fallback (scroll_into_view + click, returns True/False). Project versions return
# richer types (dict/None/JSON) with SPA navigation waits, new-tab detection, and
# diagnostic fields. Keep this project-specific version for SPA-optimized behavior.
async def _click_with_spa_wait(el, wait_navigation=False):
    try:
        await el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass
    try:
        await el.click(timeout={FAST_TIMEOUT})
    except Exception:
        # fallback: force click
        try:
            await el.click(timeout={FAST_TIMEOUT}, force=True)
        except Exception as _e:
            return json.dumps({"status": "failed", "error": f"Click failed: {_e}"})

    _diag["action_taken"] = "clicked"
    if wait_navigation:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={NAV_TIMEOUT})
        except Exception:
            pass
    else:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        await _asyncio.sleep(0.3)
    return None


# P1-Cluster5 (v8): _collect_modal_tags removed — byte-identical body deduped
# to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared, so
# find_helper_block finds shared version. HELPER_NAMES still lists _collect_modal_tags.


# ============================================================
# Action: click — 点击 modal 内按钮（主要场景）
# ============================================================
if _action == "click":
    await _wait_for_content_ready(_target_text)

    _modal = await _locate_modal(_title or None)
    if _modal is None:
        # P-Fix-ModalNotFoundFallback: 当 LLM 把 context 设为 "modal" 但页面上没有 modal
        # 时（可能是 drawer/panel/inline filter），fallback 到全局查找按钮。
        # Evidence: runGuid=ef022a76 Step11 — More Filters 打开的是 drawer 非 modal，
        # LLM intent context="modal" → _locate_modal 返回 None → 直接报错。
        # 修复：fallback 到全局 page.locator 查找按钮文本，找到则点击。
        _fallback_btn = None
        try:
            _esc_text = _target_text.replace("'", "\\'")
            _btns = page.locator(
                f"button:has-text('{_esc_text}'), a:has-text('{_esc_text}'), [role='button']:has-text('{_esc_text}')"
            )
            _cnt = await _btns.count()
            for _i in range(_cnt):
                _cand = _btns.nth(_i)
                if await _cand.is_visible():
                    _fallback_btn = _cand
                    break
        except Exception:
            pass
        if _fallback_btn is not None:
            _err = await _click_with_spa_wait(_fallback_btn, _wait_nav)
            if _err:
                return _err
            return json.dumps({
                "status": "passed",
                "clicked": {"text": _target_text, "in": "page_fallback"},
                "diag": _diag,
                "exploration_trail": [
                    {"strategy": "locate_modal", "found": 0, "actual_label": None},
                    {"strategy": "page_fallback", "found": 1}
                ]
            })
        return json.dumps({
            "status": "failed",
            "error": f"No visible modal found for click (target_text='{_target_text}')",
            "diag": _diag,
            "exploration_trail": [
                {"strategy": "locate_modal", "found": 0, "actual_label": None},
                {"strategy": "page_fallback", "found": 0}
            ]
        })

    # 记录 before tags
    _diag["before_action_tags"] = await _collect_modal_tags(_modal)

    _btn = await _locate_modal_button(_modal, _target_text)
    if _btn is None:
        return json.dumps({
            "status": "failed",
            "error": f"Button '{_target_text}' not found in modal (modal_type={_diag['modal_type']}, selector={_diag['modal_selector']})",
            "diag": _diag,
            "exploration_trail": [{"strategy": "locate_modal_button", "found": 0, "actual_label": None, "modal_type": _diag["modal_type"]}]
        })

    _err = await _click_with_spa_wait(_btn, _wait_nav)
    if _err:
        return _err

    # 记录 after tags
    try:
        _diag["after_action_tags"] = await _collect_modal_tags(_modal)
    except Exception:
        pass

    return json.dumps({
        "status": "passed",
        "clicked": {"text": _target_text, "in": _diag["modal_type"]},
        "diag": _diag
    })


# ============================================================
# Action: submit — 提交 modal 表单（click primary button 的语义版）
# ============================================================
elif _action == "submit":
    await _wait_for_content_ready(_target_text)

    _modal = await _locate_modal(_title or None)
    if _modal is None:
        return json.dumps({
            "status": "failed",
            "error": f"No visible modal found for submit (target_text='{_target_text}')",
            "diag": _diag
        })

    _diag["before_action_tags"] = await _collect_modal_tags(_modal)

    # submit 时优先 primary button
    _btn = await _locate_modal_button(_modal, _target_text or "Confirm" or "OK" or "Submit")
    if _btn is None:
        # 尝试 primary class
        try:
            _primary = _modal.locator(".ant-btn-primary, .el-button--primary").first
            if await _primary.count() > 0:
                _btn = _primary
                _diag["button_found"] = True
                _diag["button_selector"] = ".ant-btn-primary/.el-button--primary"
        except Exception:
            pass

    if _btn is None:
        return json.dumps({
            "status": "failed",
            "error": f"Submit button '{_target_text}' not found in modal",
            "diag": _diag
        })

    _err = await _click_with_spa_wait(_btn, _wait_nav)
    if _err:
        return _err

    try:
        _diag["after_action_tags"] = await _collect_modal_tags(_modal)
    except Exception:
        pass

    return json.dumps({
        "status": "passed",
        "submitted": {"text": _target_text, "in": _diag["modal_type"]},
        "diag": _diag
    })


# ============================================================
# Action: verify — 验证 modal 内容
# ============================================================
elif _action == "verify":
    await _wait_for_content_ready(_target_text)

    _modal = await _locate_modal(_title or None)
    if _modal is None:
        return json.dumps({
            "status": "failed",
            "error": f"No visible modal found for verify (target_text='{_target_text}')",
            "diag": _diag
        })

    _diag["before_action_tags"] = await _collect_modal_tags(_modal)

    _expected_raw = _intent.get("expected", None)
    _expected_opts = []
    if _expected_raw is not None:
        _expected_opts = [str(x).strip() for x in str(_expected_raw).split(",") if str(x).strip()]

    # 布尔验证：expected="true"/"false"
    _is_bool_verify = (len(_expected_opts) == 1 and _expected_opts[0].lower() in ("true", "false", "1", "0", "yes", "no"))
    _expect_non_empty = _is_bool_verify and _expected_opts[0].lower() in ("true", "1", "yes")

    # 当 value 字段存在时，优先验证 value 文本可见性（而非 tags 非空）
    # 场景：验证错误信息 'Please enter Term Base Name' 是否显示
    if _is_bool_verify and _value:
        try:
            _value_visible = await _modal.get_by_text(_value, exact=False).first.is_visible(timeout={FAST_TIMEOUT})
            _verified = (_value_visible == _expect_non_empty)
            _diag["after_action_tags"] = _diag["before_action_tags"]
            return json.dumps({
                "status": "passed" if _verified else "failed",
                "verified": {
                    "label": _target_text,
                    "value": _value,
                    "bool_verify": _expected_opts[0],
                    "value_visible": _value_visible
                },
                "diag": _diag,
                "error": None if _verified else f"Modal content mismatch: expected={_expected_opts[0]}, value_visible={_value_visible}, value='{_value}'"
            })
        except Exception as _e:
            _diag["after_action_tags"] = _diag["before_action_tags"]
            return json.dumps({
                "status": "failed",
                "verified": {
                    "label": _target_text,
                    "value": _value,
                    "bool_verify": _expected_opts[0],
                    "value_visible": False
                },
                "diag": _diag,
                "error": f"Modal verify error: value='{_value}', error={str(_e)}"
            })

    if _is_bool_verify:
        # 验证 modal 内是否有内容（tags 非空）
        _has_content = len(_diag["before_action_tags"]) > 0
        _verified = (_has_content == _expect_non_empty)
        _diag["after_action_tags"] = _diag["before_action_tags"]
        return json.dumps({
            "status": "passed" if _verified else "failed",
            "verified": {
                "label": _target_text,
                "bool_verify": _expected_opts[0],
                "has_content": _has_content
            },
            "diag": _diag,
            "error": None if _verified else f"Modal content mismatch: expected={_expected_opts[0]}, has_content={_has_content}"
        })

    # 选项验证：expected 是具体值列表
    if _expected_opts:
        _actual = _diag["before_action_tags"]
        _missing = [x for x in _expected_opts if x not in _actual]
        _verified = (len(_missing) == 0)
        return json.dumps({
            "status": "passed" if _verified else "failed",
            "verified": {
                "label": _target_text,
                "expected": _expected_opts,
                "actual": _actual
            },
            "diag": _diag,
            "error": None if _verified else f"Modal verify mismatch: missing={_missing}"
        })

    # P1-Fix-Step14: radio/checkbox 状态验证（在 modal 内）
    # 场景：验证 modal 内 "No background music" 单选框选中状态
    # target.type=radio/checkbox + value=selected/unselected/checked/unchecked
    if _target_type in ("radio", "checkbox"):
        _radio_label = _value if _value.lower() not in ("", "true", "false", "checked", "unchecked", "selected", "unselected", "1", "0", "yes", "no", "on", "off") else _label
        # 在 modal 内定位 radio/checkbox（按 label 文本）
        _rc_el = None
        for _rc_sel in [
            f".ant-radio-wrapper:has-text('{_radio_label}')",
            f".ant-checkbox-wrapper:has-text('{_radio_label}')",
            f".el-radio:has-text('{_radio_label}')",
            f".el-checkbox:has-text('{_radio_label}')",
        ]:
            try:
                _candidate = _modal.locator(_rc_sel).first
                if await _candidate.is_visible(timeout=1500):
                    _rc_el = _candidate
                    break
            except Exception:
                continue
        if _rc_el is None:
            return json.dumps({
                "status": "failed",
                "error": f"{_target_type.capitalize()} '{_radio_label}' not found in modal",
                "diag": _diag
            })
        # 检查选中状态
        # B2: 替换为共享 helper _is_choice_checked（覆盖 ant-radio-wrapper-checked /
        # ant-radio-checked / aria-checked / input.checked 全部信号）
        _is_checked = False
        try:
            _is_checked = await _is_choice_checked(_rc_el)
        except Exception:
            pass
        # 解析期望状态：value="selected"/"checked" → True；value="unselected"/"unchecked" → False
        _v_lower = (_value or "").lower()
        if _v_lower in ("selected", "checked", "true", "1", "yes", "on"):
            _expected_checked = True
        elif _v_lower in ("unselected", "unchecked", "false", "0", "no", "off"):
            _expected_checked = False
        else:
            _expected_checked = True
        _verified = (_is_checked == _expected_checked)
        return json.dumps({
            "status": "passed" if _verified else "failed",
            "verified": {
                "label": _radio_label,
                "type": _target_type,
                "checked": _is_checked,
                "expected_checked": _expected_checked
            },
            "diag": _diag,
            "error": None if _verified else f"{_target_type.capitalize()} state mismatch (label='{_radio_label}', expected={_expected_checked}, actual={_is_checked})"
        })

    # 文本验证：验证 modal 内含目标文本
    if _target_text:
        try:
            _visible = await _modal.get_by_text(_target_text, exact=False).first.is_visible(timeout={FAST_TIMEOUT})
            return json.dumps({
                "status": "passed" if _visible else "failed",
                "verified": {"label": _target_text, "text_visible": _visible},
                "diag": _diag,
                "error": None if _visible else f"Text '{_target_text}' not visible in modal"
            })
        except Exception as _e:
            return json.dumps({
                "status": "failed",
                "error": f"Modal text verify error: {_e}",
                "diag": _diag
            })

    return json.dumps({"status": "passed", "verified": {"modal_visible": True}, "diag": _diag})


# ============================================================
# Action: fill — 在 modal 内填充表单字段
# ============================================================
elif _action == "fill":
    await _wait_for_content_ready(_target_text)

    _modal = await _locate_modal(_title or None)
    if _modal is None:
        return json.dumps({
            "status": "failed",
            "error": f"No visible modal found for fill (label='{_target_text}')",
            "diag": _diag
        })

    # 优先 ant-form-item
    try:
        _item = _modal.locator(".ant-form-item", has_text=_target_text).first
        if not await _item.is_visible(timeout={FAST_TIMEOUT}):
            _item = _modal.locator(".el-form-item", has_text=_target_text).first
        _input = _item.locator("input, textarea").first
        if await _input.count() > 0:
            await _input.fill(_value, timeout={FAST_TIMEOUT})
            _diag["action_taken"] = "filled"
            return json.dumps({"status": "passed", "filled": {"label": _target_text, "value": _value}, "diag": _diag})
    except Exception as _e:
        return json.dumps({"status": "failed", "error": f"Modal fill failed: {_e}", "diag": _diag})

    return json.dumps({"status": "failed", "error": f"Input field '{_target_text}' not found in modal", "diag": _diag})


# ============================================================
# Action: close — 关闭 modal
# ============================================================
elif _action == "close":
    _modal = await _locate_modal(_title or None)
    if _modal is None:
        return json.dumps({"status": "passed", "closed": {"via": "no_modal"}, "diag": _diag})

    # 优先点 X / Cancel
    for _close_sel in [".ant-modal-close", ".el-dialog__close", ".ant-modal-close-icon", "button[aria-label='Close']"]:
        try:
            _close_btn = _modal.locator(_close_sel).first
            if await _close_btn.count() > 0:
                await _close_btn.click(timeout={FAST_TIMEOUT})
                _diag["action_taken"] = "closed_via_x"
                return json.dumps({"status": "passed", "closed": {"via": _close_sel}, "diag": _diag})
        except Exception:
            continue

    # 尝试 Cancel 按钮
    _cancel = await _locate_modal_button(_modal, "Cancel" or "取消" or "Close")
    if _cancel is not None:
        _err = await _click_with_spa_wait(_cancel, _wait_nav)
        if _err:
            return _err
        _diag["action_taken"] = "closed_via_cancel"
        return json.dumps({"status": "passed", "closed": {"via": "cancel"}, "diag": _diag})

    # ESC 兜底
    try:
        await page.keyboard.press("Escape")
        _diag["action_taken"] = "closed_via_esc"
        return json.dumps({"status": "passed", "closed": {"via": "esc"}, "diag": _diag})
    except Exception as _e:
        return json.dumps({"status": "failed", "error": f"Modal close failed: {_e}", "diag": _diag})


# ============================================================
# Action: wait — 等待 modal 出现或消失
# ============================================================
elif _action == "wait":
    _wait_state = _post.get("state", "visible")
    if _wait_state == "hidden":
        # 等待 modal 消失
        for _sel in [".ant-modal-wrap:visible", ".el-dialog:visible", ".ant-modal-confirm:visible"]:
            try:
                _m = page.locator(_sel).first
                if await _m.count() > 0:
                    await _m.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
            except Exception:
                pass
        _diag["action_taken"] = "waited_hidden"
        return json.dumps({"status": "passed", "waited": {"state": "hidden"}, "diag": _diag})
    else:
        # 等待 modal 出现
        _modal = await _locate_modal(_title or None)
        if _modal is None:
            return json.dumps({"status": "failed", "error": "Modal not appeared after wait", "diag": _diag})
        _diag["action_taken"] = "waited_visible"
        return json.dumps({"status": "passed", "waited": {"state": "visible", "modal_type": _diag["modal_type"]}, "diag": _diag})


# ============================================================
# Action: select — select an option from a dropdown inside modal
# P-Fix-ModalSelect: modal context previously rejected 'select' action,
# causing failures like "Unsupported action 'select' in modal context"
# when a dropdown inside a modal needed to be interacted with.
# Case: runGuid=85bf4dd3 Step 4 — "Select Role" dropdown inside
# "Invite Members" modal → rejected because modal_template only supported
# click/submit/verify/fill/close/wait.
# ============================================================
elif _action == "select":
    await _wait_for_content_ready(_target_text)

    _modal = await _locate_modal(_title or None)
    if _modal is None:
        return json.dumps({
            "status": "failed",
            "error": f"No visible modal found for select (label='{_target_text}')",
            "diag": _diag
        })

    # Find the dropdown (ant-select/el-select) inside the modal by label
    _select_el = None
    for _sel_strategy in [
        lambda: _modal.locator(".ant-form-item", has_text=_target_text).first.locator(".ant-select").first,
        lambda: _modal.locator(".el-form-item", has_text=_target_text).first.locator(".el-select").first,
        lambda: _modal.locator(f".ant-select[aria-label*='{_target_text}']").first,
        lambda: _modal.locator(".ant-select").first,
    ]:
        try:
            _candidate = _sel_strategy()
            if await _candidate.count() > 0 and await _candidate.is_visible(timeout={FAST_TIMEOUT}):
                _select_el = _candidate
                break
        except Exception:
            continue

    if _select_el is None:
        return json.dumps({
            "status": "failed",
            "error": f"Dropdown '{_target_text}' not found in modal",
            "diag": _diag
        })

    # Click the dropdown to open it
    try:
        await _select_el.click(timeout={FAST_TIMEOUT})
        _diag["action_taken"] = "dropdown_opened"
    except Exception as _e:
        return json.dumps({"status": "failed", "error": f"Failed to click dropdown '{_target_text}': {_e}", "diag": _diag})

    # If a value is provided, select the matching option
    if _value:
        await _asyncio.sleep(0.5)
        _option_found = False
        for _opt_sel in [
            f".ant-select-dropdown:not([style*='display: none']) .ant-select-item-option[title='{_value}']",
            f".ant-select-dropdown:not([style*='display: none']) .ant-select-item-option:has-text('{_value}')",
            f".el-select-dropdown:not([style*='display: none']) .el-select-dropdown__item:has-text('{_value}')",
        ]:
            try:
                _opt = page.locator(_opt_sel).first
                if await _opt.count() > 0:
                    await _opt.click(timeout={FAST_TIMEOUT})
                    _option_found = True
                    _diag["action_taken"] = "option_selected"
                    break
            except Exception:
                continue
        if not _option_found:
            return json.dumps({"status": "failed", "error": f"Option '{_value}' not found in dropdown '{_target_text}'", "diag": _diag})

    return json.dumps({
        "status": "passed",
        "selected": {"label": _target_text, "value": _value or "(opened)"},
        "diag": _diag
    })


# ============================================================
# Fallback: unsupported action
# ============================================================
else:
    return json.dumps({
        "status": "failed",
        "error": f"Unsupported action '{_action}' in modal context. Supported: click, submit, verify, fill, select, close, wait.",
        "diag": _diag
    })
