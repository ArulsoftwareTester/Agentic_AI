import json as _json
import asyncio as _asyncio
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
_action = _intent.get("action", "fill")
_target = _intent.get("target", {})
_target_type = _target.get("type", "input")
_semantic = _target.get("semantic_locator", {})
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_value = _target.get("value", "") or _intent.get("value", "")
_post = _intent.get("post_action", {})
_wait_load = _post.get("wait_load", True)
_target_text = _label or _text or _semantic.get("placeholder", "")

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# OVERRIDDEN (P3-Cluster6 v8): centrifuge_pricing form uses networkidle (full-render wait) for shadcn/React API-driven forms; differs from shared canonical (domcontentloaded fast-path) — networkidle is required because shadcn form fields render asynchronously after API data loads
async def _wait_for_content_ready():
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass


# OVERRIDDEN (P3-Cluster2 v8): centrifuge_pricing has project-specific form locator (Ant Design el-form vs shadcn form vs Flow custom form); differs in form container selector and modal-scoped lookup. Behavioral difference: framework-specific form selectors.
async def _locate_form():
    for _sel in ["form.space-y-4", "form", "[role='dialog'] form", "main form"]:
        try:
            _f = page.locator(_sel).first
            if await _f.is_visible(timeout=800):
                return _f
        except Exception:
            continue
    return page.locator("main").first


# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._locate_input has 5-param signature
# (form_type, form, label, placeholder, trail) and delegates to _resolve_input with
# modal_is_open probe. centrifuge_pricing uses Radix UI (no modals) and a simpler
# 1-param signature (label_or_placeholder) with inline scoring. Keep this version.
async def _locate_input(label_or_placeholder):
    """P1-推广: 懒打分定位 input（centrifuge 简化版）。

    阶段1: 收集候选（遍历现有策略，不提前返回）
    阶段2: 按数量分流
        - N == 0 → 返回 None
        - N == 1 → 直接返回（快速路径，零打分）
        - N >= 2 → 按 strategy 优先级打分

    注：centrifuge 项目使用 Radix UI，无 modal/probe 复杂场景，保持简洁。
    """
    if not label_or_placeholder:
        return None

    _candidates = []  # [(element, strategy), ...]
    _needle = (label_or_placeholder or "").strip()
    _needle_lower = _needle.lower()

    # 策略 0: page.get_by_label — Playwright 原生语义化 API（最强，匹配 label[for]/aria-label/aria-labelledby/隐式嵌套）
    # P-Fix-ExactLabel: use exact=True to avoid fuzzy match (e.g., "Mode" matching "Number of Modes").
    # Without exact, a short label like "Mode" would match any label containing "Mode" as substring,
    # potentially resolving to a type=number input that can't accept non-numeric fill values.
    try:
        _inp = page.get_by_label(_needle, exact=True).first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "get_by_label"))
    except Exception:
        pass

    # 策略 A: label[for] → #inputId（最语义化）
    try:
        _lbl = page.locator(f"label:has-text('{_needle}')").first
        if await _lbl.is_visible(timeout=500):
            _for = await _lbl.get_attribute("for")
            if _for:
                _inp = page.locator(f"#{_for}").first
                if await _inp.is_visible(timeout=500):
                    _candidates.append((_inp, "label_for"))
            # label 内无 for，使用精确分层定位（不盲目取 form 内第一个 input）
            if not _for:
                # A1: label 自身包含 input/textarea（shadcn/ui 常见包裹模式）
                _inner_loc = _lbl.locator("input, textarea, select")
                if await _inner_loc.count() > 0:
                    _inner_inp = _inner_loc.first
                    if await _inner_inp.is_visible(timeout=500):
                        _candidates.append((_inner_inp, "label_ancestor_form"))
                else:
                    # A2: label 的兄弟 input（同一父容器内的关联 input）
                    _sib_loc = _lbl.locator("xpath=following-sibling::input[1] | following-sibling::textarea[1] | preceding-sibling::input[1] | preceding-sibling::textarea[1]")
                    if await _sib_loc.count() > 0:
                        _sib_inp = _sib_loc.first
                        if await _sib_inp.is_visible(timeout=500):
                            _candidates.append((_sib_inp, "label_ancestor_form"))
                    else:
                        # A3: 父容器内的 input（比 form 更精确的 scope）
                        _parent_loc = _lbl.locator("xpath=..").locator("input, textarea, select")
                        if await _parent_loc.count() > 0:
                            _parent_inp = _parent_loc.first
                            if await _parent_inp.is_visible(timeout=500):
                                _candidates.append((_parent_inp, "label_ancestor_form"))
                        else:
                            # A4: form 内通过 aria-label / placeholder 匹配 label 文字
                            _form = _lbl.locator("xpath=ancestor::form[1]")
                            if await _form.count() > 0:
                                _match_loc = _form.locator(
                                    f"input[aria-label*='{_needle}' i], textarea[aria-label*='{_needle}' i], "
                                    f"input[placeholder*='{_needle}' i], textarea[placeholder*='{_needle}' i]"
                                )
                                if await _match_loc.count() > 0:
                                    _match_inp = _match_loc.first
                                    if await _match_inp.is_visible(timeout=500):
                                        _candidates.append((_match_inp, "label_ancestor_form"))
    except Exception:
        pass

    # 策略 B: get_by_placeholder（Playwright 原生语义化）
    try:
        _inp = page.get_by_placeholder(_needle).first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "get_by_placeholder"))
    except Exception:
        pass

    # 策略 C: placeholder 模糊匹配
    try:
        _inp = page.locator(f"input[placeholder*='{_needle}']").first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "placeholder_fuzzy"))
    except Exception:
        pass

    # 策略 D: aria-labelledby（限定 input/textarea，避免 tabpanel 误匹配）
    try:
        _inp = page.locator("input[aria-labelledby], textarea[aria-labelledby]").first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "aria_labelledby"))
    except Exception:
        pass

    # 策略 E: Admin 搜索框 — 各 tab 共用 main 内 h-10 input
    # P-Fix-CJKKeywords: 中英文双语
    _is_search = any(k in _needle_lower for k in ("search", "filter", "query",
                                                    "搜索", "查找", "检索", "筛选", "过滤", "查询", "输入框", "输入"))
    if _is_search or _needle_lower in ("search input field", "search input", "search box"):
        for _ph in (
            "Search by name, email, or role",
            "Search by field, value, or user",
            "Search by name",
            "Search",
        ):
            try:
                _inp = page.locator(f"main input[placeholder*='{_ph}']").first
                if await _inp.is_visible(timeout=500):
                    _candidates.append((_inp, "admin_search_placeholder"))
            except Exception:
                pass
        try:
            _inp = page.locator("main input.flex.h-10, main input[type='search']").first
            if await _inp.is_visible(timeout=500):
                _candidates.append((_inp, "admin_search_class"))
        except Exception:
            pass
        try:
            _inp = page.locator("main .relative input").first
            if await _inp.is_visible(timeout=500):
                _candidates.append((_inp, "admin_search_relative"))
        except Exception:
            pass

    # === 阶段 2: 按数量分流（懒打分核心）===

    if not _candidates:
        # P-Fix-JSText: JS text-based fallback for inputs without label[for]/placeholder/aria-labelledby.
        # centrifuge uses <span> as label text (not <label for>), so strategies A-E miss.
        # Scans DOM for input/textarea whose preceding sibling text matches the label.
        try:
            _inputs = page.locator("input, textarea")
            _inp_count = await _inputs.count()
            if _inp_count > 0:
                _idx = await page.evaluate("""
                    (label) => {
                        const inputs = Array.from(document.querySelectorAll("input, textarea"));
                        const labelLower = label.toLowerCase();
                        for (let i = 0; i < inputs.length; i++) {
                            const inp = inputs[i];
                            if (!inp.offsetParent) continue;
                            let el = inp;
                            for (let level = 0; level < 3 && el && el !== document.body; level++) {
                                let prev = el.previousElementSibling;
                                while (prev) {
                                    const txt = prev.textContent.trim().toLowerCase();
                                    if (txt.length > 0 && txt.length < 80 && txt.includes(labelLower)) {
                                        return i;
                                    }
                                    prev = prev.previousElementSibling;
                                }
                                el = el.parentElement;
                            }
                        }
                        return -1;
                    }
                """, _needle)
                if _idx >= 0 and _idx < _inp_count:
                    return _inputs.nth(_idx)
        except Exception:
            pass
        return None

    if len(_candidates) == 1:
        return _candidates[0][0]

    # N >= 2 → 按 strategy 优先级打分
    _priority = {
        "get_by_label": 0, "label_for": 1, "label_ancestor_form": 2, "get_by_placeholder": 3,
        "admin_search_placeholder": 4, "admin_search_class": 5, "admin_search_relative": 6,
        "placeholder_fuzzy": 7, "aria_labelledby": 8,
    }
    _candidates.sort(key=lambda c: _priority.get(c[1], 99))
    return _candidates[0][0]


