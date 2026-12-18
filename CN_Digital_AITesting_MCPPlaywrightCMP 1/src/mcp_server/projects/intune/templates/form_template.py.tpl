import json as _json
import asyncio as _asyncio

_intent = _json.loads('__INTENT_JSON__')
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
_action = _intent.get("action", "fill")
_target = _intent.get("target", {})
_target_type = _target.get("type", "input")
_semantic = _target.get("semantic_locator", {})
_label = _semantic.get("label", "")
_placeholder = _semantic.get("placeholder", "")
_title = _semantic.get("title", "")
_alt_text = _semantic.get("alt_text", "")
_value = _target.get("value", "") or _intent.get("value", "")
_target_text = _label or _placeholder or _title or _alt_text

# P0-ExplorationTrail: 探路轨迹记录。每个 locate 函数的探路块记录结果，
# 失败时随返回值带出，供后端 DebugInfo 和 LLM 重试消费（星际争霸探地图）。
_trail = []

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

try:
    _spinner = page.locator("//div[contains(@class,'ms-Spinner') or contains(@class,'fxs-progress')]")
    if await _spinner.first.is_visible(timeout=1000):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass


async def _intune_locate_form():
    # P1 Fast-path: use semantic_snapshot if available (bypasses 6-layer cascade)
    _snap_form = _semantic_snapshot.get("form", {})
    if _snap_form:
        try:
            _blade_sel = _snap_form.get("blade_form")
            if _blade_sel:
                _blade_form = page.locator(_blade_sel).first
                if await _blade_form.is_visible(timeout=1000):
                    return ("snapshot-blade", _blade_form)
        except Exception:
            pass
        try:
            _modal_sel = _snap_form.get("modal_form")
            if _modal_sel:
                _modal = page.locator(_modal_sel).first
                if await _modal.is_visible(timeout=500):
                    return ("snapshot-modal", _modal)
        except Exception:
            pass
        try:
            _container_sel = _snap_form.get("container")
            if _container_sel:
                _container = page.locator(_container_sel).first
                if await _container.is_visible(timeout=500):
                    return ("snapshot-container", _container)
        except Exception:
            pass
    # Original 6-layer cascade (fallback when snapshot is empty or all snapshot selectors miss)
    try:
        _dialog = page.locator(".ms-Dialog:visible, .ms-Modal:visible, .fxs-popup:visible").first
        if await _dialog.is_visible(timeout=1500):
            return ("dialog", _dialog)
    except Exception:
        pass
    try:
        _iframe_frames = []
        for _f in page.frames:
            if _f == page:
                continue
            _iframe_frames.append(_f)
        for _f in _iframe_frames:
            try:
                _iframe_form = _f.locator("form, .ms-Dropdown, .ms-TextField, [data-automation-id], .fui-Dropdown").first
                if await _iframe_form.is_visible(timeout=3000):
                    return ("iframe", _f)
            except Exception:
                pass
    except Exception:
        pass
    try:
        _all_blades = page.locator(".fxs-blade:visible")
        _blade_count = await _all_blades.count()
        if _blade_count > 1:
            _last_blade = _all_blades.nth(_blade_count - 1)
            _blade_form = _last_blade.locator("form, .ms-Dropdown, .ms-TextField, [data-automation-id]").first
            if await _blade_form.is_visible(timeout=3000):
                return ("blade-form", _blade_form)
    except Exception:
        pass
    try:
        _blade_form = page.locator(".fxs-blade-content form").first
        if await _blade_form.is_visible(timeout=1500):
            return ("blade-form", _blade_form)
    except Exception:
        pass
    try:
        _blade_content = page.locator(".fxs-blade-content").first
        if await _blade_content.is_visible(timeout=1500):
            return ("blade-content", _blade_content)
    except Exception:
        pass
    return ("page", page)


async def _intune_locate_input(form_type, form, label, placeholder):
    _root = form if form_type != "page" else page

    # P1 Fast-path: use semantic_snapshot for input location
    _snap_form = _semantic_snapshot.get("form", {})
    if _snap_form and label:
        try:
            _label_sel = _snap_form.get("item_label")
            if _label_sel:
                _lbl = _root.locator(f"{_label_sel}:has-text('{label}')").first
                if await _lbl.is_visible(timeout=1000):
                    _for_attr = await _lbl.get_attribute("for")
                    if _for_attr:
                        _input = _root.locator(f"#{_for_attr}").first
                        if await _input.is_visible(timeout=500):
                            return _input
                    _field_parent = _lbl.locator("xpath=ancestor::div[contains(@class,'ms-TextField') or contains(@class,'ms-SearchBox') or contains(@class,'ms-DatePicker')][1]")
                    if await _field_parent.is_visible(timeout=500):
                        _input = _field_parent.locator("input, textarea").first
                        if await _input.is_visible(timeout=500):
                            return _input
        except Exception:
            pass

    if label:
        try:
            _lbl = _root.locator(f"label:has-text('{label}')").first
            if await _lbl.is_visible(timeout=1500):
                _for_attr = await _lbl.get_attribute("for")
                if _for_attr:
                    _input = _root.locator(f"#{_for_attr}").first
                    if await _input.is_visible(timeout=1000):
                        return _input
        except Exception:
            pass

    if label:
        try:
            _ms_label = _root.locator(f".ms-Label:has-text('{label}')").first
            if await _ms_label.is_visible(timeout=1500):
                _field_parent = _ms_label.locator("xpath=ancestor::div[contains(@class,'ms-TextField') or contains(@class,'ms-SearchBox') or contains(@class,'ms-DatePicker')][1]")
                if await _field_parent.is_visible(timeout=1000):
                    _input = _field_parent.locator("input").first
                    if await _input.is_visible(timeout=1000):
                        return _input
        except Exception:
            pass

    if label:
        try:
            _auto_id = _root.locator(f"[data-automation-id='{label}']").first
            if await _auto_id.is_visible(timeout=1500):
                _input = _auto_id.locator("input, textarea").first
                if await _input.is_visible(timeout=1000):
                    return _input
        except Exception:
            pass

    if label:
        try:
            _aria_input = _root.locator(f"input[aria-label*='{label}'], textarea[aria-label*='{label}']").first
            if await _aria_input.is_visible(timeout=1500):
                return _aria_input
        except Exception:
            pass

    if placeholder:
        try:
            _input = _root.locator(f"input[placeholder*='{placeholder}'], textarea[placeholder*='{placeholder}']").first
            if await _input.is_visible(timeout=1500):
                return _input
        except Exception:
            pass

    if label:
        try:
            _input = _root.get_by_label(label).first
            if await _input.is_visible(timeout=1000):
                return _input
        except Exception:
            pass

    if placeholder:
        try:
            _input = _root.get_by_placeholder(placeholder).first
            if await _input.is_visible(timeout=1000):
                return _input
        except Exception:
            pass

    if label and not placeholder:
        try:
            _input = _root.locator(f"input[placeholder*='{label}'], textarea[placeholder*='{label}']").first
            if await _input.is_visible(timeout=1000):
                return _input
        except Exception:
            pass
        try:
            _input = _root.get_by_placeholder(label).first
            if await _input.is_visible(timeout=1000):
                return _input
        except Exception:
            pass

    if placeholder and not label:
        try:
            _input = _root.get_by_label(placeholder).first
            if await _input.is_visible(timeout=1000):
                return _input
        except Exception:
            pass

    try:
        _all_inputs = _root.locator("input[type='text'], input:not([type]), textarea, input[placeholder], input.ms-TextField-field, input.ms-SearchBox-field")
        _count = await _all_inputs.count()
        if _count > 0:
            for _i in range(min(_count, 5)):
                _cand = _all_inputs.nth(_i)
                try:
                    if await _cand.is_visible(timeout=500):
                        _ph = await _cand.get_attribute("placeholder")
                        if _ph and len(_ph) > 3:
                            return _cand
                except Exception:
                    continue
    except Exception:
        pass

    return None


