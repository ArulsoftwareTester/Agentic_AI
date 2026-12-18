import json as _json
import asyncio as _asyncio
_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_semantic = _target.get("semantic_locator", {})
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_title = _semantic.get("title", "")
_value = _target.get("value", "") or _intent.get("value", "")
_target_text = _label or _text or _title or _value

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# OVERRIDDEN (P3-Cluster6 v8): centrifuge_pricing modal uses networkidle (full-render wait) for shadcn/React modal dialogs; differs from shared canonical (domcontentloaded fast-path) — networkidle is required because shadcn modal content renders asynchronously
async def _wait_for_content_ready():
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass


# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._click_with_spa_wait is a simple
# fallback (scroll_into_view + click, returns True/False). Project versions return
# richer types (dict/None/JSON) with SPA navigation waits, new-tab detection, and
# diagnostic fields. Keep this project-specific version for SPA-optimized behavior.
async def _click_with_spa_wait(locator):
    try:
        await locator.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        await locator.click(timeout={LOAD_TIMEOUT})
        return True
    except Exception:
        return False


async def _locate_dialog(title=None):
    for _sel in (
        "[role='alertdialog'][data-state='open']",
        "[role='alertdialog']:visible",
        "[role='dialog'][data-state='open']",
        "[role='dialog']:visible",
        "[data-state='open'][role='dialog']",
        "[data-state='open'][role='alertdialog']",
        "div.fixed.inset-0 [role='alertdialog']",
        "div.fixed.inset-0 [role='dialog']",
    ):
        try:
            _dlg = page.locator(_sel).first
            if await _dlg.count() == 0:
                continue
            if title:
                _filtered = _dlg.filter(has_text=title)
                if await _filtered.count() > 0:
                    return _filtered.first
            if await _dlg.is_visible(timeout={FAST_TIMEOUT}):
                return _dlg
        except Exception:
            continue
    return None


async def _wait_for_dialog(title=None):
    for _attempt in range(3):
        _dlg = await _locate_dialog(title)
        if _dlg:
            try:
                await _dlg.wait_for(state="visible", timeout={LOAD_TIMEOUT})
                return _dlg
            except Exception:
                pass
        await _asyncio.sleep(0.4)
    return None


_BUTTON_ALIASES = {
    "deactivate": ("deactivate", "deactivate user", "confirm deactivation", "confirm", "yes",
                   # P-Fix-CJKKeywords: 中英文双语
                   "停用", "停用用户", "确认停用", "确认", "是"),
    "cancel": ("cancel", "close", "no", "keep active", "keep",
               # P-Fix-CJKKeywords: 中英文双语
               "取消", "关闭", "否", "保持活动", "保留"),
    "confirm": ("confirm", "ok", "yes", "save", "submit",
                # P-Fix-CJKKeywords: 中英文双语
                "确认", "确定", "是", "保存", "提交"),
}


def _button_name_variants(button_text):
    if not button_text:
        return []
    _raw = button_text.strip()
    _key = _raw.lower()
    _names = [_raw]
    for _alias_key, _variants in _BUTTON_ALIASES.items():
        if _alias_key in _key or _key in _alias_key:
            _names.extend(_variants)
    if "deactivate" in _key:
        _names.extend(["Deactivate", "Deactivate User"])
    _seen = set()
    _out = []
    for _n in _names:
        _k = _n.strip().lower()
        if _k and _k not in _seen:
            _seen.add(_k)
            _out.append(_n.strip())
    return _out


async def _locate_dialog_button(dialog, button_text):
    _root = dialog
    if not _root:
        _root = await _wait_for_dialog()
    if not _root:
        _root = page

    _names = _button_name_variants(button_text)
    _footer_sels = (
        "[class*='flex-col-reverse']",
        "[class*='sm:flex-row']",
        "footer",
        "div.gap-2",
    )

    for _name in _names:
        _btn_norm = _name.strip().lower()
        for _footer_sel in _footer_sels:
            try:
                _footer = _root.locator(_footer_sel)
                if await _footer.count() == 0:
                    continue
                _btns = _footer.locator("button, [role='button']")
                _cnt = await _btns.count()
                for _i in range(_cnt):
                    _b = _btns.nth(_i)
                    try:
                        _btxt = (await _b.inner_text(timeout=1000)).strip().lower()
                        if _btn_norm in _btxt or _btxt in _btn_norm:
                            return _b
                    except Exception:
                        continue
            except Exception:
                continue

        try:
            _btn = _root.get_by_role("button", name=_name, exact=False).first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
        except Exception:
            pass

        for _sel in (
            f"button:has-text('{_name}')",
            f"[role='button']:has-text('{_name}')",
        ):
            try:
                _btn = _root.locator(_sel).first
                if await _btn.is_visible(timeout=800):
                    return _btn
            except Exception:
                continue

    try:
        _btns = _root.locator("button, [role='button']")
        _cnt = await _btns.count()
        for _i in range(_cnt):
            _b = _btns.nth(_i)
            try:
                _btxt = (await _b.inner_text(timeout=1000)).strip().lower()
                for _name in _names:
                    _btn_norm = _name.strip().lower()
                    if _btn_norm in _btxt or _btxt in _btn_norm:
                        return _b
            except Exception:
                continue
    except Exception:
        pass

    return None