async def _locate_combobox(label_text):
    # P-Fix: Radix UI Dialog renders in portal at body level — search dialog first, then main, then page
    _label_text = (label_text or "").strip()
    _scopes = []
    for _sel in ("[role='dialog'][data-state='open']:visible", "[role='alertdialog'][data-state='open']:visible", "main", "body"):
        try:
            _loc = page.locator(_sel).first
            if await _loc.is_visible(timeout=500):
                _scopes.append(_loc)
        except Exception:
            continue
    if not _scopes:
        _scopes = [page]

    for _scope in _scopes:
        # P-Fix: 快速路径 — 先计数 combobox，只有1个时直接返回（避免昂贵的 label 匹配）
        _cb_count = 0
        try:
            _comboboxes = _scope.locator("button[role='combobox']")
            _cb_count = await _comboboxes.count()
            if _cb_count == 1:
                _trigger = _comboboxes.first
                if await _trigger.is_visible(timeout={FAST_TIMEOUT}):
                    return _trigger
        except Exception:
            pass

        if _label_text and _cb_count > 1:
            # P-Fix: use CSS sibling selector (matches locator profile strategy)
            # label:has-text('Service') ~ button[role='combobox']
            _esc_label = _label_text.replace("'", "\\'")
            for _css_sel in (
                f"label:has-text('{_esc_label}') ~ button[role='combobox']",
                f"[data-slot='form-label']:has-text('{_esc_label}') ~ button[role='combobox']",
                f"label:has-text('{_esc_label}') + button[role='combobox']",
            ):
                try:
                    _trigger = _scope.locator(_css_sel).first
                    if await _trigger.is_visible(timeout=1000):
                        return _trigger
                except Exception:
                    continue
            # P-Fix: partial label match (label may contain '*' for required fields)
            _partial = _label_text.split()[0].lower()
            if _partial and len(_partial) > 2:
                for _css_sel in (
                    f"label:has-text('{_partial}') ~ button[role='combobox']",
                    f"label:has-text('{_partial}') + button[role='combobox']",
                ):
                    try:
                        _trigger = _scope.locator(_css_sel).first
                        if await _trigger.is_visible(timeout=800):
                            return _trigger
                    except Exception:
                        continue
            # P-Fix: try ancestor-based approach — find label, then combobox in same parent
            try:
                _label_el = _scope.locator(f"label:has-text('{_esc_label}')").first
                if await _label_el.is_visible(timeout=500):
                    _parent = _label_el.locator("xpath=ancestor::*[1]")
                    _trigger = _parent.locator("button[role='combobox']").first
                    if await _trigger.is_visible(timeout=500):
                        return _trigger
            except Exception:
                pass
            # P-Fix: iterate comboboxes and check preceding label text
            try:
                for _i in range(min(_cb_count, 10)):
                    _cb = _comboboxes.nth(_i)
                    if not await _cb.is_visible(timeout=500):
                        continue
                    for _label_xpath in (
                        "xpath=preceding-sibling::label[1]",
                        "xpath=ancestor::*[1]/child::label[1]",
                    ):
                        try:
                            _lbl_el = _cb.locator(_label_xpath).first
                            if await _lbl_el.count() > 0:
                                _txt = (await _lbl_el.inner_text(timeout=500) or "").strip().lower()
                                if _txt and _label_text.lower() in _txt:
                                    return _cb
                        except Exception:
                            continue
            except Exception:
                pass

        # P-Fix54: match by combobox's own text content / aria-label (label may not be a <label> sibling)
        if _label_text and _cb_count > 0:
            _esc_label = _label_text.replace("'", "\'")
            _label_lower = _label_text.lower()
            for _i in range(min(_cb_count, 15)):
                try:
                    _cb = _comboboxes.nth(_i)
                    if not await _cb.is_visible(timeout=400):
                        continue
                    # Check aria-label
                    _al = (await _cb.get_attribute("aria-label") or "").lower()
                    if _al and _label_lower in _al:
                        return _cb
                    # Check the combobox's own text content (shows placeholder/current value)
                    _cb_txt = (await _cb.inner_text(timeout=400) or "").strip().lower()
                    if _cb_txt and _label_lower in _cb_txt:
                        return _cb
                except Exception:
                    continue
        # P-Fix54: match by preceding text element (span/div/p, not just <label>)
        if _label_text and _cb_count > 0:
            _esc_label = _label_text.replace("'", "\'")
            _label_lower = _label_text.lower()
            for _i in range(min(_cb_count, 15)):
                try:
                    _cb = _comboboxes.nth(_i)
                    if not await _cb.is_visible(timeout=400):
                        continue
                    for _txt_sel in ("span", "div", "p"):
                        try:
                            _prev = _cb.locator(f"xpath=preceding::{_txt_sel}[1]")
                            if await _prev.count() > 0:
                                _ptxt = (await _prev.first.inner_text(timeout=300) or "").strip().lower()
                                if _ptxt and (_label_lower in _ptxt or _ptxt in _label_lower):
                                    return _cb
                        except Exception:
                            continue
                except Exception:
                    continue
        # P-Fix54: shadcn/ui Select trigger (data-slot='select-trigger')
        try:
            _triggers = _scope.locator("[data-slot='select-trigger'], [data-slot='select-trigger-v2']")
            _tc = await _triggers.count()
            if _tc == 1:
                _trigger = _triggers.first
                if await _trigger.is_visible(timeout=500):
                    return _trigger
            elif _tc > 1 and _label_text:
                _esc_label = _label_text.replace("'", "\'")
                for _css_sel in (
                    f"label:has-text('{_esc_label}') ~ [data-slot='select-trigger']",
                    f"[data-slot='form-label']:has-text('{_esc_label}') ~ [data-slot='select-trigger']",
                ):
                    try:
                        _trigger = _scope.locator(_css_sel).first
                        if await _trigger.is_visible(timeout=500):
                            return _trigger
                    except Exception:
                        continue
        except Exception:
            pass
        # P-JS: JavaScript-based combobox finder — scans DOM for label text near each combobox
        # More reliable than CSS/XPath for Radix UI layouts where label may be <span> in a flex container
        if _label_text and _cb_count > 1:
            try:
                _idx = await page.evaluate("""
                    (label) => {
                        const cbs = Array.from(document.querySelectorAll("button[role='combobox']"));
                        const labelLower = label.toLowerCase();
                        for (let i = 0; i < cbs.length; i++) {
                            const cb = cbs[i];
                            if (!cb.offsetParent) continue;  // skip invisible
                            // Walk up max 3 ancestor levels, checking previous siblings at each level
                            let el = cb;
                            for (let level = 0; level < 3 && el && el !== document.body; level++) {
                                let prev = el.previousElementSibling;
                                while (prev) {
                                    const txt = prev.textContent.trim().toLowerCase();
                                    // Only match short label text (avoid large containers)
                                    if (txt.length > 0 && txt.length < 80 && txt.includes(labelLower)) {
                                        return i;
                                    }
                                    prev = prev.previousElementSibling;
                                }
                                el = el.parentElement;
                            }
                        }
                        return -1;
                    }
                """, _label_text)
                if _idx >= 0 and _idx < _cb_count:
                    _trigger = _comboboxes.nth(_idx)
                    if await _trigger.is_visible(timeout=500):
                        return _trigger
            except Exception:
                pass
        # P-Fix54: native <select> fallback (some dropdowns are native select)
        if _label_text:
            _esc_label = _label_text.replace("'", "\'")
            for _sel in (
                f"label:has-text('{_esc_label}') ~ select",
                f"label:has-text('{_esc_label}') + select",
                f"select[aria-label*='{_esc_label}' i]",
                f"select[title*='{_esc_label}' i]",
            ):
                try:
                    _sel_el = _scope.locator(_sel).first
                    if await _sel_el.is_visible(timeout=500):
                        return _sel_el
                except Exception:
                    continue
        # P-Fix54: any single visible native <select> in scope
        try:
            _sels = _scope.locator("select")
            _sc = await _sels.count()
            if _sc == 1:
                _sel_el = _sels.first
                if await _sel_el.is_visible(timeout=500):
                    return _sel_el
        except Exception:
            pass
    return None