async def _intune_locate_dropdown(form_type, form, label, value=None):
    # P2-FixRoot: 优先使用 _intune_locate_form 检测到的上下文（可能是 iframe），
    #   如果是 iframe，必须用 iframe 的 locator 才能找到里面的 combobox。
    #   只有当 form_type 是 page 或所有 iframe 策略都失败时，才回退到 page 级别。
    # 根因：Azure portal 的表单控件可能在 iframe 中，page.locator 找不到 iframe 内的元素。
    _form_type, _form_root = await _intune_locate_form()
    _root = _form_root if _form_type == "iframe" else page

    # P2-WaitBlade: 等待 blade 加载完成（Step4 选 Platform 后页面可能刷新）
    try:
        await _root.wait_for_selector(".fxs-blade-loading, .ms-Spinner", state="hidden", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    await _asyncio.sleep(1.0)

    # P2-ScrollToDropdown: 滚动到包含目标 label 的区域，避免 combobox 在视口外
    if label:
        try:
            await _root.evaluate(
                """(target) => {
                    const labels = document.querySelectorAll("label[id*='form-label']");
                    for (const lbl of labels) {
                        const t = (lbl.innerText || '').trim();
                        if (t.toLowerCase().includes(target.toLowerCase())) {
                            lbl.scrollIntoView({block: 'center', behavior: 'instant'});
                            return true;
                        }
                    }
                    const combos = document.querySelectorAll("div[role='combobox']");
                    for (const cb of combos) {
                        cb.scrollIntoView({block: 'center', behavior: 'instant'});
                    }
                    return false;
                }""",
                label
            )
        except Exception:
            pass
        await _asyncio.sleep(0.5)

    # P2-JSFindVisible: 用 JS 直接找可见的 combobox（Playwright is_visible 可能误判）
    # 根因：Azure portal 的 combobox 可能在隐藏的 blade 里，或被 CSS 隐藏
    # 此策略用 JS 检查 offsetParent 和 getBoundingClientRect，找到真正可见的 combobox
    if label:
        try:
            _js_result = await _root.evaluate(
                """(target) => {
                    const targetLower = target.toLowerCase();
                    const combos = document.querySelectorAll("div[role='combobox']");
                    const debugInfo = [];
                    for (let i = 0; i < combos.length; i++) {
                        const cb = combos[i];
                        const rect = cb.getBoundingClientRect();
                        const style = window.getComputedStyle(cb);
                        const offsetParent = cb.offsetParent;
                        const hasSize = rect.width > 0 && rect.height > 0;
                        const notHidden = style.display !== 'none' && style.visibility !== 'hidden' && style.opacity !== '0';
                        const isVisible = hasSize && notHidden && offsetParent !== null;
                        const labelledby = cb.getAttribute('aria-labelledby');
                        let labelText = '';
                        if (labelledby) {
                            const lblEl = document.getElementById(labelledby);
                            if (lblEl) labelText = (lblEl.innerText || '').trim();
                        }
                        const cbText = (cb.innerText || '').trim();
                        debugInfo.push({idx: i, visible: isVisible, w: rect.width, h: rect.height, labelText: labelText, cbText: cbText});
                        if (isVisible && (labelText.toLowerCase().includes(targetLower) || cbText.toLowerCase().includes(targetLower))) {
                            return {found: true, idx: i, debug: debugInfo};
                        }
                    }
                    return {found: false, idx: -1, debug: debugInfo};
                }""",
                label
            )
            if isinstance(_js_result, dict) and _js_result.get("found"):
                _cb_idx = _js_result.get("idx", -1)
                # P2-FixLocator: 用 nth(idx) 定位，不用属性标记（属性标记会被清除导致 locator 失效）
                _target_cb = _root.locator("div[role='combobox']").nth(_cb_idx)
                _trail.append({"strategy": "js-find-visible", "selector": "JS:role=combobox+visible+label-match", "found": 1, "visible": 1, "sample_text": f"idx={_cb_idx}"})
                return _target_cb
            else:
                _debug = _js_result.get("debug", []) if isinstance(_js_result, dict) else []
                _trail.append({"strategy": "js-find-visible", "selector": "JS:role=combobox+visible+label-match", "found": len(_debug), "visible": sum(1 for d in _debug if d.get("visible")), "sample_text": str(_debug[:2])[:200]})
        except Exception as _e:
            _trail.append({"strategy": "js-find-visible", "selector": "JS", "found": 0, "visible": 0, "sample_text": str(_e)[:100]})

    if label:
        try:
            _sel = f"label[id*='form-label'][class*='azc']:has-text('{label}')"
            _azc_label = _root.locator(_sel).first
            _found = await _azc_label.is_visible(timeout=1500)
            if _found:
                _for_attr = await _azc_label.get_attribute("for")
                if _for_attr:
                    _azc_dd = _root.locator(f"[aria-labelledby='{_for_attr}'][role='combobox']").first
                    _dd_vis = await _azc_dd.is_visible(timeout=1000)
                    if _dd_vis:
                        _trail.append({"strategy": "azc-label", "selector": _sel, "found": 1, "visible": 1, "sample_text": label})
                        return _azc_dd
            _trail.append({"strategy": "azc-label", "selector": _sel, "found": 1 if _found else 0, "visible": 1 if _found else 0, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "azc-label", "selector": f"has-text('{label}')", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = "label[id*='form-label']"
            _azc_labels = await _root.locator(_sel).all()
            _matched = 0
            for _al in _azc_labels:
                try:
                    _al_text = await _al.text_content()
                    if _al_text and label.lower() in _al_text.lower():
                        _matched += 1
                        _al_id = await _al.get_attribute("id")
                        if _al_id:
                            _azc_dd = _root.locator(f"[aria-labelledby*='{_al_id}'][role='combobox']").first
                            if await _azc_dd.is_visible(timeout=1000):
                                _trail.append({"strategy": "form-label-all", "selector": _sel, "found": len(_azc_labels), "visible": _matched, "sample_text": _al_text[:30] if _al_text else ""})
                                return _azc_dd
                except Exception:
                    continue
            _trail.append({"strategy": "form-label-all", "selector": _sel, "found": len(_azc_labels), "visible": _matched, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "form-label-all", "selector": "label[id*='form-label']", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = "div.fxc-dropdown-placeholder[role='combobox'], div.azc-formControl[role='combobox']"
            _all_fxc = await _root.locator(_sel).all()
            _matched = 0
            for _azc_dd in _all_fxc:
                try:
                    # P2-ScrollFirst: 先 scroll_into_view，再判断 is_visible
                    # 根因：combobox 可能在视口外，is_visible 返回 false
                    try:
                        await _azc_dd.scroll_into_view_if_needed(timeout=2000)
                    except Exception:
                        pass
                    if not await _azc_dd.is_visible(timeout=1000):
                        # P2-JSVisibilityCheck: Playwright is_visible 可能误判，用 JS 复核
                        try:
                            _vis_info = await _azc_dd.evaluate(
                                """(el) => {
                                    const rect = el.getBoundingClientRect();
                                    const style = window.getComputedStyle(el);
                                    const hasSize = rect.width > 0 && rect.height > 0;
                                    const notHidden = style.display !== 'none' && style.visibility !== 'hidden' && style.opacity !== '0';
                                    return {visible: hasSize && notHidden, w: rect.width, h: rect.height, display: style.display, visibility: style.visibility};
                                }"""
                            )
                            if not (_vis_info and _vis_info.get("visible")):
                                continue
                        except Exception:
                            continue
                    # P2-FixText: text_content() 可能返回空（Azure portal 用 data-bind 渲染文本）
                    # 用 inner_text() 重试，再通过 aria-labelledby 反查 label 文本
                    _dd_text = await _azc_dd.text_content()
                    if not _dd_text:
                        try:
                            _dd_text = await _azc_dd.inner_text(timeout=500)
                        except Exception:
                            _dd_text = ""
                    if _dd_text and label.lower() in _dd_text.lower():
                        _matched += 1
                        _trail.append({"strategy": "fxc-dropdown-placeholder", "selector": _sel, "found": len(_all_fxc), "visible": _matched, "sample_text": _dd_text[:30]})
                        return _azc_dd
                    # 如果文本为空，通过 aria-labelledby 反查 label 文本
                    _cb_label_id = await _azc_dd.get_attribute("aria-labelledby")
                    if _cb_label_id:
                        _cb_label = _root.locator(f"#{_cb_label_id}").first
                        _cb_label_text = ""
                        try:
                            _cb_label_text = await _cb_label.text_content(timeout=500) or ""
                        except Exception:
                            pass
                        if _cb_label_text and label.lower() in _cb_label_text.lower():
                            _matched += 1
                            _trail.append({"strategy": "fxc-dropdown-placeholder", "selector": _sel, "found": len(_all_fxc), "visible": _matched, "sample_text": f"label:{_cb_label_text[:30]}"})
                            return _azc_dd
                except Exception:
                    continue
            _trail.append({"strategy": "fxc-dropdown-placeholder", "selector": _sel, "found": len(_all_fxc), "visible": _matched, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "fxc-dropdown-placeholder", "selector": "fxc-dropdown", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = "div[role='combobox'][aria-labelledby*='form-label']"
            _all_combos = await _root.locator(_sel).all()
            _matched = 0
            for _cb in _all_combos:
                try:
                    _cb_label_id = await _cb.get_attribute("aria-labelledby")
                    if _cb_label_id:
                        _cb_label = _root.locator(f"#{_cb_label_id}").first
                        _cb_label_text = await _cb_label.text_content()
                        if _cb_label_text and label.lower() in _cb_label_text.lower():
                            # P2-ScrollAndCheck: 滚动到 combobox 并用 JS 复核可见性
                            try:
                                await _cb.scroll_into_view_if_needed(timeout=2000)
                            except Exception:
                                pass
                            _cb_vis = await _cb.is_visible(timeout=1000)
                            if not _cb_vis:
                                try:
                                    _vis_info = await _cb.evaluate(
                                        """(el) => {
                                            const rect = el.getBoundingClientRect();
                                            const style = window.getComputedStyle(el);
                                            return rect.width > 0 && rect.height > 0 && style.display !== 'none' && style.visibility !== 'hidden';
                                        }"""
                                    )
                                    if not _vis_info:
                                        continue
                                except Exception:
                                    continue
                            _matched += 1
                            return _cb
                except Exception:
                    continue
            _trail.append({"strategy": "combobox-by-label", "selector": _sel, "found": len(_all_combos), "visible": _matched, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "combobox-by-label", "selector": "role=combobox", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = f"[data-automation-id='{label}'][role='combobox'], [data-automation-id='{label}'] [role='combobox']"
            _azc_dd = _root.locator(_sel).first
            _found = await _azc_dd.is_visible(timeout=1500)
            if _found:
                _trail.append({"strategy": "data-automation-id", "selector": _sel, "found": 1, "visible": 1, "sample_text": label})
                return _azc_dd
            _trail.append({"strategy": "data-automation-id", "selector": _sel, "found": 0, "visible": 0, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "data-automation-id", "selector": f"data-automation-id='{label}'", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = f".ms-Label:has-text('{label}')"
            _ms_label = _root.locator(_sel).first
            _found = await _ms_label.is_visible(timeout=1500)
            if _found:
                _dd_parent = _ms_label.locator("xpath=ancestor::div[contains(@class,'ms-Dropdown')][1]")
                _parent_vis = await _dd_parent.is_visible(timeout=1000)
                if _parent_vis:
                    _dd_btn = _dd_parent.locator("button.ms-Dropdown-select, div.ms-Dropdown-container").first
                    if await _dd_btn.is_visible(timeout=1000):
                        _trail.append({"strategy": "ms-Label-ancestor", "selector": _sel, "found": 1, "visible": 1, "sample_text": label})
                        return _dd_btn
            _trail.append({"strategy": "ms-Label-ancestor", "selector": _sel, "found": 1 if _found else 0, "visible": 1 if _found else 0, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "ms-Label-ancestor", "selector": f"ms-Label:has-text('{label}')", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = f".ms-Dropdown[aria-label*='{label}']"
            _dd = _root.locator(_sel).first
            _found = await _dd.is_visible(timeout=1500)
            if _found:
                _dd_btn = _dd.locator("button.ms-Dropdown-select").first
                if await _dd_btn.is_visible(timeout=1000):
                    _trail.append({"strategy": "ms-Dropdown-aria", "selector": _sel, "found": 1, "visible": 1, "sample_text": label})
                    return _dd_btn
            _trail.append({"strategy": "ms-Dropdown-aria", "selector": _sel, "found": 1 if _found else 0, "visible": 1 if _found else 0, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "ms-Dropdown-aria", "selector": f"ms-Dropdown[aria-label*='{label}']", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = f"[data-automation-id='{label}'].ms-Dropdown, [data-automation-id='{label}'] .ms-Dropdown"
            _auto_dd = _root.locator(_sel).first
            _found = await _auto_dd.is_visible(timeout=1500)
            if _found:
                _dd_btn = _auto_dd.locator("button.ms-Dropdown-select").first
                if await _dd_btn.is_visible(timeout=1000):
                    _trail.append({"strategy": "data-auto-ms-Dropdown", "selector": _sel, "found": 1, "visible": 1, "sample_text": label})
                    return _dd_btn
            _trail.append({"strategy": "data-auto-ms-Dropdown", "selector": _sel, "found": 1 if _found else 0, "visible": 1 if _found else 0, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "data-auto-ms-Dropdown", "selector": f"data-automation-id='{label}'+ms-Dropdown", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = f"label:has-text('{label}')"
            _lbl = _root.locator(_sel).first
            _found = await _lbl.is_visible(timeout=1500)
            if _found:
                _for_attr = await _lbl.get_attribute("for")
                if _for_attr:
                    _dd = _root.locator(f"#{_for_attr}").locator("xpath=ancestor::div[contains(@class,'ms-Dropdown')][1]")
                    if await _dd.is_visible(timeout=1000):
                        _dd_btn = _dd.locator("button.ms-Dropdown-select").first
                        if await _dd_btn.is_visible(timeout=1000):
                            _trail.append({"strategy": "generic-label-for", "selector": _sel, "found": 1, "visible": 1, "sample_text": label})
                            return _dd_btn
            _trail.append({"strategy": "generic-label-for", "selector": _sel, "found": 1 if _found else 0, "visible": 1 if _found else 0, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "generic-label-for", "selector": f"label:has-text('{label}')", "found": 0, "visible": 0, "sample_text": ""})

    if label:
        try:
            _sel = f".ms-Dropdown-titleIsPlaceHolder:has-text('{label}')"
            _ph_dd = _root.locator(_sel).first
            _found = await _ph_dd.is_visible(timeout=1500)
            if _found:
                _dd_parent = _ph_dd.locator("xpath=ancestor::div[contains(@class,'ms-Dropdown')][1]")
                _dd_btn = _dd_parent.locator("button.ms-Dropdown-select").first
                if await _dd_btn.is_visible(timeout=1000):
                    _trail.append({"strategy": "ms-Dropdown-placeholder", "selector": _sel, "found": 1, "visible": 1, "sample_text": label})
                    return _dd_btn
            _trail.append({"strategy": "ms-Dropdown-placeholder", "selector": _sel, "found": 1 if _found else 0, "visible": 1 if _found else 0, "sample_text": ""})
        except Exception:
            _trail.append({"strategy": "ms-Dropdown-placeholder", "selector": f"ms-Dropdown-titleIsPlaceHolder:has-text('{label}')", "found": 0, "visible": 0, "sample_text": ""})

    try:
        _sel = ".ms-Dropdown"
        _all_dd = _root.locator(_sel)
        _count = await _all_dd.count()
        if _count == 1:
            _dd_btn = _all_dd.locator("button.ms-Dropdown-select").first
            if await _dd_btn.is_visible(timeout=1000):
                _trail.append({"strategy": "single-ms-Dropdown", "selector": _sel, "found": _count, "visible": 1, "sample_text": ""})
                return _dd_btn
        _trail.append({"strategy": "single-ms-Dropdown", "selector": _sel, "found": _count, "visible": 0, "sample_text": ""})
    except Exception:
        _trail.append({"strategy": "single-ms-Dropdown", "selector": ".ms-Dropdown", "found": 0, "visible": 0, "sample_text": ""})

    # P2-FallbackUnique: 当所有 label 匹配策略都失败时，用 JS 找唯一可见的 combobox
    # 根因：LLM 路由的 label 可能与实际 combobox label 不一致（如 LLM 识别 'Templates'，
    #   实际是 'Select profile type'）。此时如果页面上只有 1 个可见 combobox，直接返回它。
    # 安全条件：仅当可见 combobox 数量 == 1 时才返回，避免选错。
    try:
        _fb_result = await _root.evaluate(
            """() => {
                const combos = document.querySelectorAll("div[role='combobox']");
                const visibleCombos = [];
                for (let i = 0; i < combos.length; i++) {
                    const cb = combos[i];
                    const rect = cb.getBoundingClientRect();
                    const style = window.getComputedStyle(cb);
                    const hasSize = rect.width > 0 && rect.height > 0;
                    const notHidden = style.display !== 'none' && style.visibility !== 'hidden' && style.opacity !== '0';
                    const isVisible = hasSize && notHidden && cb.offsetParent !== null;
                    if (isVisible) {
                        const labelledby = cb.getAttribute('aria-labelledby');
                        let labelText = '';
                        if (labelledby) {
                            const lblEl = document.getElementById(labelledby);
                            if (lblEl) labelText = (lblEl.innerText || '').trim();
                        }
                        visibleCombos.push({idx: i, labelText: labelText, cbText: (cb.innerText || '').trim()});
                    }
                }
                return {count: visibleCombos.length, combos: visibleCombos};
            }"""
        )
        if isinstance(_fb_result, dict):
            _fb_count = _fb_result.get("count", 0)
            _fb_combos = _fb_result.get("combos", [])
            if _fb_count == 1:
                _fb_idx = _fb_combos[0].get("idx", -1)
                _fb_label = _fb_combos[0].get("labelText", "")
                _trail.append({"strategy": "fallback-unique-combobox", "selector": "JS:role=combobox+visible+unique", "found": _fb_count, "visible": _fb_count, "sample_text": f"idx={_fb_idx},label={_fb_label[:30]}"})
                return _root.locator("div[role='combobox']").nth(_fb_idx)
            else:
                _trail.append({"strategy": "fallback-unique-combobox", "selector": "JS:role=combobox+visible+unique", "found": _fb_count, "visible": _fb_count, "sample_text": str([c.get("labelText","")[:20] for c in _fb_combos[:3]])[:200]})
    except Exception as _e:
        _trail.append({"strategy": "fallback-unique-combobox", "selector": "JS", "found": 0, "visible": 0, "sample_text": str(_e)[:100]})

    # ── P1.5: value-reverse-match 3-Tier 策略 ──
    # 场景：LLM 路由的 label 与实际 combobox label 不一致（如 LLM 识别 'Templates'，
    #   实际是 'Select profile type'），且页面上有多个可见 combobox。
    # 策略：通过 value（要选的选项值）反向匹配——展开哪个 combobox 能找到该 value 的选项。
    # 3-Tier 设计（批判性接受 review：避免点击副作用）：
    #   Tier 1: 无副作用——通过 aria-controls 读取关联 listbox 的选项文本（不点击）
    #   Tier 2: 受控点击——带 URL 快照守卫，点击后检查选项，不符则 Escape 恢复
    #   Tier 3: 优雅放弃——所有 Tier 都失败则返回 None
    # P1.5-LabelAsValue: 当 LLM 把选项值误填到 label（如 "Select Email" → label="Email", value=""），
    #   且所有 label 匹配策略失败后，用 label 作为 value 进行 reverse-match / cascade-probe。
    _vr_value = ""
    if value and str(value).strip():
        _vr_value = str(value).strip()
    elif label and str(label).strip():
        # label 作为 value 的 fallback（LLM 路由错误补偿）
        _vr_value = str(label).strip()
        _trail.append({
            "strategy": "label-as-value-fallback", "found": 0,
            "note": f"LLM put option value in label, using label='{_vr_value}' as value for reverse-match"
        })

    if _vr_value:
        _vr_value_lower = _vr_value.lower()
        # _vr_label 用于 cascade-probe：检查哪个 combobox 的选项含此 label（级联触发条件）
        # 在 label-as-value 场景下，_vr_label 与 _vr_value 相同（都是原始 label）
        _vr_label = str(label).strip() if label else _vr_value

        # 先收集所有可见 combobox 的索引
        _visible_combobox_indices = []
        try:
            _vr_combos = await _root.evaluate(
                """() => {
                    const combos = document.querySelectorAll("div[role='combobox']");
                    const visibleIndices = [];
                    for (let i = 0; i < combos.length; i++) {
                        const cb = combos[i];
                        const rect = cb.getBoundingClientRect();
                        const style = window.getComputedStyle(cb);
                        const hasSize = rect.width > 0 && rect.height > 0;
                        const notHidden = style.display !== 'none' && style.visibility !== 'hidden' && style.opacity !== '0';
                        const isVisible = hasSize && notHidden && cb.offsetParent !== null;
                        if (isVisible) visibleIndices.push(i);
                    }
                    return visibleIndices;
                }"""
            )
            if isinstance(_vr_combos, list):
                _visible_combobox_indices = _vr_combos
        except Exception:
            pass

        # 仅当有多个可见 combobox 时才启用 value-reverse-match（单个已被 fallback-unique 处理）
        _vr_cascade_attempted = False
        if len(_visible_combobox_indices) >= 2:
            # ── Tier 1: aria-controls 无副作用读取（PREFERRED） ──
            try:
                _tier1_result = await _root.evaluate(
                """(targetValue) => {
                    const targetLower = targetValue.toLowerCase();
                    const combos = document.querySelectorAll("div[role='combobox']");
                    for (let i = 0; i < combos.length; i++) {
                        const cb = combos[i];
                        const rect = cb.getBoundingClientRect();
                        const style = window.getComputedStyle(cb);
                        if (rect.width === 0 || rect.height === 0) continue;
                        if (style.display === 'none' || style.visibility === 'hidden') continue;

                        const listboxId = cb.getAttribute('aria-controls');
                        if (!listboxId) continue;
                        const listbox = document.getElementById(listboxId);
                        if (!listbox) continue;

                        const options = listbox.querySelectorAll('[role="option"], [role="listitem"], li');
                        const optionTexts = Array.from(options).map(o => (o.textContent || '').trim().toLowerCase());
                        if (optionTexts.some(t => t.includes(targetLower) || targetLower.includes(t))) {
                            const labelledby = cb.getAttribute('aria-labelledby');
                            let actualLabel = '';
                            if (labelledby) {
                                const lblEl = document.getElementById(labelledby);
                                if (lblEl) actualLabel = (lblEl.innerText || '').trim();
                            }
                            return {found: true, idx: i, tier: 1, optionCount: options.length, actual_label: actualLabel};
                        }
                    }
                    return {found: false, tier: 1};
                }""",
                _vr_value
            )
                if isinstance(_tier1_result, dict) and _tier1_result.get("found"):
                    _vr_idx = _tier1_result["idx"]
                    _vr_actual_label = _tier1_result.get("actual_label", "")
                    _trail.append({
                        "strategy": "value-reverse-match", "tier": 1, "found": 1,
                        "idx": _vr_idx, "actual_label": _vr_actual_label,
                        "note": "aria-controls no-click"
                    })
                    return _root.locator("div[role='combobox']").nth(_vr_idx)
                else:
                    _trail.append({"strategy": "value-reverse-match", "tier": 1, "found": 0, "note": "aria-controls no match"})
            except Exception as _e:
                _trail.append({"strategy": "value-reverse-match", "tier": 1, "found": 0, "error": str(_e)[:80]})

            # ── Tier 2: 受控点击 + URL 快照守卫 ──
            # P1.5-Fix: 选项检查改用 JS evaluate，支持 Azure portal 的多种选项选择器
            #   （.azc-option / .ms-Dropdown-item / .ms-ContextualMenu-item 等），
            #   原先只用 get_by_role("option") 匹配不到 Azure 选项导致 Tier 2 静默失败。
            _initial_url = page.url
            for _vr_idx in _visible_combobox_indices:
                try:
                    _cb = _root.locator("div[role='combobox']").nth(_vr_idx)
                    await _cb.click(timeout=2000)
                    await _asyncio.sleep(0.5)

                    # 守卫：URL 变化说明这不是普通下拉框（触发了导航），立即停止
                    if page.url != _initial_url:
                        _trail.append({
                            "strategy": "value-reverse-match", "tier": 2,
                            "idx": _vr_idx, "error": "navigation triggered, abort"
                        })
                        # 尝试返回原页面
                        try:
                            await page.go_back(timeout={FAST_TIMEOUT})
                        except Exception:
                            pass
                        break

                    # 等待选项容器出现（参考 _intune_select_option 的容器选择器）
                    _opt_container_sel = (
                        "div[role='dialog']:visible, .azc-popup:visible, .fxc-dropdown-dialog:visible, "
                        ".ms-ContextualMenu-Callout:visible, .ms-Dropdown-items:visible, "
                        "div[role='listbox']:visible, .azc-list:visible, .fxs-list:visible"
                    )
                    try:
                        await _root.wait_for_selector(_opt_container_sel, state="visible", timeout={LOAD_TIMEOUT})
                    except Exception:
                        pass
                    await _asyncio.sleep(0.3)

                    # P1.5-Fix: 用 JS 检查选项是否包含目标 value（支持多种选择器）
                    _tier2_match = await _root.evaluate(
                        """(target) => {
                            const targetLower = target.trim().toLowerCase();
                            const knownDialogs = document.querySelectorAll("div[role='dialog'], .azc-popup, .fxc-dropdown-dialog, .ms-ContextualMenu-Callout, div[role='listbox'], .azc-list, .fxs-list, .fxs-dialog, .fxs-popup, .azc-dialog");
                            let dialog = null;
                            for (const d of knownDialogs) {
                                if (d.offsetParent !== null) { dialog = d; break; }
                            }
                            let items = [];
                            if (dialog) {
                                items = Array.from(dialog.querySelectorAll('.azc-option, .fxc-option, [role="option"], .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li, div[class*="option"]'));
                            } else {
                                const allCandidates = document.querySelectorAll('[role="option"], .azc-option, .fxc-option, .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li[class*="option"], div[class*="option"]');
                                items = Array.from(allCandidates).filter(el => el.offsetParent !== null);
                            }
                            const matched = items.filter(el => {
                                const t = (el.innerText || el.textContent || '').trim().toLowerCase();
                                return t === targetLower || t.includes(targetLower) || targetLower.includes(t);
                            });
                            return {
                                found: matched.length > 0,
                                optionCount: items.length,
                                matchedCount: matched.length,
                                sampleTexts: items.slice(0, 5).map(el => (el.innerText || '').trim().substring(0, 40))
                            };
                        }""",
                        _vr_value
                    )

                    if isinstance(_tier2_match, dict) and _tier2_match.get("found"):
                        # 记录 actual_label 供 P3 自动学习
                        _vr_actual_label = ""
                        try:
                            _labelledby = await _cb.get_attribute("aria-labelledby")
                            if _labelledby:
                                _lbl_el = _root.locator(f"#{_labelledby}").first
                                _vr_actual_label = await _lbl_el.text_content(timeout=500) or ""
                        except Exception:
                            pass
                        _trail.append({
                            "strategy": "value-reverse-match", "tier": 2, "found": 1,
                            "idx": _vr_idx, "actual_label": _vr_actual_label,
                            "option_count": _tier2_match.get("optionCount", 0),
                            "note": "controlled-click"
                        })
                        return _cb  # 不关闭，select_option 会处理
                    else:
                        # 选项不匹配，记录调试信息（P1.5-Fix：原先静默跳过，现在记录）
                        _trail.append({
                            "strategy": "value-reverse-match", "tier": 2, "found": 0,
                            "idx": _vr_idx,
                            "option_count": _tier2_match.get("optionCount", 0) if isinstance(_tier2_match, dict) else 0,
                            "sample": _tier2_match.get("sampleTexts", []) if isinstance(_tier2_match, dict) else [],
                            "note": "options not match"
                        })

                    # 不是这个 combobox，按 Escape 恢复状态
                    # P-Modal: 用 _safe_escape_for_dropdown 避免误关 ms-Dialog
                    try:
                        await _safe_escape_for_dropdown(allow_blank_fallback=False)
                        await _asyncio.sleep(0.3)
                    except Exception:
                        pass
                except Exception as _e:
                    _trail.append({
                        "strategy": "value-reverse-match", "tier": 2,
                        "idx": _vr_idx, "error": str(_e)[:80]
                    })
                    try:
                        await _safe_escape_for_dropdown(allow_blank_fallback=False)
                        await _asyncio.sleep(0.2)
                    except Exception:
                        pass

            # ── Tier 2.5: Cascade Probe（级联探针）──
            # P1.5-Cascade: 处理级联下拉框场景。
            # 场景：label（如"Templates"）是某 combobox（如"Profile type"）的选项值，
            #       选中后页面刷新才出现 value（如"Email"）对应的 combobox。
            # 策略：遍历 combobox → 展开检查选项是否含 label → 选中 → 等刷新 → 找 value
            if not _vr_cascade_attempted:
                _vr_cascade_attempted = True
                _initial_url_cascade = page.url
                for _vr_idx in _visible_combobox_indices:
                    try:
                        _cb = _root.locator("div[role='combobox']").nth(_vr_idx)
                        await _cb.click(timeout=2000)
                        await _asyncio.sleep(0.5)

                        # URL 守卫
                        if page.url != _initial_url_cascade:
                            _trail.append({
                                "strategy": "cascade-probe", "tier": 2.5,
                                "idx": _vr_idx, "error": "navigation triggered, abort"
                            })
                            try:
                                await page.go_back(timeout={FAST_TIMEOUT})
                            except Exception:
                                pass
                            break

                        # 等待选项容器
                        _opt_container_sel = (
                            "div[role='dialog']:visible, .azc-popup:visible, .fxc-dropdown-dialog:visible, "
                            ".ms-ContextualMenu-Callout:visible, .ms-Dropdown-items:visible, "
                            "div[role='listbox']:visible, .azc-list:visible, .fxs-list:visible"
                        )
                        try:
                            await _root.wait_for_selector(_opt_container_sel, state="visible", timeout={LOAD_TIMEOUT})
                        except Exception:
                            pass
                        await _asyncio.sleep(0.3)

                        # 检查选项中是否包含 label（级联触发条件）
                        _cascade_check = await _root.evaluate(
                            """(target) => {
                                const targetLower = target.trim().toLowerCase();
                                const knownDialogs = document.querySelectorAll("div[role='dialog'], .azc-popup, .fxc-dropdown-dialog, .ms-ContextualMenu-Callout, div[role='listbox'], .azc-list, .fxs-list, .fxs-dialog, .fxs-popup, .azc-dialog");
                                let dialog = null;
                                for (const d of knownDialogs) {
                                    if (d.offsetParent !== null) { dialog = d; break; }
                                }
                                let items = [];
                                if (dialog) {
                                    items = Array.from(dialog.querySelectorAll('.azc-option, .fxc-option, [role="option"], .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li, div[class*="option"]'));
                                } else {
                                    const allCandidates = document.querySelectorAll('[role="option"], .azc-option, .fxc-option, .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li[class*="option"], div[class*="option"]');
                                    items = Array.from(allCandidates).filter(el => el.offsetParent !== null);
                                }
                                const matched = items.filter(el => {
                                    const t = (el.innerText || el.textContent || '').trim().toLowerCase();
                                    return t === targetLower || t.includes(targetLower) || targetLower.includes(t);
                                });
                                return {
                                    found: matched.length > 0,
                                    matchedEl: matched.length > 0 ? matched[0] : null,
                                    optionCount: items.length,
                                    sampleTexts: items.slice(0, 5).map(el => (el.innerText || '').trim().substring(0, 40))
                                };
                            }""",
                            _vr_label
                        )

                        if isinstance(_cascade_check, dict) and _cascade_check.get("found"):
                            # 找到 label 是某 combobox 的选项！记录 actual_label
                            _vr_actual_label = ""
                            try:
                                _labelledby = await _cb.get_attribute("aria-labelledby")
                                if _labelledby:
                                    _lbl_el = _root.locator(f"#{_labelledby}").first
                                    _vr_actual_label = await _lbl_el.text_content(timeout=500) or ""
                            except Exception:
                                pass

                            _trail.append({
                                "strategy": "cascade-probe", "tier": 2.5, "found": 1,
                                "idx": _vr_idx, "actual_label": _vr_actual_label,
                                "label_matched": _vr_label,
                                "note": "cascade trigger found, selecting option"
                            })

                            # 选中该选项（触发级联刷新）
                            try:
                                _matched_el_handle = await _root.evaluate_handle(
                                    """(target) => {
                                        const targetLower = target.trim().toLowerCase();
                                        const knownDialogs = document.querySelectorAll("div[role='dialog'], .azc-popup, .fxc-dropdown-dialog, .ms-ContextualMenu-Callout, div[role='listbox'], .azc-list, .fxs-list, .fxs-dialog, .fxs-popup, .azc-dialog");
                                        let dialog = null;
                                        for (const d of knownDialogs) {
                                            if (d.offsetParent !== null) { dialog = d; break; }
                                        }
                                        let items = [];
                                        if (dialog) {
                                            items = Array.from(dialog.querySelectorAll('.azc-option, .fxc-option, [role="option"], .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li, div[class*="option"]'));
                                        } else {
                                            items = Array.from(document.querySelectorAll('[role="option"], .azc-option, .fxc-option, .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li[class*="option"], div[class*="option"]')).filter(el => el.offsetParent !== null);
                                        }
                                        return items.find(el => {
                                            const t = (el.innerText || el.textContent || '').trim().toLowerCase();
                                            return t === targetLower || t.includes(targetLower) || targetLower.includes(t);
                                        }) || null;
                                    }""",
                                    _vr_label
                                )
                                if _matched_el_handle:
                                    await _matched_el_handle.as_element().click(timeout={FAST_TIMEOUT})
                                    # 等待级联刷新（新 combobox 出现或 DOM 变化）
                                    await _asyncio.sleep(1.5)
                                    try:
                                        await _root.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                                    except Exception:
                                        pass
                                    await _asyncio.sleep(0.5)
                            except Exception as _sel_e:
                                _trail.append({
                                    "strategy": "cascade-probe", "tier": 2.5,
                                    "error": f"select option failed: {str(_sel_e)[:60]}"
                                })
                                continue

                            # 级联刷新后，在新出现的 combobox 中找 value
                            try:
                                _new_comboboxes = _root.locator("div[role='combobox']:visible")
                                _new_count = await _new_comboboxes.count()
                                # 排除之前已知的 combobox（通过记录数量判断新出现的）
                                for _new_idx in range(_new_count):
                                    try:
                                        _new_cb = _new_comboboxes.nth(_new_idx)
                                        await _new_cb.click(timeout=2000)
                                        await _asyncio.sleep(0.5)

                                        # 等待选项容器
                                        try:
                                            await _root.wait_for_selector(_opt_container_sel, state="visible", timeout={LOAD_TIMEOUT})
                                        except Exception:
                                            pass
                                        await _asyncio.sleep(0.3)

                                        # 检查新 combobox 的选项是否包含 value
                                        _cascade_value_check = await _root.evaluate(
                                            """(target) => {
                                                const targetLower = target.trim().toLowerCase();
                                                const knownDialogs = document.querySelectorAll("div[role='dialog'], .azc-popup, .fxc-dropdown-dialog, .ms-ContextualMenu-Callout, div[role='listbox'], .azc-list, .fxs-list, .fxs-dialog, .fxs-popup, .azc-dialog");
                                                let dialog = null;
                                                for (const d of knownDialogs) {
                                                    if (d.offsetParent !== null) { dialog = d; break; }
                                                }
                                                let items = [];
                                                if (dialog) {
                                                    items = Array.from(dialog.querySelectorAll('.azc-option, .fxc-option, [role="option"], .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li, div[class*="option"]'));
                                                } else {
                                                    items = Array.from(document.querySelectorAll('[role="option"], .azc-option, .fxc-option, .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li[class*="option"], div[class*="option"]')).filter(el => el.offsetParent !== null);
                                                }
                                                const matched = items.filter(el => {
                                                    const t = (el.innerText || el.textContent || '').trim().toLowerCase();
                                                    return t === targetLower || t.includes(targetLower) || targetLower.includes(t);
                                                });
                                                return {
                                                    found: matched.length > 0,
                                                    optionCount: items.length,
                                                    sampleTexts: items.slice(0, 5).map(el => (el.innerText || '').trim().substring(0, 40))
                                                };
                                            }""",
                                            _vr_value
                                        )

                                        if isinstance(_cascade_value_check, dict) and _cascade_value_check.get("found"):
                                            # 级联成功！找到 value 对应的 combobox
                                            _trail.append({
                                                "strategy": "cascade-probe", "tier": 2.5, "found": 1,
                                                "cascade_success": True,
                                                "new_idx": _new_idx, "value_matched": _vr_value,
                                                "actual_label": _vr_actual_label,
                                                "note": "cascade value found after selecting label"
                                            })
                                            return _new_cb  # 不关闭，select_option 会处理
                                        else:
                                            # 这个新 combobox 不含 value，Escape 继续
                                            # P-Modal: 用 _safe_escape_for_dropdown 避免误关 ms-Dialog
                                            try:
                                                await _safe_escape_for_dropdown(allow_blank_fallback=False)
                                                await _asyncio.sleep(0.3)
                                            except Exception:
                                                pass
                                    except Exception as _new_e:
                                        _trail.append({
                                            "strategy": "cascade-probe", "tier": 2.5,
                                            "new_idx": _new_idx, "error": str(_new_e)[:60]
                                        })
                                        try:
                                            await _safe_escape_for_dropdown(allow_blank_fallback=False)
                                            await _asyncio.sleep(0.2)
                                        except Exception:
                                            pass

                                # 级联后没找到 value
                                _trail.append({
                                    "strategy": "cascade-probe", "tier": 2.5,
                                    "found": 0, "note": "cascade triggered but value not found after refresh"
                                })
                            except Exception as _cascade_e:
                                _trail.append({
                                    "strategy": "cascade-probe", "tier": 2.5,
                                    "error": f"post-cascade search failed: {str(_cascade_e)[:60]}"
                                })
                        else:
                            # label 不是这个 combobox 的选项，Escape 继续
                            # P-Modal: 用 _safe_escape_for_dropdown 避免误关 ms-Dialog
                            try:
                                await _safe_escape_for_dropdown(allow_blank_fallback=False)
                                await _asyncio.sleep(0.3)
                            except Exception:
                                pass
                    except Exception as _e:
                        _trail.append({
                            "strategy": "cascade-probe", "tier": 2.5,
                            "idx": _vr_idx, "error": str(_e)[:80]
                        })
                        try:
                            await _safe_escape_for_dropdown(allow_blank_fallback=False)
                            await _asyncio.sleep(0.2)
                        except Exception:
                            pass

            # ── Tier 3: 优雅放弃 ──
            _trail.append({"strategy": "value-reverse-match", "tier": 3, "found": 0, "note": "all tiers exhausted"})

    return None


async def _intune_select_option(dropdown_btn, option_text, root=page):
    _dd_text_before = ""
    try:
        _dd_text_before = await dropdown_btn.text_content(timeout=500) or ""
    except Exception:
        pass

    try:
        await dropdown_btn.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass
    try:
        await dropdown_btn.click(timeout={FAST_TIMEOUT})
    except Exception:
        try:
            await dropdown_btn.click(force=True, timeout={FAST_TIMEOUT})
        except Exception as _e:
            return False, f"Failed to open dropdown: {_e}"

    _expanded = False
    for _ in range(10):
        try:
            _exp = await dropdown_btn.get_attribute("aria-expanded")
            if _exp and _exp.lower() == "true":
                _expanded = True
                break
        except Exception:
            pass
        await _asyncio.sleep(0.3)

    # 等待选项列表容器出现（多种 selector 覆盖 Azure/Fluent UI）
    _opt_container_sel = (
        "div[role='dialog']:visible, .azc-popup:visible, .fxc-dropdown-dialog:visible, "
        ".ms-ContextualMenu-Callout:visible, .ms-Dropdown-items:visible, "
        "div[role='listbox']:visible, .azc-list:visible, .fxs-list:visible"
    )
    try:
        await root.wait_for_selector(_opt_container_sel, state="visible", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    await _asyncio.sleep(0.5)

    # P2-VerifySelect: 选中后验证 combobox 文本是否包含目标值
    async def _verify_and_return(_strategy):
        await _asyncio.sleep(0.5)
        _dd_text_after = ""
        try:
            _dd_text_after = await dropdown_btn.text_content(timeout=500) or ""
        except Exception:
            pass
        if option_text.lower() in _dd_text_after.lower():
            return True, _strategy
        else:
            return False, f"False-pass: combobox shows '{_dd_text_after}' (expected '{option_text}')"

    # P2-JSMatch: 用 JS 精确匹配选项，避免 has-text 匹配到父容器
    # 精确匹配优先 → 大小写不敏感精确匹配 → 包含匹配（仅当选项文本较短时）
    try:
        _azc_opt_info = await root.evaluate(
            """(target) => {
                // P2-FixContainer: 先找已知容器，找不到则在全 page 搜索可见选项元素
                const knownDialogs = document.querySelectorAll("div[role='dialog'], .azc-popup, .fxc-dropdown-dialog, .ms-ContextualMenu-Callout, div[role='listbox'], .azc-list, .fxs-list, .fxs-dialog, .fxs-popup, .azc-dialog");
                let dialog = null;
                for (const d of knownDialogs) {
                    if (d.offsetParent !== null) { dialog = d; break; }
                }
                // 如果找不到已知容器，搜索全 page 可见的选项元素
                let items = [];
                if (dialog) {
                    items = Array.from(dialog.querySelectorAll('.azc-option, .fxc-option, [role="option"], .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li, div[class*="option"]'));
                } else {
                    // 全 page 搜索可见的选项元素
                    const allCandidates = document.querySelectorAll('[role="option"], .azc-option, .fxc-option, .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li[class*="option"], div[class*="option"]');
                    items = Array.from(allCandidates).filter(el => el.offsetParent !== null);
                }
                const targetTrim = target.trim();
                const targetLower = targetTrim.toLowerCase();
                let allText = [];
                for (let i = 0; i < items.length; i++) {
                    const item = items[i];
                    if (item.classList.contains('is-disabled')) continue;
                    const t = (item.innerText || '').trim();
                    allText.push(t);
                    // 精确匹配
                    if (t === targetTrim) {
                        item.setAttribute('data-copilot-target', 'true');
                        return {idx: i, allText: allText, container: dialog ? dialog.className : 'page-wide'};
                    }
                }
                // 大小写不敏感精确匹配
                for (let i = 0; i < items.length; i++) {
                    const item = items[i];
                    if (item.classList.contains('is-disabled')) continue;
                    const t = (item.innerText || '').trim();
                    if (t.toLowerCase() === targetLower) {
                        item.setAttribute('data-copilot-target', 'true');
                        return {idx: i, allText: allText, container: dialog ? dialog.className : 'page-wide'};
                    }
                }
                // 包含匹配（仅当选项文本较短，避免匹配父容器）
                for (let i = 0; i < items.length; i++) {
                    const item = items[i];
                    if (item.classList.contains('is-disabled')) continue;
                    const t = (item.innerText || '').trim();
                    const tLower = t.toLowerCase();
                    if (tLower.includes(targetLower) && t.length < targetTrim.length + 20) {
                        item.setAttribute('data-copilot-target', 'true');
                        return {idx: i, allText: allText, container: dialog ? dialog.className : 'page-wide'};
                    }
                }
                return {idx: -1, allText: allText, container: dialog ? dialog.className : 'page-wide-none'};
            }""",
            option_text
        )
        if isinstance(_azc_opt_info, dict) and _azc_opt_info.get("idx", -1) >= 0:
            _opt = root.locator("[data-copilot-target='true']").first
            if await _opt.is_visible(timeout=1500):
                await _opt.click(timeout={FAST_TIMEOUT})
                await root.evaluate("document.querySelectorAll('[data-copilot-target]').forEach(e => e.removeAttribute('data-copilot-target'))")
                return await _verify_and_return("azc-js-exact-match")
    except Exception:
        pass

    # Fallback: Playwright locator 匹配（带选中后验证）
    _fallback_selectors = [
        (f".azc-option:has-text('{option_text}')", "azc-option"),
        (f".fxc-option:has-text('{option_text}')", "fxc-option"),
        (f"[role='option']:has-text('{option_text}')", "role-option"),
        (f".ms-ContextualMenu-item[aria-label='{option_text}']", "L0-aria-label"),
        (f".ms-ContextualMenu-link:has-text('{option_text}')", "L1-exact-text"),
        (f".ms-ContextualMenu-item:has-text('{option_text}')", "L1b-contains-text"),
    ]
    for _sel, _strategy in _fallback_selectors:
        try:
            _opt = root.locator(f"{_sel}:visible").first
            if await _opt.is_visible(timeout=1000):
                await _opt.click(timeout={FAST_TIMEOUT})
                return await _verify_and_return(_strategy)
        except Exception:
            continue

    # 最终 fallback: 收集 DOM 选项信息用于错误诊断
    try:
        _dom_info = await root.evaluate(
            """() => {
                const allCandidates = document.querySelectorAll('[role="option"], .azc-option, .fxc-option, .ms-ContextualMenu-item, .ms-ContextualMenu-link, .ms-Dropdown-item, li[class*="option"], div[class*="option"]');
                let visibleItems = [];
                for (const el of allCandidates) {
                    if (el.offsetParent !== null) {
                        visibleItems.push({
                            cls: el.className.substring(0, 60),
                            text: (el.innerText || '').trim().substring(0, 80),
                            aria_label: el.getAttribute('aria-label'),
                            parentCls: el.parentElement ? el.parentElement.className.substring(0, 60) : ''
                        });
                    }
                }
                return JSON.stringify({visibleCount: visibleItems.length, items: visibleItems.slice(0, 10)});
            }"""
        )
        _err_msg = f"Option '{option_text}' not found. expanded={_expanded}. DOM: {_dom_info}"
    except Exception as _de:
        _err_msg = f"Option '{option_text}' not found (expanded={_expanded}, DOM audit failed: {_de})"

    try:
        await _safe_escape_for_dropdown()
    except Exception:
        pass
    return False, _err_msg


async def _intune_locate_toggle(form_type, form, label):
    _root = form if form_type != "page" else page

    if label:
        try:
            _toggles = await _root.locator(".ms-Toggle").all()
            for _tg in _toggles:
                try:
                    _tg_label = _tg.locator("label, .ms-Toggle-label, span.ms-Label")
                    _tg_text = await _tg_label.first.inner_text(timeout=500)
                    if label.lower() in _tg_text.lower():
                        _switch = _tg.locator("button[role='switch'], button.ms-Toggle").first
                        if await _switch.is_visible(timeout=1000):
                            return _switch
                except Exception:
                    continue
        except Exception:
            pass

    if label:
        try:
            _toggle = _root.locator(f".ms-Toggle[aria-label*='{label}'] button[role='switch']").first
            if await _toggle.is_visible(timeout=1500):
                return _toggle
        except Exception:
            pass

    return None


async def _intune_locate_radio(form_type, form, label):
    _root = form if form_type != "page" else page

    if label:
        try:
            _card = _root.locator(f"div[role='button'], div[role='option'], div[role='radio']").filter(has_text=label).first
            if await _card.is_visible(timeout=1500):
                return _card
        except Exception:
            pass

    if label:
        try:
            _fui_card = _root.locator(f"button.fui-Button[aria-label*='{label}'], div.fui-Card[aria-label*='{label}']").first
            if await _fui_card.is_visible(timeout=1500):
                return _fui_card
        except Exception:
            pass

    if label:
        try:
            _profile_card = _root.locator(f"div.ms-DocumentCard, div.ms-Card, div[class*='profileType'], div[class*='card']").filter(has_text=label).first
            if await _profile_card.is_visible(timeout=1500):
                return _profile_card
        except Exception:
            pass

    if label:
        try:
            _radio = _root.locator(f".ms-ChoiceGroup input[type='radio'][aria-label*='{label}']").first
            if await _radio.is_visible(timeout=1500):
                return _radio
        except Exception:
            pass

    if label:
        try:
            _radios = await _root.locator(".ms-ChoiceGroup .ms-ChoiceField").all()
            for _r in _radios:
                try:
                    _r_text = await _r.inner_text(timeout=500)
                    if label.lower() in _r_text.lower():
                        _input = _r.locator("input[type='radio']").first
                        if await _input.is_visible(timeout=1000):
                            return _input
                except Exception:
                    continue
        except Exception:
            pass

    return None


async def _intune_locate_template_item(form_type, form, template_name):
    _root = form if form_type != "page" else page

    if template_name:
        try:
            _template = _root.locator(f"div[class*='template'], div[class*='Template'], div.ms-DocumentCard, div.ms-Card").filter(has_text=template_name).first
            if await _template.is_visible(timeout=3000):
                return _template
        except Exception:
            pass

    if template_name:
        try:
            _template = _root.get_by_text(template_name, exact=True).first
            if await _template.is_visible(timeout=2000):
                return _template
        except Exception:
            pass

    return None


# ============================================================
# Modal 防误关 helpers — Fluent UI (ms-Dialog / ms-Modal) 保护
# 避免关闭 select dropdown 时按 Escape 误关业务 dialog/modal
# ============================================================

# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._modal_is_open targets Ant Design + Element UI
# selectors; intune/Azure Portal uses Fluent UI (.ms-Dialog / .ms-Modal / .fxs-popup) which
# requires completely different selectors. Keep this project-specific version.
async def _modal_is_open():
    """检测当前是否有 Fluent UI dialog/modal 打开。

    Intune/Azure Portal 使用 .ms-Dialog、.ms-Modal、.fxs-popup、div[role='dialog']。
    Fluent UI Dialog 默认 isBlocking=true，按 Escape 会关闭整个 Dialog。
    """
    try:
        for _sel in (
            ".ms-Dialog:visible",
            ".ms-Modal:visible",
            ".ms-Dialog-main:visible",
            ".ms-Modal-main:visible",
            ".fxs-popup:visible",
            "div[role='dialog']:visible",
            "div[role='alertdialog']:visible",
        ):
            if await page.locator(_sel).first.is_visible(timeout=200):
                return True
    except Exception:
        pass
    return False


# OVERRIDDEN (P3-Cluster2 v8): intune has project-specific dropdown escape regex; differs from other projects in special characters handled (Ant Design option text vs Flow option text). Behavioral difference: framework-specific escape pattern.
async def _safe_escape_for_dropdown(allow_blank_fallback=True):
    """安全关闭 dropdown：modal 开着时只等待 dropdown 自然关闭（不按 Escape、不 click_blank）。

    Fluent UI Dialog / ms-Modal 默认响应 Escape（isBlocking=true 时关闭 Dialog），
    因此关闭 dropdown 的 Escape 会误关整个 Dialog。本 helper 检测 modal 是否打开，
    若打开则只等待 dropdown 自然关闭，不主动 Escape。

    Args:
        allow_blank_fallback: 是否允许在无 modal 时用 click_blank 兜底（默认 True）。
                              select 失败路径禁用，避免取消未完成的选中。
    """
    try:
        # Fluent UI 下拉面板选择器
        _dd = page.locator(
            ".ms-ContextualMenu-Callout:visible, "
            ".ms-Dropdown-callout:visible, "
            ".ms-Dropdown-items:visible, "
            "div[role='listbox']:visible, "
            ".fxs-dropdown-options:visible"
        ).first
        if not await _dd.is_visible(timeout=300):
            return
        if await _modal_is_open():
            # Modal open: 等待 dropdown 自然关闭（最多 1.5s），不主动 Escape / click_blank
            for _ in range(15):
                if not await _dd.is_visible(timeout=150):
                    return
                await _asyncio.sleep(0.1)
            return
        # 无 modal：按 Escape 关闭 dropdown
        await page.keyboard.press("Escape")
        try:
            await _dd.wait_for(state="detached", timeout=1000)
            return
        except Exception:
            pass
        if allow_blank_fallback:
            # click_blank 兜底（仅当 modal 没开）
            try:
                await page.locator("body").click(position={"x": 0, "y": 0}, timeout=500)
            except Exception:
                pass
    except Exception:
        pass


# === Main execution ===

_form_type, _form = await _intune_locate_form()
_root = _form if _form_type != "page" else page

# P2-FixBladeWait: 等待 Intune blade 加载完成后再定位表单。
# 根因：Step3 click "New Policy" 后，创建表单所在的 blade 是异步加载的，
#   Step4 立刻执行 select 时 blade 还没渲染 → dropdown 不存在 → 探路全失败。
# 修复：检测 blade loading 指示器，等待其消失后再定位表单。
# Intune blade loading 特征：
#   - .fxs-blade-loading (blade 加载中)
#   - .fxs-progress (进度条)
#   - .ms-Spinner (Fluent UI spinner)
#   - .fxs-blade .fxs-blade-content[aria-busy="true"]
try:
    # 等待最多 8 秒让 blade loading 消失
    _loading_sel = ".fxs-blade-loading:visible, .fxs-blade .fxs-progress:visible, .ms-Spinner:visible, .fxs-blade-content[aria-busy='true']:visible"
    try:
        await _root.wait_for_selector(_loading_sel, state="hidden", timeout=8000)
    except Exception:
        pass
    # 额外等待 blade content 可见（确保 DOM 已渲染）
    try:
        await _root.wait_for_selector(".fxs-blade-content:visible", timeout=5000)
    except Exception:
        pass
    # 短暂 sleep 让 React/Fluent UI 完成渲染
    await _asyncio.sleep(0.5)
except Exception:
    pass

if _action == "fill":
    _input_el = await _intune_locate_input(_form_type, _form, _label, _placeholder)
    if not _input_el:
        return _json.dumps({"status": "failed", "error": f"Input not found (label='{_label}', placeholder='{_placeholder}')"})

    try:
        await _input_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass

    try:
        await _input_el.click(timeout={FAST_TIMEOUT})
        await page.keyboard.press("Control+a")
        await page.keyboard.press("Delete")
    except Exception:
        pass

    try:
        await _input_el.fill(_value, timeout={FAST_TIMEOUT})
    except Exception:
        try:
            await _input_el.click(timeout={FAST_TIMEOUT})
            await page.keyboard.type(_value, delay=30)
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Fill failed: {_e}"})

    try:
        await _input_el.press("Tab")
    except Exception:
        pass

    # P3-FixSearchSuggestion: 搜索场景下尝试选择建议项
    # 场景：Click "No members selected", search content = "crr-user03"
    # 填值后检查是否有搜索建议弹出，如果有则选择匹配的建议
    try:
        _suggestion = page.locator('[role="listbox"], .ms-Callout, .fui-Listbox, [role="option"], .ms-Combobox-dropdown').first
        if await _suggestion.is_visible(timeout=3000):
            # 尝试精确匹配
            _option = _suggestion.locator(f"[title='{_value}'], [aria-label='{_value}'], [data-value='{_value}']").first
            if not await _option.is_visible(timeout=1000):
                # 尝试模糊匹配
                _option = _suggestion.locator(f"[title*='{_value}'], [aria-label*='{_value}']").first
            if await _option.is_visible(timeout=2000):
                await _option.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "filled": {"label": _label, "value": _value}, "suggestion_selected": True})
    except Exception:
        pass  # 无建议，正常返回

    return _json.dumps({"status": "passed", "filled": {"label": _label, "value": _value}})

elif _action == "clear":
    _input_el = await _intune_locate_input(_form_type, _form, _label, _placeholder)
    if not _input_el:
        return _json.dumps({"status": "failed", "error": f"Input not found (label='{_label}', placeholder='{_placeholder}')"})

    try:
        await _input_el.click(timeout={FAST_TIMEOUT})
        await page.keyboard.press("Control+a")
        await page.keyboard.press("Delete")
        await _input_el.press("Tab")
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Clear failed: {_e}"})

    return _json.dumps({"status": "passed", "cleared": {"label": _label}})

elif _action == "select":
    if _target_type in ("radio", "card"):
        _radio_el = await _intune_locate_radio(_form_type, _form, _value)
        if not _radio_el:
            return _json.dumps({"status": "failed", "error": f"Radio/Card '{_value}' not found"})
        try:
            await _radio_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            await _radio_el.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(1)
            return _json.dumps({"status": "passed", "selected": {"label": _value, "type": "radio_or_card"}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Radio/Card click failed: {_e}"})

    elif _target_type in ("template",):
        _template_el = await _intune_locate_template_item(_form_type, _form, _value)
        if not _template_el:
            return _json.dumps({"status": "failed", "error": f"Template '{_value}' not found"})
        try:
            await _template_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            await _template_el.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(1)
            return _json.dumps({"status": "passed", "selected": {"label": _value, "type": "template"}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Template click failed: {_e}"})

    elif _target_type in ("toggle", "switch"):
        _toggle_el = await _intune_locate_toggle(_form_type, _form, _label)
        if not _toggle_el:
            return _json.dumps({"status": "failed", "error": f"Toggle '{_label}' not found"})
        try:
            await _toggle_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed", "toggled": {"label": _label}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Toggle click failed: {_e}"})

    else:
        _dd_btn = await _intune_locate_dropdown(_form_type, _form, _label, value=_value)
        if not _dd_btn:
            return _json.dumps({"status": "failed", "error": f"Dropdown not found (label='{_label}')", "exploration_trail": _trail})

        if not _value or str(_value).strip() == "":
            return _json.dumps({"status": "passed", "cleared": {"label": _label, "note": "no_value_provided"}})

        # P2-CascadeSuccess: 检查 cascade-probe 是否已成功选中选项（避免重复选择导致失败）
        _cascade_already_selected = False
        try:
            for _trail_item in _trail:
                if isinstance(_trail_item, dict) and _trail_item.get("cascade_success"):
                    _cascade_already_selected = True
                    break
        except Exception:
            pass

        if _cascade_already_selected:
            # cascade-probe 已成功选中，直接返回 passed
            _cascade_result = {"status": "passed", "selected": {"label": _label, "value": _value, "layer": "cascade-probe"}}
            try:
                _cascade_result["current_url"] = page.url
            except Exception:
                pass
            return _json.dumps(_cascade_result)

        _ok, _layer = await _intune_select_option(_dd_btn, _value, root=_root)
        if _ok:
            # P3: 从 trail 中提取 value-reverse-match / cascade-probe 记录的 actual_label，供自动学习使用
            _actual_label_for_learn = ""
            try:
                for _trail_item in _trail:
                    if isinstance(_trail_item, dict) and _trail_item.get("found") == 1:
                        _strat = _trail_item.get("strategy", "")
                        if _strat in ("value-reverse-match", "cascade-probe"):
                            _actual_label_for_learn = _trail_item.get("actual_label", "")
                            if _actual_label_for_learn:
                                break
            except Exception:
                pass
            _result = {"status": "passed", "selected": {"label": _label, "value": _value, "layer": _layer}}
            if _actual_label_for_learn and _actual_label_for_learn != _label:
                _result["actual_label"] = _actual_label_for_learn
                _result["label_mismatch"] = True
            try:
                _result["current_url"] = page.url
            except Exception:
                pass
            return _json.dumps(_result)
        else:
            return _json.dumps({"status": "failed", "error": _layer})

elif _action == "toggle":
    _toggle_el = await _intune_locate_toggle(_form_type, _form, _label)
    if not _toggle_el:
        return _json.dumps({"status": "failed", "error": f"Toggle '{_label}' not found"})
    try:
        await _toggle_el.click(timeout={FAST_TIMEOUT})
        return _json.dumps({"status": "passed", "toggled": {"label": _label}})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Toggle click failed: {_e}"})

elif _action == "click":
    _click_text = _label or _value
    if not _click_text:
        return _json.dumps({"status": "failed", "error": "No label/value for click action"})

    _click_root = _form if _form_type != "page" else page
    _click_el = None

    try:
        _role_btn = _click_root.get_by_role("button", name=_click_text, exact=False).first
        if await _role_btn.is_visible(timeout=1500):
            _click_el = _role_btn
    except Exception:
        pass

    if not _click_el:
        try:
            _fui_btn = _click_root.locator(f"button.fui-Button[aria-label*='{_click_text}']").first
            if await _fui_btn.is_visible(timeout=1000):
                _click_el = _fui_btn
        except Exception:
            pass

    if not _click_el:
        try:
            _text_btn = _click_root.get_by_text(_click_text, exact=True).first
            if await _text_btn.is_visible(timeout=1000):
                _click_el = _text_btn
        except Exception:
            pass

    if not _click_el:
        try:
            _link = _click_root.get_by_role("link", name=_click_text, exact=False).first
            if await _link.is_visible(timeout=1000):
                _click_el = _link
        except Exception:
            pass

    if not _click_el:
        try:
            _tab = _click_root.locator(f"[role='tab']:has-text('{_click_text}')").first
            if await _tab.is_visible(timeout=1000):
                _click_el = _tab
        except Exception:
            pass

    if _click_el:
        try:
            await _click_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            # P2-FalsePass: 记录 click 前的页面状态，用于检测假通过
            _url_before = page.url
            _blade_before = ""
            try:
                _blade_before = await _root.locator(".fxs-blade").first.get_attribute("id", timeout=500) or ""
            except Exception:
                pass

            await _click_el.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(1)

            # P2-FalsePass: 检测假通过 — click 成功但页面状态未变化
            # 适用于导航类按钮（Next/Create/Submit 等），如果 URL 和 blade 都没变，可能是假通过
            _url_after = page.url
            _blade_after = ""
            try:
                _blade_after = await _root.locator(".fxs-blade").first.get_attribute("id", timeout=500) or ""
            except Exception:
                pass

            _is_nav_button = any(_kw in _click_text.lower() for _kw in
                ["next", "create", "submit", "save", "ok", "confirm", "review", "go", "continue",
                 # P-Fix-CJKKeywords: 中英文双语
                 "下一步", "创建", "提交", "保存", "确定", "确认", "审查", "前往", "继续"])
            _url_changed = _url_before != _url_after
            _blade_changed = _blade_before != _blade_after

            if _is_nav_button and not _url_changed and not _blade_changed:
                # 假通过：导航按钮点击成功但页面没变化
                return _json.dumps({
                    "status": "warning",
                    "error": f"False-pass detected: click '{_click_text}' succeeded but URL and blade unchanged (possible dialog dismissed, loading spinner, or wrong button)",
                    "clicked": {"label": _click_text, "url_before": _url_before, "url_after": _url_after},
                    "false_pass": True
                })

            return _json.dumps({"status": "passed", "clicked": {"label": _click_text, "url_changed": _url_changed}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Click failed: {_e}"})
    else:
        return _json.dumps({"status": "failed", "error": f"'{_click_text}' not found in form context"})

else:
    return _json.dumps({"status": "failed", "error": f"Unknown action '{_action}'"})