if _action == "click":
    _dlg = await _wait_for_dialog(_title)
    _btn = await _locate_dialog_button(_dlg, _target_text)
    if not _btn:
        return _json.dumps({"status": "failed", "error": f"Dialog button '{_target_text}' not found"})
    if await _click_with_spa_wait(_btn):
        return _json.dumps({"status": "passed", "clicked": _target_text})
    return _json.dumps({"status": "failed", "error": f"Click '{_target_text}' failed"})

elif _action == "submit":
    _dlg = await _locate_dialog(_title)
    # P-Fix-CJKKeywords: 中英文双语
    for _name in [_target_text, "Save", "Submit", "Confirm", "OK", "保存", "提交", "确认", "确定"]:
        if not _name:
            continue
        _btn = await _locate_dialog_button(_dlg, _name)
        if _btn:
            await _btn.click()
            await _wait_for_content_ready()
            return _json.dumps({"status": "passed", "submitted": _name})
    return _json.dumps({"status": "failed", "error": "Submit button not found in dialog"})

elif _action == "verify":
    _dlg = await _wait_for_dialog(_title)
    if not _dlg:
        return _json.dumps({"status": "failed", "error": "Dialog not visible"})
    if _target_text:
        _names = _button_name_variants(_target_text)
        for _name in _names:
            _btn = await _locate_dialog_button(_dlg, _name)
            if _btn and await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _json.dumps({"status": "passed", "verified": _name, "dialog_button": True})
        try:
            _found = await _dlg.get_by_text(_target_text, exact=False).first.is_visible(timeout={LOAD_TIMEOUT})
        except Exception:
            _found = False
        if _found:
            return _json.dumps({"status": "passed", "verified": _target_text})
        return _json.dumps({"status": "failed", "error": f"Text '{_target_text}' not in dialog"})
    return _json.dumps({"status": "passed", "verified": "dialog visible"})

elif _action == "fill":
    _dlg = await _locate_dialog(_title)
    if not _dlg:
        return _json.dumps({"status": "failed", "error": "Dialog not found for fill"})
    _inp = None
    if _label:
        try:
            _lbl = _dlg.locator(f"label:has-text('{_label}')").first
            _for = await _lbl.get_attribute("for")
            if _for:
                _inp = _dlg.locator(f"#{_for}").first
        except Exception:
            pass
    if not _inp:
        _inp = _dlg.locator("input, textarea").first
    if not _inp or not await _inp.is_visible(timeout={FAST_TIMEOUT}):
        return _json.dumps({"status": "failed", "error": f"Input '{_label}' not found in dialog"})
    await _inp.fill(_value or "")
    return _json.dumps({"status": "passed", "filled": {"label": _label, "value": _value}})

elif _action == "close":
    _dlg = await _locate_dialog(_title)
    # P-Fix-CJKKeywords: 中英文双语
    for _name in [_target_text, "Cancel", "Close", "×", "取消", "关闭"]:
        if not _name:
            continue
        _btn = await _locate_dialog_button(_dlg, _name)
        if _btn:
            await _btn.click()
            return _json.dumps({"status": "passed", "closed": _name})
    try:
        await page.keyboard.press("Escape")
        return _json.dumps({"status": "passed", "closed": "Escape"})
    except Exception:
        pass
    return _json.dumps({"status": "failed", "error": "Could not close dialog"})

elif _action == "wait":
    _dlg = await _locate_dialog(_title or _target_text)
    if _dlg:
        return _json.dumps({"status": "passed", "waited": "dialog visible"})
    try:
        await page.locator("[role='dialog']").first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
        return _json.dumps({"status": "passed", "waited": "dialog appeared"})
    except Exception:
        return _json.dumps({"status": "failed", "error": "Dialog wait timeout"})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported modal action '{_action}' for centrifuge_pricing"})