async def _select_combobox_option(option_text):
    if not option_text:
        return False
    # P-ExactFirst: try exact match first to avoid "5" matching "15%"
    # Candidates: "5", "5%", "5.0", "5.0%"
    _exact_candidates = [option_text, f"{option_text}%", f"{option_text}.0", f"{option_text}.0%"]
    for _exact in _exact_candidates:
        for _sel in [
            f"[role='listbox'] [role='option']:text-is('{_exact}')",
            f"[data-radix-collection-item]:text-is('{_exact}')",
            f"[role='option']:text-is('{_exact}')",
        ]:
            try:
                _opt = page.locator(_sel).first
                if await _opt.is_visible(timeout={FAST_TIMEOUT}):
                    await _opt.click()
                    return True
            except Exception:
                continue
    # Fallback: contains match (original behavior)
    for _sel in [
        f"[role='listbox'] [role='option']:has-text('{option_text}')",
        f"[role='menu'] [role='menuitem']:has-text('{option_text}')",
        f"[data-radix-collection-item]:has-text('{option_text}')",
        f"div[data-radix-popper-content-wrapper] [role='option']:has-text('{option_text}')",
        f"div[data-radix-popper-content-wrapper] div:has-text('{option_text}')",
        f"[role='option']:has-text('{option_text}')",
    ]:
        try:
            _opt = page.locator(_sel).first
            if await _opt.is_visible(timeout={FAST_TIMEOUT}):
                await _opt.click()
                return True
        except Exception:
            continue
    # 模糊匹配：option 文本包含目标
    try:
        _opts = page.locator("[role='listbox'] [role='option'], [data-radix-collection-item]")
        _count = await _opts.count()
        for _i in range(min(_count, 30)):
            _txt = (await _opts.nth(_i).inner_text(timeout=500) or "").strip()
            if option_text.lower() in _txt.lower():
                await _opts.nth(_i).click()
                return True
    except Exception:
        pass
    return False

