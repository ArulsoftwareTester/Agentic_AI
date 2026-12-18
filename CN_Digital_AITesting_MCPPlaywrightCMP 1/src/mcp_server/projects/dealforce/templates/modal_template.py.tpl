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


# Dealforce modals use [role="dialog"] (Tailwind) or .ant-modal (Ant Design).
# networkidle ensures modal content renders after async open animation.
async def _wait_for_content_ready():
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass


# SPA-optimized click for modal buttons.
async def _click_with_spa_wait(locator):
    try:
        await locator.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        await locator.click(timeout={LOAD_TIMEOUT})
        return True
    except Exception:
        return False


# Locate a dialog/modal. Dealforce uses:
# - [role="dialog"] (Tailwind-styled modals)
# - .ant-modal (Ant Design modals)
# - [role="alertdialog"] (confirmation dialogs)
async def _locate_dialog(title=None):
    for _sel in (
        "[role='dialog']:visible",
        ".ant-modal:visible",
        ".ant-modal-wrap:not([style*='display: none']) .ant-modal",
        "[role='alertdialog']:visible",
        "div.fixed.inset-0 [role='dialog']",
        "div.fixed.inset-0 [role='alertdialog']",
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


# Wait for a dialog to appear (3 retries with 0.4s delay).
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


# Button name aliases for common modal actions.
_BUTTON_ALIASES = {
    "confirm": ("confirm", "ok", "yes", "save", "submit", "create", "update"),
    "cancel": ("cancel", "close", "no", "dismiss", "back"),
    "delete": ("delete", "remove", "trash", "confirm delete"),
    "deactivate": ("deactivate", "deactivate user", "confirm deactivation"),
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
    _seen = set()
    _out = []
    for _n in _names:
        _k = _n.strip().lower() if _n else ""
        if _k and _k not in _seen:
            _seen.add(_k)
            _out.append(_n.strip())
    return _out


# Locate a button inside a dialog. Searches footer area first (most common
# location for modal action buttons), then entire dialog.
async def _locate_dialog_button(dialog, button_text):
    _root = dialog
    if not _root:
        _root = await _wait_for_dialog()
    if not _root:
        _root = page

    _names = _button_name_variants(button_text)
    # Footer selectors: Tailwind flex containers + Ant Design modal footer
    _footer_sels = (
        "[class*='flex-col-reverse']",
        "[class*='sm:flex-row']",
        "[class*='justify-end']",
        ".ant-modal-footer",
        "footer",
        "div.gap-2",
    )

    for _name in _names:
        _btn_norm = _name.strip().lower()
        # Search in footer first
        for _footer_sel in _footer_sels:
            try:
                _footer = _root.locator(_footer_sel)
                if await _footer.count() == 0:
                    continue
                _btns = _footer.locator("button, [role='button'], .ant-btn")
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

        # By role name
        try:
            _btn = _root.get_by_role("button", name=_name, exact=False).first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
        except Exception:
            pass

        # CSS text match (Tailwind + Ant Design)
        for _sel in (
            f"button:has-text('{_name}')",
            f".ant-btn:has-text('{_name}')",
            f"[role='button']:has-text('{_name}')",
        ):
            try:
                _btn = _root.locator(_sel).first
                if await _btn.is_visible(timeout=800):
                    return _btn
            except Exception:
                continue

    # Last resort: iterate all buttons in dialog
    try:
        _btns = _root.locator("button, [role='button'], .ant-btn")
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
    for _name in [_target_text, "Save", "Submit", "Confirm", "OK", "Create", "Update"]:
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
    # Label[for] -> input
    if _label:
        try:
            _lbl = _dlg.locator(f"label:has-text('{_label}')").first
            _for = await _lbl.get_attribute("for")
            if _for:
                _inp = _dlg.locator(f"#{_for}").first
        except Exception:
            pass
    # Placeholder match
    if not _inp and _target_text:
        try:
            _inp = _dlg.locator(f"input[placeholder*='{_target_text}'], textarea[placeholder*='{_target_text}']").first
            if not await _inp.is_visible(timeout=500):
                _inp = None
        except Exception:
            pass
    # Ant Design form input
    if not _inp and _label:
        try:
            _inp = _dlg.locator(f".ant-form-item-label:has-text('{_label}') ~ .ant-form-item-control input").first
            if not await _inp.is_visible(timeout=500):
                _inp = None
        except Exception:
            pass
    # First visible input in dialog
    if not _inp:
        _inp = _dlg.locator("input, textarea").first
    if not _inp or not await _inp.is_visible(timeout={FAST_TIMEOUT}):
        return _json.dumps({"status": "failed", "error": f"Input '{_label}' not found in dialog"})
    await _inp.fill(_value or "")
    return _json.dumps({"status": "passed", "filled": {"label": _label, "value": _value}})

elif _action == "close":
    _dlg = await _locate_dialog(_title)
    for _name in [_target_text, "Cancel", "Close", "×", "Dismiss"]:
        if not _name:
            continue
        _btn = await _locate_dialog_button(_dlg, _name)
        if _btn:
            await _btn.click()
            return _json.dumps({"status": "passed", "closed": _name})
    # Ant Design close button (X icon in modal header)
    try:
        _close_btn = page.locator(".ant-modal-close, button[aria-label*='close' i]").first
        if await _close_btn.is_visible(timeout=500):
            await _close_btn.click()
            return _json.dumps({"status": "passed", "closed": "ant-modal-close"})
    except Exception:
        pass
    # Escape key fallback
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
        await page.locator("[role='dialog'], .ant-modal").first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
        return _json.dumps({"status": "passed", "waited": "dialog appeared"})
    except Exception:
        return _json.dumps({"status": "failed", "error": "Dialog wait timeout"})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported modal action '{_action}' for dealforce"})