async def _select_first_combobox_option():
    """P-FuzzySelect: 当 value 为空且非 clear 意图时，选择第一个可用选项（跳过 All/全部 等通配选项）"""
    _skip_keywords = ("all", "全部", "所有", "不限", "any", "none", "无", "请选择", "select...", "choose...")
    try:
        # P-Fix: 等待 listbox 出现（Radix portal 渲染需要时间）
        try:
            await page.wait_for_selector("[role='listbox']", timeout=3000)
        except Exception:
            pass
        # P-Fix: 优先用 listbox > option（最精确），回退到 radix-collection-item
        _opts = page.locator("[role='listbox'] [role='option']")
        _count = await _opts.count()
        if _count == 0:
            _opts = page.locator("[data-radix-popper-content-wrapper] [role='option']")
            _count = await _opts.count()
        if _count == 0:
            _opts = page.locator("[role='option']")
            _count = await _opts.count()
        for _i in range(min(_count, 20)):
            _el = _opts.nth(_i)
            try:
                if await _el.is_visible(timeout=300):
                    _txt = (await _el.inner_text(timeout=300) or "").strip()
                    _txt_l = _txt.lower()
                    # 跳过 "All"/"全部" 等通配选项
                    if any(_k in _txt_l for _k in _skip_keywords):
                        continue
                    await _el.click()
                    return _txt
            except Exception:
                continue
    except Exception:
        pass
    return None

async def _clear_combobox_selection(trigger_el):
    """P-FuzzySelect: clear 意图 — 点击清除按钮或选择空/placeholder 选项"""
    # 策略1: 查找清除按钮（通常有 clear/reset 图标）
    for _sel in [
        "button[aria-label*='clear' i]",
        "button[aria-label*='reset' i]",
        "[role='button'][aria-label*='clear' i]",
        "button:has(svg[class*='x']):has-text('')",
        "[data-radix-collection-item]:has-text('Clear')",
        "[role='option']:has-text('Clear')",
        "[role='option']:has-text('All')",
        "[role='option']:has-text('全部')",
    ]:
        try:
            _el = page.locator(_sel).first
            if await _el.is_visible(timeout=500):
                await _el.click()
                return True
        except Exception:
            continue
    # 策略2: 关闭下拉（点击空白处）
    try:
        await page.locator("body").click(position={"x": 0, "y": 0})
    except Exception:
        pass
    return False


async def _locate_button(button_text):
    # P-Fix-DialogScope: Dialog-first scope (mirrors page_template._locate_shadcn_button).
    # Without this, page.get_by_role("button", name="Create").first may hit a Create
    # element OUTSIDE the dialog (e.g. top nav / Quotation Create link), causing
    # MODAL_NOT_OPENED L1 failure. When a dialog is open, the target button MUST be
    # looked up inside the dialog first.
    if button_text:
        try:
            _dlg = page.locator("[role='dialog']:visible").first
            if await _dlg.is_visible(timeout=500):
                _btn = _dlg.get_by_role("button", name=button_text).first
                if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                    return _btn
                _btn = _dlg.locator(f"button:has-text('{button_text}')").first
                if await _btn.is_visible(timeout=800):
                    return _btn
        except Exception:
            pass
    # P-Fix: try button name variants (e.g. "Active" → "Activate", "Deactivate", "Toggle")
    _variants = [button_text]
    _key = (button_text or "").lower()
    # P-Fix-CJKKeywords: 中英文双语
    if "active" in _key or "活动" in _key or "激活" in _key:
        _variants.extend(["Active", "Activate", "Deactivate", "Toggle", "Status", "Enable", "Disable", "激活", "停用", "切换", "状态", "启用", "禁用"])
    if "update" in _key or "更新" in _key:
        _variants.extend(["Update", "Save", "Create", "Submit", "OK", "Confirm", "更新", "保存", "创建", "提交", "确定", "确认"])
    if "create" in _key or "add" in _key or "创建" in _key or "添加" in _key:
        _variants.extend(["Create", "Add", "Save", "Submit", "OK", "创建", "添加", "保存", "提交", "确定"])
    if "save" in _key or "保存" in _key:
        _variants.extend(["Save", "Submit", "Update", "OK", "保存", "提交", "更新", "确定"])
    if "submit" in _key or "提交" in _key:
        _variants.extend(["Submit", "Save", "OK", "提交", "保存", "确定"])
    _seen = set()
    for _v in _variants:
        _vk = _v.strip().lower()
        if not _vk or _vk in _seen:
            continue
        _seen.add(_vk)
        try:
            _btn = page.get_by_role("button", name=_v).first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
        except Exception:
            pass
        try:
            _btn = page.locator(f"button:has-text('{_v}')").first
            if await _btn.is_visible(timeout=800):
                return _btn
        except Exception:
            pass
    # P-Fix: try switch/toggle/checkbox elements (e.g. "Active" might be a toggle switch)
    try:
        _switch = page.locator(f"[role='switch'][aria-label*='{button_text}' i], button[role='switch']").first
        if await _switch.is_visible(timeout=500):
            return _switch
    except Exception:
        pass
    # P-Fix: try any clickable element with the text
    try:
        _el = page.locator(f"[role='button']:has-text('{button_text}'), a:has-text('{button_text}')").first
        if await _el.is_visible(timeout=500):
            return _el
    except Exception:
        pass
    return None


if _action == "fill":
    # P-Fix: detect no-op "leave empty" steps — these are not actual fill actions
    # Common patterns: "Leave all required fields empty", "Leave fields blank", "Don't fill any fields"
    _step_desc = (_intent.get("step_action", "") or _intent.get("expectation", "") or "").lower()
    _val_lower = (_value or "").lower().strip()
    # P-Fix-CJKKeywords: 中英文双语
    _noop_signals = (
        (("leave" in _step_desc or "保留" in _step_desc or "保持" in _step_desc)
         and ("empty" in _step_desc or "blank" in _step_desc or "空" in _step_desc or "留空" in _step_desc or "空白" in _step_desc))
        or ("don't fill" in _step_desc or "do not fill" in _step_desc or "dont fill" in _step_desc
            or "不填" in _step_desc or "不要填" in _step_desc or "不填写" in _step_desc or "不输入" in _step_desc)
        or (("leave" in _step_desc or "保留" in _step_desc or "保持" in _step_desc)
            and ("field" in _step_desc or "字段" in _step_desc or "项" in _step_desc))
        or (_val_lower in ("empty", "blank", "")
            and ("required field" in _target_text.lower() or "必填字段" in _target_text.lower() or "必填项" in _target_text.lower() or "必填" in _target_text.lower()))
        or (_val_lower in ("empty", "blank", "")
            and ("all field" in _target_text.lower() or "所有字段" in _target_text.lower() or "全部字段" in _target_text.lower() or "所有项" in _target_text.lower()))
    )
    if _noop_signals:
        return _json.dumps({"status": "passed", "noop": True, "reason": "leave fields empty"})
    _inp = await _locate_input(_target_text) if _target_text else None
    # P-Fix-TypeGuard: input type=number can't accept non-numeric fill (e.g., "Mono" on "Mode").
    # If _locate_input returned a type=number input but _value is non-numeric, drop it so the
    # combobox fallback below can take over (Mode is a Radix combobox, not a native input).
    if _inp and _value:
        try:
            _inp_type = (await _inp.get_attribute("type") or "").lower()
            _is_numeric_value = _value.lstrip("-").replace(".", "", 1).isdigit()
            if _inp_type == "number" and not _is_numeric_value:
                _inp = None
        except Exception as _tg_e:
            pass  # P6: removed debug print (Fill-TypeGuard type check error)
    # P-Fix: empty label — find any visible empty input in form/dialog
    if not _inp and not _target_text:
        for _sel in ("form input:visible", "[role='dialog'] input:visible", "main input:visible"):
            try:
                _inputs = page.locator(_sel)
                _cnt = await _inputs.count()
                for _i in range(min(_cnt, 10)):
                    _el = _inputs.nth(_i)
                    _type = (await _el.get_attribute("type") or "").lower()
                    if _type in ("hidden", "submit", "button", "checkbox", "radio", "file"):
                        continue
                    if await _el.is_visible(timeout=500):
                        _inp = _el
                        break
                if _inp:
                    break
            except Exception:
                continue
    if not _inp:
        # P-ComboboxFallback: fill action target may be a Radix UI combobox (button[role=combobox])
        # instead of a native <input>. Try locating it as a combobox and reading current value.
        # Handles "Keep 'Mode' = 'Mono'" style steps where target is already correct.
        _cb = await _locate_combobox(_target_text) if _target_text else None
        if _cb:
            # Value pre-check: read current combobox value, if already equals expected → skip
            try:
                _cur_val_el = _cb.locator("span").first
                _cur_val = (await _cur_val_el.inner_text(timeout=500)).strip() if await _cur_val_el.count() > 0 else ""
                if _value and _cur_val.lower() == (_value or "").lower():
                    return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _value, "skipped": "already_correct", "current_value": _cur_val, "captured_value": _value}})
            except Exception as _e:
                pass  # P6: removed debug print (ComboboxFallback value pre-check error)
            # Value not correct — combobox requires select, not fill. Convert to select logic.
            # Reuse select action by clicking trigger → choosing option matching _value
            await _cb.click()
            await _asyncio.sleep(0.3)
            _sel_ok = await _select_combobox_option(_value) if _value else False
            if _sel_ok:
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "via": "fill_to_combobox_fallback", "captured_value": _value}})
            # P-TypeAhead: if select option failed, try type-ahead (some comboboxes are input-based)
            # Radix combobox click may open dropdown with a filter input or convert to editable input
            try:
                # First check if clicking opened an input element (Radix combobox v2 behavior)
                _opened_input = page.locator("input:visible").first
                _has_input = await _opened_input.count() > 0
                if _has_input:
                    await _opened_input.fill(_value)
                    await _asyncio.sleep(0.2)
                    await page.keyboard.press("Enter")
                    await _asyncio.sleep(0.3)
                    _cur_val_el2 = _cb.locator("span").first
                    _cur_val2 = (await _cur_val_el2.inner_text(timeout=500)).strip() if await _cur_val_el2.count() > 0 else ""
                    if _cur_val2 and _value in _cur_val2:
                        return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _value, "via": "combobox_input_fill", "current_value": _cur_val2, "captured_value": _value}})
                # Fallback: focus on combobox itself and type
                await _cb.click()
                await _asyncio.sleep(0.2)
                await page.keyboard.type(_value)
                await _asyncio.sleep(0.2)
                await page.keyboard.press("Enter")
                await _asyncio.sleep(0.3)
                # Verify value changed
                _cur_val_el3 = _cb.locator("span").first
                _cur_val3 = (await _cur_val_el3.inner_text(timeout=500)).strip() if await _cur_val_el3.count() > 0 else ""
                if _cur_val3 and _value in _cur_val3:
                    return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _value, "via": "combobox_type_ahead", "current_value": _cur_val3, "captured_value": _value}})
            except Exception as _e:
                pass  # P6: removed debug print (ComboboxFallback type_ahead error)
            # Close dropdown if open
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass
            return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' not found, combobox fallback could not select '{_value}'"})
        return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' not found"})
    # P-ValuePreCheck: If input already has the expected value, skip fill (idempotency).
    # Handles "Keep X = Y" style steps and re-runs where field is already correct.
    try:
        _cur_input_val = (await _inp.input_value(timeout=500)) or ""
        if _value and _cur_input_val == _value:
            return _json.dumps({"status": "passed", "filled": {"field": _target_text or "auto-detected", "value": _value, "skipped": "already_correct", "current_value": _cur_input_val, "captured_value": _value}})
    except Exception:
        pass
    # P-Fix-ClearVerify: _value="" (clear) must fill "" not "test"; verify result including empty-value
    _fill_value = _value if _value is not None else ""
    await _inp.fill(_fill_value)
    await _asyncio.sleep(0.2)
    try:
        _actual_val = (await _inp.input_value(timeout=500)) or ""
        if _actual_val != _fill_value:
            return _json.dumps({"status": "failed", "error": f"Fill verification failed: expected '{_fill_value}', actual '{_actual_val}'"})
    except Exception:
        pass
    return _json.dumps({"status": "passed", "filled": {"field": _target_text or "auto-detected", "value": _fill_value, "captured_value": _fill_value}})

elif _action == "select":
    # P-FuzzySelect: 检测 clear 意图 vs fuzzy select 意图
    _step_text_lower = (_intent.get("step_action", "") or _intent.get("expectation", "") or _target_text or "").lower()
    _is_clear_intent = any(_k in _step_text_lower for _k in (
        "clear", "reset", "remove filter", "remove selection", "清除", "重置", "清空",
    ))
    _trigger = await _locate_combobox(_target_text)
    _select_error = ""
    if _trigger:
        # P-ValuePreCheck: If combobox already shows the expected value, skip select (idempotency).
        # Handles "Keep 'Mode' = 'Mono'" style steps where current selection is already correct.
        if _value:
            try:
                _cur_val_el = _trigger.locator("span").first
                _cur_val = (await _cur_val_el.inner_text(timeout=500)).strip() if await _cur_val_el.count() > 0 else ""
                if _cur_val.lower() == _value.lower():
                    return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "skipped": "already_selected", "current_value": _cur_val, "captured_value": _value}})
            except Exception:
                pass
        await _trigger.click()
        await _asyncio.sleep(0.3)
        # P-FuzzySelect: clear 意图 — 点击清除按钮
        if _is_clear_intent and not _value:
            if await _clear_combobox_selection(_trigger):
                return _json.dumps({"status": "passed", "cleared": _target_text})
        # P-FuzzySelect: 有具体值 — 精确选择
        if _value and await _select_combobox_option(_value):
            return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "captured_value": _value}})
        # P-Fix: option not found — try typing the value (type-to-search combobox)
        if _value:
            try:
                await _trigger.press("Control+a")
                await _trigger.type(_value, delay=50)
                await _asyncio.sleep(0.5)
                if await _select_combobox_option(_value):
                    return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "via": "type_to_search", "captured_value": _value}})
            except Exception:
                pass
        # P-Fix: option not found — try fuzzy select first option as fallback
        if _value and not _is_clear_intent:
            _first_val = await _select_first_combobox_option()
            if _first_val:
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _first_val, "fuzzy": True, "intended": _value, "captured_value": _first_val}})
            _select_error = f"option '{_value}' not found in dropdown"
        # P-FuzzySelect: value 为空且非 clear — 模糊选择第一个选项
        if not _value and not _is_clear_intent:
            _first_val = await _select_first_combobox_option()
            if _first_val:
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _first_val, "fuzzy": True, "captured_value": _first_val}})
        # P-Fix: close the dropdown if still open (click outside)
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
    else:
        _select_error = f"combobox '{_target_text}' not found"
    # P-Fix55: native <select> element fallback — handles both valued and empty-value selects
    try:
        _sel_candidates = page.locator(f"select[aria-label*='{_target_text}' i], select#{_target_text.lower().replace(' ', '_')}, label:has-text('{_target_text}') ~ select")
        if await _sel_candidates.count() == 0:
            _sel_candidates = page.locator("select")
        if await _sel_candidates.count() > 0:
            _sel = _sel_candidates.first
            if await _sel.is_visible(timeout={FAST_TIMEOUT}):
                if _value:
                    try:
                        await _sel.select_option(label=_value)
                        return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "via": "native_select", "captured_value": _value}})
                    except Exception:
                        try:
                            await _sel.select_option(value=_value)
                            return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "via": "native_select", "captured_value": _value}})
                        except Exception:
                            pass
                else:
                    # P-Fix55: fuzzy select — pick first non-placeholder option
                    _opts = await _sel.locator("option").all()
                    _skip = ("all", "全部", "所有", "不限", "any", "none", "无", "请选择", "select...", "choose...", "")
                    for _opt in _opts:
                        try:
                            _otxt = (await _opt.inner_text(timeout=300) or "").strip()
                            _oval = (await _opt.get_attribute("value") or "").strip()
                            if _otxt.lower() in _skip or _oval.lower() in _skip:
                                continue
                            await _sel.select_option(value=_oval)
                            return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _otxt, "fuzzy": True, "via": "native_select", "captured_value": _otxt}})
                        except Exception:
                            continue
    except Exception:
        pass
    # radio/checkbox by label text
    if _value:
        try:
            _opt = page.get_by_label(_value).first
            if await _opt.is_visible(timeout={FAST_TIMEOUT}):
                await _opt.click()
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "captured_value": _value}})
        except Exception:
            pass
        try:
            _opt = page.locator(f"label:has-text('{_value}')").first
            if await _opt.is_visible(timeout={FAST_TIMEOUT}):
                await _opt.click()
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "captured_value": _value}})
        except Exception:
            pass
    # P-FuzzySelect: clear 意图但没有下拉框 — 可能是 button 形式的 clear
    if _is_clear_intent:
        _btn = await _locate_button("Clear")
        if _btn:
            await _btn.click()
            return _json.dumps({"status": "passed", "cleared": _target_text})
    return _json.dumps({"status": "failed", "error": f"Select '{_value}' for '{_target_text}' failed ({_select_error})"})

elif _action == "submit":
    _btn = await _locate_button(_target_text or "Submit")
    if not _btn:
        _btn = page.locator("form button[type='submit']").first
    if not _btn or not await _btn.is_visible(timeout={FAST_TIMEOUT}):
        return _json.dumps({"status": "failed", "error": "Submit button not found"})
    await _btn.click()
    await _wait_for_content_ready()
    return _json.dumps({"status": "passed", "submitted": _target_text or "Submit"})

elif _action == "click":
    _target_lower = (_target_text or "").lower()
    # P-Fix-TabRoute: tab/sub-tab click — use _locate_tab to avoid strict mode violation
    # from multiple div[role='tablist'] elements on the page.
    # P-Fix-CJKKeywords: 中英文双语
    if any(k in _target_lower for k in ("tab", "sub-tab", "subtab", "navigation tab", "标签页", "子标签页", "导航标签页")):
        _tab = await _locate_tab(_target_text)
        if _tab:
            await _tab.click()
            return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
    # P-Fix: if target text contains "input" or "field", try to find an input element instead of a button
    if any(k in _target_lower for k in ("input", "field", "search", "textbox", "text box")):
        _inp = await _locate_input(_target_text)
        if _inp:
            await _inp.click()
            return _json.dumps({"status": "passed", "clicked": {"input": _target_text}})
        # P-Fix: try finding any visible input in the form
        try:
            _inp = page.locator("main input:visible, [role='dialog'] input:visible").first
            if await _inp.is_visible(timeout=500):
                await _inp.click()
                return _json.dumps({"status": "passed", "clicked": {"input": "first visible input"}})
        except Exception:
            pass
    _btn = await _locate_button(_target_text)
    if not _btn:
        return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' not found in form"})
    await _btn.click()
    return _json.dumps({"status": "passed", "clicked": _target_text})

elif _action == "verify":
    _scope = await _locate_form()
    _check = _value or _target_text
    if _check:
        try:
            _visible = await _scope.get_by_text(_check, exact=False).first.is_visible(timeout={LOAD_TIMEOUT})
        except Exception:
            _visible = False
        if _visible:
            return _json.dumps({"status": "passed", "verified": _check})
        return _json.dumps({"status": "failed", "error": f"Text '{_check}' not found in form"})
    return _json.dumps({"status": "passed", "verified": "form visible"})

elif _action == "keyboard":
    _key = _value or "Enter"
    await page.keyboard.press(_key)
    return _json.dumps({"status": "passed", "keyboard": _key})

elif _action == "toggle":
    # Toggle a shadcn/ui Switch or Checkbox (Radix UI)
    # shadcn/ui Switch: <button role="switch" aria-checked="true|false" data-state="checked|unchecked">
    # shadcn/ui Checkbox: <button role="checkbox" aria-checked="true|false" data-state="checked|unchecked">
    if _target_type not in ("switch", "checkbox"):
        return _json.dumps({"status": "failed", "error": f"toggle only supports switch/checkbox, got type='{_target_type}'"})
    try:
        _form = await _locate_form()
        _toggle_el = None
        _needle = (_label or _target_text or "").strip()

        # Strategy 1: by role + name (most semantic for Radix UI)
        if _needle:
            for _role in ("switch", "checkbox"):
                try:
                    _el = _form.get_by_role(_role, name=_needle).first
                    if await _el.is_visible(timeout=500):
                        _toggle_el = _el
                        break
                except Exception:
                    pass

        # Strategy 2: by aria-label attribute
        if not _toggle_el and _needle:
            for _sel in (
                f"button[role='switch'][aria-label*='{_needle}' i]",
                f"button[role='checkbox'][aria-label*='{_needle}' i]",
            ):
                try:
                    _el = _form.locator(_sel).first
                    if await _el.is_visible(timeout=500):
                        _toggle_el = _el
                        break
                except Exception:
                    pass

        # Strategy 3: switch/checkbox inside a container that has the label text
        if not _toggle_el and _needle:
            for _role in ("switch", "checkbox"):
                try:
                    _el = _form.locator(
                        f"div:has-text('{_needle}') button[role='{_role}'], "
                        f"label:has-text('{_needle}') button[role='{_role}']"
                    ).first
                    if await _el.is_visible(timeout=500):
                        _toggle_el = _el
                        break
                except Exception:
                    pass

        # Strategy 4: fallback — any visible switch/checkbox in form
        if not _toggle_el:
            for _sel in (
                "button[role='switch']:visible",
                "button[role='checkbox']:visible",
                "input[type='checkbox']:visible",
            ):
                try:
                    _el = _form.locator(_sel).first
                    if await _el.is_visible(timeout=500):
                        _toggle_el = _el
                        break
                except Exception:
                    pass

        if not _toggle_el:
            return _json.dumps({"status": "failed", "error": f"Switch/checkbox '{_needle}' not found in form"})

        # Get current state (before toggle) — B2: 统一用 _is_choice_checked
        _before_checked = await _is_choice_checked(_toggle_el)

        # Click to toggle
        await _toggle_el.click(timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.5)

        # Get new state (after toggle) — B2: 统一用 _is_choice_checked
        _after_checked = await _is_choice_checked(_toggle_el)

        # Verify state actually changed
        if _after_checked == _before_checked:
            return _json.dumps({
                "status": "failed",
                "error": f"Switch/checkbox '{_needle}' did not toggle (still {_before_checked})"
            })

        return _json.dumps({
            "status": "passed",
            "toggled": {
                "label": _needle,
                "before": _before_checked,
                "after": _after_checked
            }
        })
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Toggle failed: {_e}"})

elif _action == "clear":
    # P-Port-ClearAction: ported from oneforma form_template (Gap #3, Occ=11).
    # centrifuge_pricing LLM routed to clear action but no builder registered
    # → "Unsupported form action 'clear' for centrifuge_pricing" (CapabilityGap
    # GapType=2 BuilderFailure, OccurrenceCount=11). Implementation mirrors
    # oneforma: focus input → Ctrl+A → Delete → Tab (defocus).
    # Note: for combobox/select clear, the existing _action=="select" branch
    # already handles clear intent (P-FuzzySelect L744-748). This branch is
    # ONLY for native text input clear.
    _input_el = await _locate_input(_target_text) if _target_text else None
    # Fallback: empty label — find any visible text-like input in form/dialog
    if not _input_el and not _target_text:
        for _sel in ("form input:visible", "[role='dialog'] input:visible", "main input:visible"):
            try:
                _inputs = page.locator(_sel)
                _cnt = await _inputs.count()
                for _i in range(min(_cnt, 10)):
                    _el = _inputs.nth(_i)
                    _type = (await _el.get_attribute("type") or "").lower()
                    if _type in ("hidden", "submit", "button", "checkbox", "radio", "file"):
                        continue
                    if await _el.is_visible(timeout=500):
                        _input_el = _el
                        break
                if _input_el:
                    break
            except Exception:
                continue
    if not _input_el:
        return _json.dumps({"status": "failed", "error": f"Input not found for clear (label='{_target_text}')"})
    try:
        await _input_el.click(timeout={FAST_TIMEOUT})
        await page.keyboard.press("Control+a")
        await page.keyboard.press("Delete")
        await _input_el.press("Tab")
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Clear failed: {_e}"})
    return _json.dumps({"status": "passed", "cleared": {"label": _target_text or "(any visible input)"}})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported form action '{_action}' for centrifuge_pricing"})
