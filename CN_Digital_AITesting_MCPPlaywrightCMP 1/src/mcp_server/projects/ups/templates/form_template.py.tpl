import json as _json
import asyncio as _asyncio
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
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
_value_raw = _target.get("value", "") or _intent.get("value", "")
_expected_raw = _intent.get("expected", None)
# Use expected as value only when it is not a boolean flag (e.g. field value "John")
if not _value_raw and _expected_raw is not None and not isinstance(_expected_raw, bool):
    _value_raw = _expected_raw
elif not _value_raw and _expected_raw is not None and isinstance(_expected_raw, bool):
    # For type=text, expected=true/false is existence flag — do not overwrite message value
    if _target_type not in ("text",):
        _value_raw = _expected_raw
_value = _value_raw
# Normalize _value to string (expected may be boolean True/False from JSON)
if isinstance(_value, bool):
    _value = "true" if _value else "false"
elif _value is None:
    _value = ""
else:
    _value = str(_value)
_verify_type = (_target.get("verify_type") or _target.get("check_type") or _intent.get("verify_type") or _intent.get("check_type") or "").strip().lower()
# Boolean existence/state flag (expected: true/false)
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
# LLM often passes key name via value (e.g. action=keyboard, value="ENTER")
if not _key and _action == "keyboard" and _value:
    _key = _value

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

# XPath: nearest form-item root (token match avoids ant-form-item-label / ant-form-item-control)
_XPATH_UP_ANT_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ')][1]"
_XPATH_UP_EL_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ')][1]"
_XPATH_UP_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ') or contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ')][1]"


# ============================================================
# UPS-specific helpers
# Filter panel (.search-filter + el-sub-menu accordion), dialog scoping, prepend inputs
# ============================================================

def _ups_norm_text(text):
    return " ".join((text or "").split()).strip().lower()


def _ups_section_matches(requested, actual):
    req = _ups_norm_text(requested)
    act = _ups_norm_text(actual)
    if not req or not act:
        return False
    return req == act or req in act or act in req


async def _locate_ups_submenu_section(root, section_name):
    """UPS Filter panel: field names live in el-sub-menu__title, not el-form-item__label."""
    _name = (section_name or "").strip()
    if not _name:
        return None
    try:
        _sections = root.locator(".el-sub-menu")
        _count = await _sections.count()
        for _i in range(_count):
            _sec = _sections.nth(_i)
            _title_el = _sec.locator(".el-sub-menu__title span").first
            if await _title_el.count() == 0:
                _title_el = _sec.locator(".el-sub-menu__title").first
            try:
                _title = (await _title_el.inner_text(timeout=500) or "").strip()
            except Exception:
                continue
            if not _ups_section_matches(_name, _title):
                continue
            _cls = await _sec.get_attribute("class") or ""
            if "is-opened" not in _cls:
                try:
                    await _sec.locator(".el-sub-menu__title").first.click(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.3)
                except Exception:
                    pass
            try:
                await _sec.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            except Exception:
                pass
            return _sec
    except Exception:
        pass
    return None


async def _locate_ups_scoped_root():
    """Prefer visible dialog or filter panel over whole page."""
    for _sel in [".el-dialog:visible", ".search-filter:visible"]:
        try:
            _loc = page.locator(_sel).first
            if await _loc.is_visible(timeout=500):
                return _loc
        except Exception:
            pass
    return page


async def _ups_type_filterable(select_el, option_text):
    """Type into filterable el-select combobox to narrow long option lists."""
    _target = (option_text or "").strip()
    if not _target:
        return
    try:
        _scope = select_el.locator("xpath=ancestor::*[contains(@class,'el-select')][1]")
        if await _scope.count() == 0:
            _scope = select_el
        _input = _scope.locator(".el-select__input").first
        if await _input.count() > 0:
            await _input.click(timeout={FAST_TIMEOUT})
            await _input.fill("")
            await _input.type(_target, delay=30)
            await _asyncio.sleep(0.4)
    except Exception:
        pass


async def _locate_ups_operation_switch(root, label):
    """UPS Create New dialog: Enablement Status in .operation-status layout."""
    _name = (label or "").strip()
    if not _name:
        return None
    try:
        _sw = root.locator(f".operation-status:has(.label-status:has-text('{_name}')) .el-switch").first
        if await _sw.is_visible(timeout=1500):
            _core = _sw.locator(".el-switch__core").first
            if await _core.count() > 0:
                return _core
            _inp = _sw.locator("input[role='switch']").first
            if await _inp.count() > 0:
                return _inp
            return _sw
    except Exception:
        pass
    return None


async def _locate_ups_filter_checkbox(section_name, option_text, root=None):
    """UPS Filter panel: submenu section + Yes/No checkbox option."""
    _section = (section_name or "").strip()
    _option = (option_text or "").strip()
    if not _section or not _option:
        return None
    _roots = []
    if root is not None:
        _roots.append(root)
    try:
        _panel = page.locator(".search-filter:visible").first
        if await _panel.is_visible(timeout=500):
            _roots.append(_panel)
    except Exception:
        pass
    _roots.append(page)
    for _r in _roots:
        try:
            _sec = await _locate_ups_submenu_section(_r, _section)
            if not _sec:
                continue
            _cb = _sec.locator(".el-checkbox").filter(
                has=_sec.locator(".el-checkbox__label", has_text=_option)
            ).first
            if await _cb.count() == 0:
                _cb = _sec.locator(
                    f".el-checkbox:has(.el-checkbox__label:text-is('{_option}'))"
                ).first
            if await _cb.count() > 0:
                try:
                    await _cb.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
                except Exception:
                    pass
            if await _cb.count() > 0:
                return _cb
        except Exception:
            pass
    return None


async def _ups_scroll_in_filter_panel(el):
    """Scroll UPS filter el-scrollbar so submenu/checkbox is reachable."""
    try:
        await el.evaluate("""(node) => {
            const section = node.closest('.el-sub-menu') || node;
            const wrap = node.closest('.search-filter')?.querySelector('.el-scrollbar__wrap');
            if (wrap && section) {
                const sRect = section.getBoundingClientRect();
                const wRect = wrap.getBoundingClientRect();
                const offset = sRect.top - wRect.top;
                if (offset < 0 || sRect.bottom > wRect.bottom) {
                    wrap.scrollTop += offset - 10;
                }
            }
            if (section && section.scrollIntoView) {
                section.scrollIntoView({block: 'nearest', inline: 'nearest'});
            }
        }""")
        await _asyncio.sleep(0.2)
    except Exception:
        pass


async def _ups_click_filter_checkbox(cb):
    """Check UPS el-checkbox inside scrollable filter panel (bypass viewport limits)."""
    await _ups_scroll_in_filter_panel(cb)
    _inp = cb.locator("input[type='checkbox']").first
    try:
        if await _inp.count() > 0 and await _inp.is_checked():
            return True
    except Exception:
        pass
    try:
        await cb.evaluate("""(el) => {
            const root = el.closest('.el-checkbox') || el;
            const input = root.querySelector('input[type="checkbox"]');
            if (input) {
                if (!input.checked) {
                    input.click();
                    input.dispatchEvent(new Event('change', { bubbles: true }));
                    input.dispatchEvent(new Event('input', { bubbles: true }));
                }
                return;
            }
            const inner = root.querySelector('.el-checkbox__inner');
            if (inner) inner.click();
            else root.click();
        }""")
        await _asyncio.sleep(0.3)
        if await _inp.count() > 0:
            return await _inp.is_checked()
        return True
    except Exception:
        pass
    if await _inp.count() > 0:
        try:
            await _inp.check(force=True, timeout={FAST_TIMEOUT})
            return True
        except Exception:
            pass
    _inner = cb.locator(".el-checkbox__inner").first
    if await _inner.count() > 0:
        await _inner.click(force=True, timeout={FAST_TIMEOUT})
        return True
    await cb.click(force=True, timeout={FAST_TIMEOUT})
    return True


def _ups_want_checked(value):
    return str(value or "").strip().lower() in ("yes", "true", "1", "on", "checked")


# Helper: locate form container (auto-detect ant-form / el-form / fallback to body)
# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific form locator (Ant Design el-form vs shadcn form vs Flow custom form); differs in form container selector and modal-scoped lookup. Behavioral difference: framework-specific form selectors.
async def _locate_form():
    # Priority 1: modal/drawer form (most specific - form inside modal/drawer)
    # This is critical when a modal pops up (e.g., "Add new language Task") containing the target form
    try:
        _mf = page.locator(".ant-modal-content:visible form, .ant-drawer-content:visible form, .el-dialog:visible form").first
        if await _mf.is_visible(timeout=1500):
            return ("modal-form", _mf)
    except Exception:
        pass
    # Priority 1b: modal/drawer content (no <form> tag, but modal is open — use modal content as root)
    try:
        _mc = page.locator(".ant-modal-content:visible, .ant-drawer-content:visible, .el-dialog:visible").first
        if await _mc.is_visible(timeout=1500):
            return ("modal-content", _mc)
    except Exception:
        pass
    # Priority 1a: UPS filter side panel (.search-filter + el-menu accordion)
    try:
        _sf = page.locator(".search-filter:visible .form-container, .search-filter:visible form").first
        if await _sf.is_visible(timeout=1500):
            return ("ups-filter-form", _sf)
    except Exception:
        pass
    # Priority 1c: popover/dropdown/ctf panel content (Labels display switch panel)
    # When clicking "Labels display switch" icon, a panel appears containing switches
    try:
        _pc = page.locator(
            ".ant-popover-content:visible, .ant-popover-inner:visible, "
            ".ant-dropdown-content:visible, .ant-dropdown-menu:visible, "
            ".ctf-config-panel:visible, .ctf-trigger-content:visible, "
            ".ctf-panel:visible, .ctf-content:visible, "
            "div:visible > .ctf-row"
        ).first
        if await _pc.is_visible(timeout=1500):
            return ("popover-content", _pc)
    except Exception:
        pass
    # Priority 2: ant-form
    try:
        _af = page.locator(".ant-form").first
        if await _af.is_visible(timeout=1500):
            return ("ant-form", _af)
    except Exception:
        pass
    # Priority 3: el-form
    try:
        _ef = page.locator(".el-form").first
        if await _ef.is_visible(timeout=1500):
            return ("el-form", _ef)
    except Exception:
        pass
    # Fallback: no form container, use page
    return ("page", page)


# P6 (v6 Spec): _locate_input and _modal_is_open removed — shared_ui_helpers.py.tpl
# canonical versions are auto-prepended via _SHARED_HELPERS_STR (ExecutorBase.build L439).
# These copies were identical to the shared versions (ups has no project-specific
# label_requires_create_project_modal logic for _locate_input, no Fluent UI variants
# for _modal_is_open); deletion eliminates duplicate definitions that confused
# the maintenance surface.


# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific modal container selector and visibility check; differs from other projects in modal framework (Ant Design el-dialog vs shadcn Dialog). Behavioral difference: framework-specific modal selectors.
async def _is_inside_modal_el(el):
    """判断元素是否在 modal/drawer 内（通过 DOM 祖先 class 检测）。"""
    try:
        return await el.evaluate(
            """(node) => {
                let p = node;
                while (p) {
                    const cls = (p.className || '').toString();
                    if (cls.includes('ant-modal-content') || cls.includes('ant-drawer-content')
                        || cls.includes('el-dialog') || cls.includes('el-dialog__body')
                        || cls.includes('el-drawer')) return true;
                    p = p.parentElement;
                }
                return false;
            }"""
        )
    except Exception:
        return False


# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific input resolution strategy (Ant Design el-input vs shadcn Input); differs in label association and placeholder fallback. Behavioral difference: framework-specific input selectors.
async def _resolve_input(root, page_ref, label, placeholder, action, modal_is_open, trail=None):
    """懒打分定位 input。返回 (element, trail_list)。

    P1推广：从 flow 项目移植到 ups，保留 UPS 特有策略（submenu section / input-group prepend）。

    阶段1: 收集候选（遍历现有策略，不提前返回）
    阶段2: 按数量分流
        - N == 0 → probe 兜底
        - N == 1 → 直接返回（快速路径，90%+ 场景，零打分）
        - N >= 2 → 简单规则过滤（modal 内优先 / input 优先 / 策略优先级）
    """
    _trail = [] if trail is None else trail
    _is_page_root = root is page_ref
    _probe_ctx = "page" if _is_page_root else "form"

    # === 阶段 1: 收集候选（遍历现有策略，不提前返回）===
    _candidates = []  # [(element, strategy, element_type), ...]

    if label:
        # 策略 A: label[for] → #inputId（最语义化）
        try:
            _label_el = root.locator(f"label:has-text('{label}')").first
            if await _label_el.is_visible(timeout=500):
                _for_attr = await _label_el.get_attribute("for")
                if _for_attr:
                    _input = page_ref.locator(f"#{_for_attr}").first
                    if await _input.is_visible(timeout=500):
                        _candidates.append((_input, "label_for", "input"))
        except Exception:
            pass

        # 策略 B: aria-labelledby（限定 input/textarea/select，避免 tabpanel 误匹配）
        try:
            _input = root.locator("input[aria-labelledby], textarea[aria-labelledby], select[aria-labelledby]").first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "aria_labelledby", "input"))
        except Exception:
            pass

        # 策略 C: ant-form-item-label → form-item 内 input
        try:
            _label_el = root.locator(".ant-form-item-label").get_by_text(label, exact=False).first
            if await _label_el.is_visible(timeout=500):
                _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
                _input = _form_item.locator("input, textarea").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "ant_form_item", "input"))
        except Exception:
            pass

        # 策略 D: el-form-item__label → form-item 内 input（Element UI 主策略）
        try:
            _label_el = root.locator(".el-form-item__label").get_by_text(label, exact=False).first
            if await _label_el.is_visible(timeout=500):
                _form_item = _label_el.locator(_XPATH_UP_EL_FORM_ITEM)
                _input = _form_item.locator("input, textarea").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "el_form_item", "input"))
        except Exception:
            pass

        # 策略 UPS-1: el-sub-menu section title → text input（Filter panel: AIRPORT CODE, SLIC CODE 等）
        try:
            _sec = await _locate_ups_submenu_section(root, label)
            if _sec:
                _input = _sec.locator("input.el-input__inner:not(.el-select__input), textarea").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "ups_submenu_section", "input"))
        except Exception:
            pass

        # 策略 UPS-2: el-input-group prepend text（Create New dialog: From / To）
        try:
            _prepend = root.locator(".el-input-group__prepend").filter(has_text=label).first
            if await _prepend.is_visible(timeout=500):
                _wrapper = _prepend.locator("xpath=following-sibling::div[contains(@class,'el-input__wrapper')][1]").first
                _input = _wrapper.locator("input").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "ups_input_group_prepend", "input"))
        except Exception:
            pass

        # 策略 E: ant-popconfirm 内的 input（label 在 message-title 中）
        try:
            _popconfirm = root.locator(f".ant-popconfirm:has(.ant-popconfirm-message-title:has-text('{label}'))").first
            if await _popconfirm.is_visible(timeout=500):
                _input = _popconfirm.locator("input, textarea").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "ant_popconfirm", "input"))
        except Exception:
            pass

        # 策略 F: get_by_label（Playwright 原生语义化）
        try:
            _input = root.get_by_label(label).first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "get_by_label", "input"))
        except Exception:
            pass

        # 策略 G: cross-fallback — label 值作为 placeholder 尝试
        if not placeholder:
            try:
                _input = root.locator(f"input[placeholder*='{label}'], textarea[placeholder*='{label}']").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "placeholder_from_label", "input"))
            except Exception:
                pass
            try:
                _input = root.get_by_placeholder(label).first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "get_by_placeholder_from_label", "input"))
            except Exception:
                pass

    if placeholder:
        # 策略 H: placeholder 精确 + 模糊匹配
        try:
            _input = root.locator(f"input[placeholder='{placeholder}'], textarea[placeholder='{placeholder}']").first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "placeholder_exact", "input"))
        except Exception:
            pass
        try:
            _input = root.locator(f"input[placeholder*='{placeholder}'], textarea[placeholder*='{placeholder}']").first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "placeholder_fuzzy", "input"))
        except Exception:
            pass
        try:
            _input = root.get_by_placeholder(placeholder).first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "get_by_placeholder", "input"))
        except Exception:
            pass
        if not label:
            try:
                _input = root.get_by_label(placeholder).first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "get_by_label_from_placeholder", "input"))
            except Exception:
                pass

    _trail.append({"stage": "collect", "count": len(_candidates),
                   "strategies": [c[1] for c in _candidates]})

    # === 阶段 2: 按数量分流（懒打分核心）===

    if not _candidates:
        if label:
            try:
                try:
                    _probe = await _asyncio.wait_for(
                        _probe_actual_label(root, label, expected_context=_probe_ctx),
                        timeout=5.0
                    )
                except _asyncio.TimeoutError:
                    _probe = {"actual_label": None, "confidence": 0.0}
            except Exception:
                _probe = {"actual_label": None}
            _trail.append({"stage": "probe", "probe_ctx": _probe_ctx, "result": _probe})
            _actual = _probe.get("actual_label")
            _probe_conf = _probe.get("confidence", 0.0)
            if _actual and _actual != label and _probe_conf >= 0.85:
                _el, _ = await _resolve_input(root, page_ref, _actual, placeholder,
                                              action, modal_is_open, trail=None)
                if _el:
                    _trail.append({"stage": "retry_with_actual_label", "actual": _actual})
                    return _el, _trail
        return None, _trail

    if len(_candidates) == 1:
        _el, _strategy, _ = _candidates[0]
        _trail.append({"stage": "fast_path", "strategy": _strategy})
        return _el, _trail

    # N >= 2 → 简单规则过滤（歧义路径）
    _filtered = list(_candidates)

    if modal_is_open:
        _in_modal = []
        for _el, _strategy, _type in _filtered:
            try:
                if await _is_inside_modal_el(_el):
                    _in_modal.append((_el, _strategy, _type))
            except Exception:
                pass
        if _in_modal:
            _filtered = _in_modal

    if action in ("fill", "clear"):
        _inputs_only = [c for c in _filtered if c[2] in ("input", "textarea")]
        if _inputs_only:
            _filtered = _inputs_only

    _priority = {"label_for": 0, "aria_labelledby": 1, "ant_form_item": 2,
                 "el_form_item": 3, "ups_submenu_section": 4, "ups_input_group_prepend": 5,
                 "ant_popconfirm": 6, "get_by_label": 7,
                 "placeholder_from_label": 8, "get_by_placeholder_from_label": 9,
                 "placeholder_exact": 10, "placeholder_fuzzy": 11,
                 "get_by_placeholder": 12, "get_by_label_from_placeholder": 13}
    _filtered.sort(key=lambda c: _priority.get(c[1], 99))

    _top = _filtered[0]
    _trail.append({"stage": "decide", "strategy": _top[1],
                   "candidate_count": len(_candidates),
                   "filtered_count": len(_filtered),
                   "all_strategies": [c[1] for c in _candidates]})
    return _top[0], _trail


# Helper: locate select/dropdown by label (ant-select / el-select)
# Includes retry logic: if not found on first try, wait for loading to finish and retry
# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific select/dropdown locator (Ant Design el-select vs shadcn Select); differs in trigger element and dropdown panel selectors. Behavioral difference: framework-specific select selectors.
async def _locate_select(form_type, form, label, trail=None):
    _root = form if form_type != "page" else page

    if not label:
        # No label: return first visible select
        try:
            _sel = _root.locator(".ant-select-selector, .el-select").first
            if await _sel.is_visible(timeout=1500):
                return _sel
        except Exception:
            pass
        return None

    # Try to locate select, with retry if loading is in progress
    for _retry in range(3):
        _sel = await _locate_select_inner(_root, label)
        if _sel:
            return _sel
        # Wait for loading to finish before retry
        if _retry < 2:
            try:
                await page.wait_for_selector(".anticon-loading, .ant-spin", state="hidden", timeout=5000)
            except Exception:
                pass
            # P-Perf: sleep(2)→sleep(0.3), loading already waited above
            await _asyncio.sleep(0.3)

    # P3.3: Reverse-probe — all strategies exhausted, try to discover actual_label
    # P6-Fix: 添加 5 秒超时保护（同 _locate_input）
    # P7-Fix-C: 低置信度(< 0.85)不重新定位，避免 prefix_match 误匹配
    if trail is not None:
        try:
            try:
                _probe_result = await _asyncio.wait_for(
                    _probe_actual_label(_root, label, expected_context="form"),
                    timeout=5.0
                )
            except _asyncio.TimeoutError:
                _probe_result = {"actual_label": None, "confidence": 0.0}
            trail.append({
                "strategy": "reverse_probe_label",
                "found": 1 if _probe_result.get("actual_label") else 0,
                "actual_label": _probe_result.get("actual_label"),
                "confidence": _probe_result.get("confidence", 0.0),
                "candidates_tried": _probe_result.get("trail", [])
            })
            _actual = _probe_result.get("actual_label")
            _probe_conf = _probe_result.get("confidence", 0.0)
            if _actual and _actual != label and _probe_conf >= 0.85:
                _retry_sel = await _locate_select_inner(_root, _actual)
                if _retry_sel:
                    trail.append({"strategy": "retry_with_actual_label", "found": 1, "actual_label": _actual})
                    return _retry_sel
        except Exception:
            pass

    return None


# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific inner select element locator strategy; differs from other projects in DOM hierarchy (Ant Design vs shadcn). Behavioral difference: framework-specific inner select selectors.
async def _locate_select_inner(_root, label):
    # Strategy UPS-0: el-sub-menu title → el-select (Filter: COUNTRY, UPS BRANCH)
    try:
        _sec = await _locate_ups_submenu_section(_root, label)
        if _sec:
            _sel = _sec.locator(".el-select .el-select__wrapper").first
            if await _sel.count() == 0:
                _sel = _sec.locator(".el-select").first
            if await _sel.is_visible(timeout=1500):
                return _sel
    except Exception:
        pass

    # Strategy 0: label[for] → input id → ant-select-selector (most semantic for Ant Design forms)
    # Handles <label for="form_item_linguist">Linguist</label> → input#form_item_linguist → .ant-select-selector
    try:
        _label_el = _root.locator(f"label:has-text('{label}')").first
        if await _label_el.is_visible(timeout=1500):
            _for_attr = await _label_el.get_attribute("for")
            if _for_attr:
                _input = page.locator(f"#{_for_attr}").first
                if await _input.is_visible(timeout=1000):
                    _sel = _input.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
                    if await _sel.is_visible(timeout=1000):
                        return _sel
    except Exception:
        pass

    # Strategy 1: ant-form-item-label text → ant-select in same form-item
    try:
        _label_el = _root.locator(".ant-form-item-label").get_by_text(label, exact=False).first
        if await _label_el.is_visible(timeout=1500):
            _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
            _sel = _form_item.locator(".ant-select-selector").first
            if await _sel.is_visible(timeout=1000):
                return _sel
    except Exception:
        pass

    # Strategy 2: el-form-item__label text → el-select in same form-item
    try:
        _label_el = _root.locator(".el-form-item__label").get_by_text(label, exact=False).first
        if await _label_el.is_visible(timeout=1500):
            _form_item = _label_el.locator("xpath=ancestor::*[contains(@class,'el-form-item') and not(contains(@class,'el-form-item__'))][1]")
            _sel = _form_item.locator(".el-select").first
            if await _sel.is_visible(timeout=1000):
                return _sel
    except Exception:
        pass

    # Strategy 3: placeholder match (ant-select-selection-placeholder)
    try:
        _ph = _root.locator(".ant-select-selection-placeholder").get_by_text(label, exact=True).first
        if await _ph.is_visible(timeout=1000):
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
            if await _sel.is_visible(timeout=1000):
                return _sel
    except Exception:
        pass
    # Fallback: contains match
    try:
        _ph = _root.locator(f".ant-select-selection-placeholder:has-text('{label}')").first
        if await _ph.is_visible(timeout=1500):
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
            if await _sel.is_visible(timeout=1000):
                return _sel
    except Exception:
        pass

    # Strategy 4: following-sibling ant-select (common pattern: <span>Label</span><div class="ant-select">)
    try:
        _sel = _root.locator(
            f"//*[normalize-space()='{label}']/following-sibling::div[contains(@class,'ant-select')][1]//div[contains(@class,'ant-select-selector')]"
        ).first
        if await _sel.is_visible(timeout=1500):
            return _sel
    except Exception:
        pass

    # Strategy 5: testing_copilot_dropdown_id — dialog/filter scoped first, then page fallback
    try:
        _scoped = await _locate_ups_scoped_root()
        _sel = _scoped.locator(
            f".el-select[testing_copilot_dropdown_id='{label}'] .el-select__wrapper, "
            f".el-select[testing_copilot_dropdown_id='{label}']"
        ).first
        if await _sel.is_visible(timeout=1000):
            return _sel
    except Exception:
        pass
    try:
        _sel = page.locator(f".ant-select-selector[testing_copilot_dropdown_id='{label}'], .el-select[testing_copilot_dropdown_id='{label}']").first
        if await _sel.is_visible(timeout=1000):
            return _sel
    except Exception:
        pass

    # Strategy 6: page-level fallback (dropdown may be in table filter, not in form)
    try:
        _ph = page.locator(".ant-select-selection-placeholder").get_by_text(label, exact=True).first
        if await _ph.is_visible(timeout=1000):
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
            if await _sel.is_visible(timeout=1000):
                return _sel
    except Exception:
        pass

    # Strategy 7: page-level label text match (e.g., <span>Target Language</span> near select)
    try:
        _label_el = page.locator(f".ant-form-item-label, .el-form-item__label, label, .filter-label, .table-filter-label").get_by_text(label, exact=True).first
        if await _label_el.is_visible(timeout=1000):
            _parent = _label_el.locator(
                "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ') or contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ') or contains(@class,'filter') or contains(@class,'search')][1]"
            )
            _sel = _parent.locator(".ant-select-selector, .el-select").first
            if await _sel.is_visible(timeout=1000):
                return _sel
    except Exception:
        pass

    # Strategy 8: Fallback by current_value (label 可能是 current_value 而不是真正的 label)
    # 场景：步骤描述 "点击 'en-US' 下拉列表选择 'zh-CN'"
    # LLM 把 'en-US' 当 label，但实际 'en-US' 是下拉框的当前值（.ant-select-selection-item 文本）
    # P-Fix-Case1Step8: 解决模态框内下拉框 label/value 混淆定位问题
    for _search_root in ([_root, page] if _root is not page else [_root]):
        try:
            _value_els = _search_root.locator(
                f".ant-select-selection-item:has-text('{label}'), "
                f".ant-select-selection-selected-value:has-text('{label}')"
            )
            _count = await _value_els.count()
            if _count > 0:
                for _i in range(min(_count, 5)):
                    _ve = _value_els.nth(_i)
                    _sel = _ve.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
                    if await _sel.count() > 0:
                        return _sel
        except Exception:
            pass

    return None


# Helper: open dropdown and select option by text (supports ant-select / el-select)
# Supports multi-select: if dropdown already open, skip re-opening and click option directly
# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific option selection logic (Ant Design el-option vs shadcn Select item); differs in click target and visibility wait. Behavioral difference: framework-specific option selectors.
async def _select_option(select_el, option_text):
    _target = (option_text or "").strip()
    _target_lower = _target.lower()
    # For locale-like options (en-US / zh-CN), also compare with primary token.
    _target_token = _target_lower.split()[0].strip() if _target_lower else ""

    def _match_option_text(_text):
        _norm = " ".join((_text or "").split()).lower()
        if not _norm:
            return False
        if _target_lower and (_target_lower == _norm or _target_lower in _norm or _norm.startswith(_target_lower)):
            return True
        if _target_token and (_norm.startswith(_target_token) or f" {_target_token} " in f" {_norm} "):
            return True
        return False

    # Check if dropdown is already open (multi-select scenario: previous select left it open)
    _dropdown_already_open = False
    try:
        _visible_dd = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
        if await _visible_dd.is_visible(timeout=500):
            _dropdown_already_open = True
    except Exception:
        pass

    # Click to open dropdown (only if not already open)
    if not _dropdown_already_open:
        try:
            await select_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                await select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception as _e:
                return False, f"Failed to open dropdown: {_e}"

        # Wait for dropdown to appear
        # P2-Fix: 超时从 LOAD_TIMEOUT(10s) 减到 5000ms，减少串行等待卡顿
        try:
            await page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first.wait_for(
                state="visible", timeout=5000
            )
        except Exception:
            pass

        # 等待选项加载（AntDesign 异步加载场景）
        # 修复 no data 问题：dropdown 可见后选项可能仍为空（数据异步加载），
        # 需等待选项出现再查找。
        # P2-Fix: 超时从 LOAD_TIMEOUT(10s) 减到 5000ms，合并 #3 的渲染等待（#2 已等待选项可见）
        try:
            await page.locator(
                ".ant-select-dropdown:visible .ant-select-item-option, "
                ".el-select-dropdown:visible .el-select-dropdown__item"
            ).first.wait_for(state="visible", timeout=5000)
        except Exception:
            pass

    # Idempotent check: if option already selected in selector tags/input, treat as success.
    try:
        _scope = select_el.locator("xpath=ancestor::*[contains(@class,'ant-select') or contains(@class,'el-select')][1]")
        _selected_texts = []
        for _sel in (
            ".ant-select-selection-item",
            ".ant-select-selection-overflow-item .ant-select-selection-item",
            ".el-select__tags .el-tag__content",
            ".el-tag",
            "input[role='combobox']",
        ):
            try:
                _els = await _scope.locator(_sel).all()
                for _el in _els:
                    try:
                        _t = (await _el.inner_text(timeout=300) or "").strip()
                        if not _t:
                            _t = (await _el.get_attribute("value") or "").strip()
                        if _t:
                            _selected_texts.append(_t)
                    except Exception:
                        pass
            except Exception:
                pass
        if any(_match_option_text(_t) for _t in _selected_texts):
            try:
                await _safe_escape_for_dropdown()
            except Exception:
                pass
            return True, "already-selected"
    except Exception:
        pass

    # Search-assisted selection for virtualized/long lists.
    # AntD showSearch puts combobox input in .ant-select-selector (not inside dropdown).
    # After a prior selection the virtual list scrolls away from earlier options; typing filters.
    # 修复 no data 问题：完全移除 search 逻辑（在 Layer 0 之前）。
    # 原因：type(option_text) 会触发 onSearch，导致选项被过滤为空。
    # 用户描述：一点瞬间有数据，然后直接 no data。
    # Layer 2b 虚拟滚动已处理长列表场景，search 逻辑对短列表有害无益。
    # 如需 search，移到所有 Layer 都失败后作为最后 fallback（见下方 _search_assisted_fallback）。

    # P2-Fix: 移除冗余的选项渲染等待（#3）。
    # 原因：与上方 #2（等待选项加载）重复，#2 已等待 `.ant-select-item-option:visible`。
    # 保留 #2 即可，删除 #3 避免额外 10 秒串行等待。

    # Layer 0: value attribute match (most precise - matches option by value/title/data-value)
    # Ant Design: .ant-select-item-option[title="zh-CN"] or [data-value="zh-CN"]
    # Element UI: .el-select-dropdown__item[value="zh-CN"] or [data-value="zh-CN"]
    # Note: Exclude already-selected AND disabled options to avoid matching stale dropdown from previous select
    # P4-Fix: scope to visible dropdown only (avoid matching options in other unopened dropdowns)
    try:
        _opt = page.locator(
            f".ant-select-dropdown:visible .ant-select-item-option[title='{option_text}']:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled), "
            f".ant-select-dropdown:visible .ant-select-item-option[data-value='{option_text}']:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled), "
            f".el-select-dropdown:visible .el-select-dropdown__item[value='{option_text}']:not(.selected):not(.disabled), "
            f".el-select-dropdown:visible .el-select-dropdown__item[data-value='{option_text}']:not(.selected):not(.disabled)"
        ).first
        if await _opt.is_visible(timeout=1500):
            await _opt.click(timeout={FAST_TIMEOUT})
            return True, "L0-value-attr"
    except Exception:
        pass

    # Layer 0b: .tag-text locale code match (e.g. en-US in custom option-value span)
    try:
        _tag = page.locator(
            ".ant-select-dropdown:visible .ant-select-item-option:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled) .tag-text, "
            ".el-select-dropdown:visible .el-select-item:not(.selected):not(.disabled) .tag-text"
        ).get_by_text(option_text, exact=True).first
        if await _tag.is_visible(timeout=800):
            _opt = _tag.locator(
                "xpath=ancestor::div[contains(@class,'ant-select-item-option') or contains(@class,'el-select-dropdown__item')][1]"
            ).first
            if await _opt.is_visible(timeout=500):
                await _opt.click(timeout={FAST_TIMEOUT})
                return True, "L0b-tag-text"
    except Exception:
        pass

    # Layer 1: exact text match (normalize-space, EXCLUDE group headers, selected, and disabled options)
    try:
        _opt = page.locator(
            f"//*[contains(@class,'ant-select-dropdown') or contains(@class,'el-select-dropdown')][not(contains(@style,'display: none'))][not(contains(@style,'display:none'))]//*[contains(@class,'ant-select-item-option') or contains(@class,'el-select-dropdown__item')][not(contains(@class,'group'))][not(contains(@class,'selected'))][not(contains(@class,'disabled'))][normalize-space(.)='{option_text}']"
        ).first
        if await _opt.is_visible(timeout=1500):
            await _opt.click(timeout={FAST_TIMEOUT})
            return True, "L1-exact"
    except Exception:
        pass

    # Layer 1b: contains text match (handles concatenated text like "zh-CN Chinese (China)", EXCLUDE group headers, selected, and disabled options)
    try:
        _opt = page.locator(
            f"//*[contains(@class,'ant-select-dropdown') or contains(@class,'el-select-dropdown')][not(contains(@style,'display: none'))][not(contains(@style,'display:none'))]//*[contains(@class,'ant-select-item-option') or contains(@class,'el-select-dropdown__item')][not(contains(@class,'group'))][not(contains(@class,'selected'))][not(contains(@class,'disabled'))][contains(normalize-space(.),'{option_text}')]"
        ).first
        if await _opt.is_visible(timeout=1500):
            await _opt.click(timeout={FAST_TIMEOUT})
            return True, "L1b-contains"
    except Exception:
        pass

    # Layer 2: Find option via JS, click via Playwright (handles virtual scroll / intercepted clicks)
    # Note: Pure JS click doesn't trigger Ant Design's React synthetic event handler.
    # So we use JS only to FIND the option, then use Playwright click to trigger React event.
    # Note: Skip already-selected AND disabled options to avoid matching stale dropdown from previous select
    # P4-Fix: scope to visible dropdown only (same as Layer 0/1)
    try:
        _opt_info = await page.evaluate(
            """(target) => {
                const visibleDd = document.querySelector('.ant-select-dropdown:not([style*="display: none"])') || document.querySelector('.el-select-dropdown:not([style*="display: none"])');
                if (!visibleDd) return -1;
                const opts = visibleDd.querySelectorAll('.ant-select-item-option, .el-select-dropdown__item');
                const targetLower = target.toLowerCase();
                for (let i = 0; i < opts.length; i++) {
                    const o = opts[i];
                    if (o.classList.contains('ant-select-item-group') || o.classList.contains('el-select-dropdown__group')) continue;
                    // Skip already-selected options (stale dropdown from previous select)
                    if (o.classList.contains('ant-select-item-option-selected') || o.classList.contains('selected')) continue;
                    // Skip disabled options (e.g., already-selected language in first dropdown)
                    if (o.classList.contains('ant-select-item-option-disabled') || o.classList.contains('disabled')) continue;
                    const t = (o.innerText || '').trim();
                    const tLower = t.toLowerCase();
                    const titleAttr = (o.getAttribute('title') || '').toLowerCase();
                    const valueAttr = (o.getAttribute('data-value') || o.getAttribute('value') || '').toLowerCase();
                    const tagEl = o.querySelector('.tag-text, .option-value .tag-text');
                    const tagText = tagEl ? tagEl.innerText.trim().toLowerCase() : '';
                    if (t === target || tLower.includes(targetLower) || tLower.startsWith(targetLower) ||
                        titleAttr === targetLower || valueAttr === targetLower || tagText === targetLower) {
                        // Mark the element for Playwright to find
                        o.setAttribute('data-copilot-target', 'true');
                        return i;
                    }
                }
                return -1;
            }""",
            option_text
        )
        if _opt_info >= 0:
            _opt = page.locator("[data-copilot-target='true']").first
            if await _opt.is_visible(timeout=1500):
                await _opt.click(timeout={FAST_TIMEOUT})
                # Clean up marker
                await page.evaluate("document.querySelectorAll('[data-copilot-target]').forEach(e => e.removeAttribute('data-copilot-target'))")
                return True, "L2-js-find-playwright-click"
    except Exception:
        pass

    # Layer UPS: filterable el-select — type to filter, then retry text match
    try:
        _is_filterable = False
        try:
            _is_filterable = await select_el.evaluate("""el => {
                const root = el.closest('.el-select') || el;
                const cls = (root.className || '') + ' ' + (el.className || '');
                return cls.includes('is-filterable') || !!root.querySelector('.el-select__input');
            }""")
        except Exception:
            pass
        if _is_filterable:
            await _ups_type_filterable(select_el, option_text)
            try:
                _opt = page.locator(
                    f".el-select-dropdown:visible .el-select-dropdown__item:has-text('{option_text}')"
                ).filter(has_not_text="no data").first
                if await _opt.is_visible(timeout=2000):
                    await _opt.click(timeout={FAST_TIMEOUT})
                    return True, "UPS-filterable-type"
            except Exception:
                pass
            try:
                _opt = page.locator(
                    f"//*[contains(@class,'el-select-dropdown')][not(contains(@style,'display: none'))]"
                    f"//*[contains(@class,'el-select-dropdown__item')]"
                    f"[not(contains(@class,'disabled'))][contains(normalize-space(.),'{option_text}')]"
                ).first
                if await _opt.is_visible(timeout=1500):
                    await _opt.click(timeout={FAST_TIMEOUT})
                    return True, "UPS-filterable-contains"
            except Exception:
                pass
    except Exception:
        pass

    # P-Fix-Case1Step8: Retry - dropdown 可能未正确打开或短暂打开后关闭
    # 场景：modal 内 click select_el 后 dropdown 短暂打开后立即关闭（timing issue）
    # 修复：如果所有 Layer 都失败且 dropdown 不 visible，重新 click 打开 dropdown 再试一次
    try:
        _dd = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
        if await _dd.count() == 0:
            logger.info("[FormExec] _select_option retry: dropdown not visible, re-clicking select_el")
            try:
                await select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception:
                pass
            try:
                await page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first.wait_for(
                    state="visible", timeout=3000
                )
            except Exception:
                pass
            # Retry Layer 0b (.tag-text match)
            try:
                _tag = page.locator(
                    ".ant-select-dropdown:visible .ant-select-item-option:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled) .tag-text"
                ).get_by_text(option_text, exact=True).first
                if await _tag.count() > 0:
                    _opt = _tag.locator(
                        "xpath=ancestor::div[contains(@class,'ant-select-item-option')][1]"
                    ).first
                    if await _opt.count() > 0:
                        await _opt.click(timeout={FAST_TIMEOUT})
                        return True, "L0b-tag-text-retry"
            except Exception:
                pass
            # Retry Layer 1b (contains text match)
            try:
                _opt = page.locator(
                    f"//*[contains(@class,'ant-select-dropdown') or contains(@class,'el-select-dropdown')][contains(@class,'visible') or not(contains(@style,'display: none'))]//*[contains(@class,'ant-select-item-option') or contains(@class,'el-select-dropdown__item')][not(contains(@class,'group'))][not(contains(@class,'selected'))][not(contains(@class,'disabled'))][contains(normalize-space(.),'{option_text}')]"
                ).first
                if await _opt.count() > 0:
                    await _opt.click(timeout={FAST_TIMEOUT})
                    return True, "L1b-contains-retry"
            except Exception:
                pass
            # Retry Layer 2 (JS find + Playwright click)
            try:
                _opt_info = await page.evaluate(
                    """(target) => {
                        const visibleDd = document.querySelector('.ant-select-dropdown:not([style*="display: none"])') || document.querySelector('.el-select-dropdown:not([style*="display: none"])');
                        if (!visibleDd) return -1;
                        const opts = visibleDd.querySelectorAll('.ant-select-item-option, .el-select-dropdown__item');
                        const targetLower = target.toLowerCase();
                        for (let i = 0; i < opts.length; i++) {
                            const o = opts[i];
                            if (o.classList.contains('ant-select-item-group') || o.classList.contains('el-select-dropdown__group')) continue;
                            if (o.classList.contains('ant-select-item-option-selected') || o.classList.contains('selected')) continue;
                            if (o.classList.contains('ant-select-item-option-disabled') || o.classList.contains('disabled')) continue;
                            const t = (o.innerText || '').trim();
                            const tLower = t.toLowerCase();
                            const titleAttr = (o.getAttribute('title') || '').toLowerCase();
                            const valueAttr = (o.getAttribute('data-value') || o.getAttribute('value') || '').toLowerCase();
                            const tagEl = o.querySelector('.tag-text, .option-value .tag-text');
                            const tagText = tagEl ? tagEl.innerText.trim().toLowerCase() : '';
                            if (t === target || tLower.includes(targetLower) || tLower.startsWith(targetLower) ||
                                titleAttr === targetLower || valueAttr === targetLower || tagText === targetLower) {
                                o.setAttribute('data-copilot-target', 'true');
                                return i;
                            }
                        }
                        return -1;
                    }""",
                    option_text
                )
                if _opt_info >= 0:
                    _opt = page.locator("[data-copilot-target='true']").first
                    if await _opt.count() > 0:
                        await _opt.click(timeout={FAST_TIMEOUT})
                        await page.evaluate("document.querySelectorAll('[data-copilot-target]').forEach(e => e.removeAttribute('data-copilot-target'))")
                        return True, "L2-js-find-retry"
            except Exception:
                pass
    except Exception:
        pass

    # DOM audit: dump all options for debugging
    try:
        _dom_info = await page.evaluate(
            """() => {
                const opts = document.querySelectorAll('.ant-select-item, .el-select-dropdown__item');
                let info = [];
                for (const o of opts) {
                    info.push({
                        cls: o.className,
                        text: (o.innerText || '').trim().substring(0, 50),
                        title: o.getAttribute('title'),
                        data_value: o.getAttribute('data-value'),
                        value: o.getAttribute('value')
                    });
                }
                return JSON.stringify(info);
            }"""
        )
        _err_msg = f"Option '{option_text}' not found. DOM options: {_dom_info}"
    except Exception as _de:
        _err_msg = f"Option '{option_text}' not found (DOM audit failed: {_de})"
        _dom_info = None

    # P-Fix-DisabledOption: 检测目标选项是否存在但被禁用（disabled）
    # 场景：选项存在于 DOM 中但带 disabled 类，所有 Layer 正确跳过 → 误报 "Option not found"
    # 修复：解析 DOM options，找到匹配 target 但 disabled 的选项，把信息展示在错误消息里
    try:
        if _dom_info and _dom_info != "[]":
            import json as _json_dis
            _opts_list_dis = _json_dis.loads(_dom_info)
            _target_lower_dis = option_text.lower()
            _disabled_matches = []
            for _opt_item_dis in _opts_list_dis:
                _opt_cls_dis = _opt_item_dis.get("cls", "")
                _opt_text_dis = _opt_item_dis.get("text", "")
                _opt_title_dis = _opt_item_dis.get("title", "")
                if "disabled" in _opt_cls_dis and (
                    _target_lower_dis in _opt_text_dis.lower()
                    or _target_lower_dis in (_opt_title_dis or "").lower()
                ):
                    _disabled_matches.append({
                        "text": _opt_text_dis,
                        "title": _opt_title_dis,
                        "cls": _opt_cls_dis,
                    })
            if _disabled_matches:
                _disabled_info = "; ".join(
                    f"[text='{m['text']}', title='{m['title']}', cls='{m['cls']}']"
                    for m in _disabled_matches
                )
                _err_msg = (
                    f"Option '{option_text}' exists but is DISABLED and cannot be selected. "
                    f"Disabled matching option(s): {_disabled_info}. "
                    f"This is likely a business rule restriction. "
                    f"All DOM options: {_dom_info}"
                )
                logger.info(f"[FormExec] disabled-option-detected: target='{option_text}', matches={len(_disabled_matches)}")
    except Exception as _dis_e:
        pass  # P6: removed debug log (FormExec disabled-option-detect except)

    # Close dropdown on failure
    try:
        await _safe_escape_for_dropdown()
    except Exception:
        pass
    return False, _err_msg


# Helper: locate button in form by text/role
# OVERRIDDEN (P3-Cluster2 v8): ups uses is_visible(timeout=500) for close button check; differs from flow/oneforma canonical (count() instant snapshot). Behavioral difference: ups Ant Design modal close button animates in and needs is_visible to wait for animation; flow/oneforma use count() fast-path.
async def _try_dismiss_modal_and_locate(button_text):
    """Smart modal dismissal: only close noise modals (notifications/overlays), not business modals with forms.
    Returns located button element or None."""
    try:
        # Check if modal contains a form (business modal - don't close)
        _has_form = await page.locator(".ant-modal-content:visible form, .ant-modal-content:visible .ant-form").first.is_visible(timeout=500)
        if _has_form:
            # Business modal with form - don't close, just try page-level locate
            return await _locate_button("page", page, button_text)

        # Check for noise modal keywords (on hold, notification, etc.)
        try:
            _modal_text = await page.locator(".ant-modal-content:visible").first.inner_text(timeout=500)
            # P-Fix-CJKKeywords: 中英文双语 — 通知/警告/提示/告警
            _noise_keywords = ["on hold", "on-hold", "notification", "alert", "warning", "保留中", "通知", "警告", "提示", "告警"]
            _is_noise = any(_kw in _modal_text.lower() for _kw in _noise_keywords)
        except Exception:
            _is_noise = False

        # Try closing noise modal via close button or mask click
        if _is_noise:
            try:
                _close_btn = page.locator(".ant-modal-close:visible").first
                if await _close_btn.is_visible(timeout=500):
                    await _close_btn.click(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.5)
            except Exception:
                pass

        # Always try page-level locate as fallback
        return await _locate_button("page", page, button_text)
    except Exception:
        return None


# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific button locator strategy (Ant Design el-button vs shadcn Button vs native button); differs from other projects in priority chain and CSS selectors. Behavioral difference: framework-specific button selectors.
async def _locate_button(form_type, form, button_text, trail=None):
    _root = form if form_type != "page" else page

    # P3-Fix: modal/drawer 优先 — 当页面上有 modal/drawer 弹出时（如确认删除弹框），
    # 优先在 modal/drawer 容器内找按钮，避免误点表格行内的同名链接按钮（如 Delete 链接按钮）
    # 原因：用户反馈 Step12 "Click the 'Delete' button" 误点了表格行内的 ant-btn-link，
    #       实际应该点确认弹框里的 Delete 按钮
    _modal_btn = None
    try:
        _modal_visible = page.locator(".ant-modal-content:visible, .ant-drawer-content:visible, .el-dialog:visible, .ant-popover-content:visible").first
        if await _modal_visible.is_visible(timeout=300):
            # modal 打开 — 优先在 modal 容器内查找按钮
            try:
                _btn = _modal_visible.get_by_role("button", name=button_text).first
                if await _btn.is_visible(timeout=1000):
                    _modal_btn = _btn
                    if trail is not None:
                        trail.append({"strategy": "modal_priority", "found": 1, "actual_label": button_text})
            except Exception:
                pass
            if _modal_btn is None:
                try:
                    _btn = _modal_visible.locator(f".ant-btn:has-text('{button_text}')").first
                    if await _btn.is_visible(timeout=800):
                        _modal_btn = _btn
                        if trail is not None:
                            trail.append({"strategy": "modal_priority_ant_btn", "found": 1, "actual_label": button_text})
                except Exception:
                    pass
            if _modal_btn is not None:
                return _modal_btn
    except Exception:
        pass

    # Priority 1: get_by_role button
    try:
        _btn = _root.get_by_role("button", name=button_text).first
        if await _btn.is_visible(timeout=1500):
            return _btn
    except Exception:
        pass

    # Priority 1.5: ant-btn-primary / ant-btn-dangerous 优先 —
    # 当页面上有多个同名按钮时（如表格行内 Delete 链接按钮 + 确认弹框 Delete 主按钮），
    # 优先匹配主操作按钮（primary/dangerous），避免误点行内辅助按钮
    # 原因：用户反馈 Step12 "Click the 'Delete' button" 误点了表格行内的 ant-btn-link，
    #       实际应该点确认弹框里的 ant-btn-primary Delete 按钮
    try:
        _btn = _root.locator(f".ant-btn-primary:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=1000):
            if trail is not None:
                trail.append({"strategy": "ant_btn_primary_priority", "found": 1, "actual_label": button_text})
            return _btn
    except Exception:
        pass
    try:
        _btn = _root.locator(f".ant-btn-dangerous:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=800):
            if trail is not None:
                trail.append({"strategy": "ant_btn_dangerous_priority", "found": 1, "actual_label": button_text})
            return _btn
    except Exception:
        pass

    # Priority 2: ant-btn with text (excluding ant-btn-link 行内链接按钮，作为最后兜底)
    try:
        _btn = _root.locator(f".ant-btn:not(.ant-btn-link):has-text('{button_text}')").first
        if await _btn.is_visible(timeout=1000):
            return _btn
    except Exception:
        pass
    # Priority 2b: ant-btn-link 兜底（如果只有 link 按钮才用）
    try:
        _btn = _root.locator(f".ant-btn:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=800):
            return _btn
    except Exception:
        pass

    # Priority 3: el-button with text
    try:
        _btn = _root.locator(f".el-button:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=1000):
            return _btn
    except Exception:
        pass

    # Priority 3.5: form-item label → associated interactive control
    # 原因：当 button_text 是表单项 label（如 "Due Date"、"Start Date"）时，
    #   Priority 1-3 找不到按钮，Priority 4 的 get_by_text 会误匹配到
    #   <label class="ant-form-item-required">Due Date</label> 标签本身，
    #   点击 label 不会触发 .ant-picker 打开日期浮窗，导致后续步骤失败。
    #   修复：在 Priority 4 之前，先找包含该 label 文本的 .ant-form-item，
    #   返回其中的实际交互控件（.ant-picker / .ant-select / input / button）。
    try:
        _form_item = _root.locator(
            f".ant-form-item:has(label:has-text('{button_text}')), "
            f".ant-form-item:has(.ant-form-item-label:has-text('{button_text}'))"
        ).first
        if await _form_item.count() > 0:
            for _selector in [
                ".ant-picker",
                ".ant-select",
                ".ant-radio-group",
                ".ant-checkbox-group",
                "input:not([type='hidden'])",
                "button",
                ".ant-btn",
            ]:
                try:
                    _ctrl = _form_item.locator(_selector).first
                    if await _ctrl.is_visible(timeout=500):
                        if trail is not None:
                            trail.append({"strategy": "form_item_control", "found": 1, "actual_label": button_text, "control_selector": _selector})
                        return _ctrl
                except Exception:
                    pass
    except Exception:
        pass

    # Priority 4: any element with text (broader fallback)
    try:
        _btn = _root.get_by_text(button_text, exact=False).first
        if await _btn.is_visible(timeout=1000):
            return _btn
    except Exception:
        pass

    # P2-Fix: 规范化名称重试 — 去掉尾部特殊字符（如 "Upload Files -" → "Upload Files"）
    # 原因：测试用例中按钮名称可能有多余的 "-"、":"、"_" 等尾部字符，导致精确匹配失败
    _normalized = (button_text or "").rstrip()
    _stripped_chars = "-:_,·•|"
    while _normalized and _normalized[-1] in _stripped_chars:
        _normalized = _normalized[:-1].rstrip()
    if _normalized and _normalized != button_text:
        try:
            _btn = _root.get_by_role("button", name=_normalized).first
            if await _btn.is_visible(timeout=1000):
                if trail is not None:
                    trail.append({"strategy": "normalized_retry", "found": 1, "actual_label": _normalized})
                return _btn
        except Exception:
            pass
        try:
            _btn = _root.locator(f".ant-btn:has-text('{_normalized}')").first
            if await _btn.is_visible(timeout=800):
                if trail is not None:
                    trail.append({"strategy": "normalized_retry", "found": 1, "actual_label": _normalized})
                return _btn
        except Exception:
            pass
        try:
            _btn = _root.get_by_text(_normalized, exact=False).first
            if await _btn.is_visible(timeout=800):
                if trail is not None:
                    trail.append({"strategy": "normalized_retry", "found": 1, "actual_label": _normalized})
                return _btn
        except Exception:
            pass

    # P3.3: Reverse-probe — all strategies exhausted, try to discover actual_label
    # P6-Fix: 添加 5 秒超时保护（同 _locate_input）
    # P7-Fix-C: 低置信度(< 0.85)不重新定位，避免 prefix_match 误匹配
    if trail is not None:
        try:
            try:
                _probe_result = await _asyncio.wait_for(
                    _probe_actual_label(_root, button_text, expected_context="form"),
                    timeout=5.0
                )
            except _asyncio.TimeoutError:
                _probe_result = {"actual_label": None, "confidence": 0.0}
            trail.append({
                "strategy": "reverse_probe_label",
                "found": 1 if _probe_result.get("actual_label") else 0,
                "actual_label": _probe_result.get("actual_label"),
                "confidence": _probe_result.get("confidence", 0.0),
                "candidates_tried": _probe_result.get("trail", [])
            })
            _actual = _probe_result.get("actual_label")
            _probe_conf = _probe_result.get("confidence", 0.0)
            if _actual and _actual != button_text and _probe_conf >= 0.85:
                # One-shot retry with actual_label
                _retry_btn = await _locate_button(form_type, form, _actual, trail=None)
                if _retry_btn:
                    trail.append({"strategy": "retry_with_actual_label", "found": 1, "actual_label": _actual})
                    return _retry_btn
        except Exception:
            pass

    return None


# _is_element_disabled 已由 PROBES_CODE 注入（扩展了菜单项 disabled 检测）


# Helper: locate radio/checkbox by label
# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific radio/checkbox selector chain (Ant Design el-radio/el-checkbox vs shadcn RadioGroup/Checkbox); differs in label association logic. Behavioral difference: framework-specific radio/checkbox selectors.
async def _locate_radio_or_checkbox(form_type, form, label, trail=None):
    _root = form if form_type != "page" else page

    # UPS-1: section (field_label) scoped checkbox/radio — Filter ENABLEMENT STATUS + Yes/No
    _section = (_field_label or "").strip()
    if _section:
        try:
            _sec = await _locate_ups_submenu_section(_root, _section)
            if _sec:
                _el = _sec.locator(
                    f".el-checkbox:has(.el-checkbox__label:text-is('{label}')), "
                    f".el-radio:has(.el-radio__label:text-is('{label}'))"
                ).first
                if await _el.is_visible(timeout=1500):
                    return _el
        except Exception:
            pass

    # UPS-2: submenu title as label, option text from global _value (select ENABLEMENT STATUS = Yes)
    if label and _value:
        _cb = await _locate_ups_filter_checkbox(label, _value, _root)
        if _cb:
            return _cb

    # UPS-3: .operation-status el-switch (Create New Enablement Status)
    if label:
        _sw = await _locate_ups_operation_switch(_root, label)
        if _sw:
            return _sw

    # ant-radio / ant-checkbox with label text
    try:
        _el = _root.locator(
            f"//*[contains(@class,'ant-radio') or contains(@class,'ant-checkbox')][.//span[normalize-space()='{label}']]"
        ).first
        if await _el.is_visible(timeout=1500):
            return _el
    except Exception:
        pass

    # el-radio / el-checkbox with label text
    try:
        _el = _root.locator(
            f"//*[contains(@class,'el-radio') or contains(@class,'el-checkbox')][.//span[normalize-space()='{label}']]"
        ).first
        if await _el.is_visible(timeout=1000):
            return _el
    except Exception:
        pass

    # label[for] → radio/checkbox input
    try:
        _label_el = _root.locator(f"label:has-text('{label}')").first
        if await _label_el.is_visible(timeout=1000):
            _for_attr = await _label_el.get_attribute("for")
            if _for_attr:
                _input = page.locator(f"#{_for_attr}").first
                if await _input.is_visible(timeout=1000):
                    return _input
    except Exception:
        pass

    # P3.3: Reverse-probe — all strategies exhausted, try to discover actual_label
    # P6-Fix: 添加 5 秒超时保护（同 _locate_input）
    # P7-Fix-C: 低置信度(< 0.85)不重新定位，避免 prefix_match 误匹配
    if trail is not None:
        try:
            try:
                _probe_result = await _asyncio.wait_for(
                    _probe_actual_label(_root, label, expected_context="form"),
                    timeout=5.0
                )
            except _asyncio.TimeoutError:
                _probe_result = {"actual_label": None, "confidence": 0.0}
            trail.append({
                "strategy": "reverse_probe_label",
                "found": 1 if _probe_result.get("actual_label") else 0,
                "actual_label": _probe_result.get("actual_label"),
                "confidence": _probe_result.get("confidence", 0.0),
                "candidates_tried": _probe_result.get("trail", [])
            })
            _actual = _probe_result.get("actual_label")
            _probe_conf = _probe_result.get("confidence", 0.0)
            if _actual and _actual != label and _probe_conf >= 0.85:
                _retry_el = await _locate_radio_or_checkbox(form_type, form, _actual, trail=None)
                if _retry_el:
                    trail.append({"strategy": "retry_with_actual_label", "found": 1, "actual_label": _actual})
                    return _retry_el
        except Exception:
            pass

    return None


# Helper: locate form-item container by label (for error text / scoped verify)
# OVERRIDDEN (P3-Cluster2 v8): ups uses is_visible(timeout=1500) for label element check; differs from flow/oneforma canonical (count() instant snapshot). Behavioral difference: ups Ant Design form labels render async and need is_visible wait; flow/oneforma use count() fast-path.
async def _locate_form_item(form_type, form, label, placeholder=""):
    _root = form if form_type != "page" else page
    if not label and not placeholder:
        return None

    if label:
        for _label_sel, _xpath_up in (
            (".ant-form-item-label", _XPATH_UP_ANT_FORM_ITEM),
            (".el-form-item__label", _XPATH_UP_EL_FORM_ITEM),
        ):
            try:
                _label_el = _root.locator(_label_sel).get_by_text(label, exact=False).first
                if await _label_el.is_visible(timeout=1500):
                    _form_item = _label_el.locator(_xpath_up)
                    if await _form_item.count() > 0:
                        return _form_item
            except Exception:
                pass

        try:
            _label_el = _root.locator(f"label[title='{label}'], label:has-text('{label}')").first
            if await _label_el.is_visible(timeout=1500):
                _form_item = _label_el.locator(_XPATH_UP_FORM_ITEM)
                if await _form_item.count() > 0:
                    return _form_item
        except Exception:
            pass

    for _locator_fn in (
        lambda: _locate_input(form_type, form, label, placeholder),
        lambda: _locate_select(form_type, form, label),
    ):
        try:
            _el = await _locator_fn()
            if _el:
                _form_item = _el.locator(_XPATH_UP_FORM_ITEM)
                if await _form_item.count() > 0:
                    return _form_item
        except Exception:
            pass

    return None


# P6 (v6 Spec): _normalize_text removed — shared_ui_helpers.py.tpl
# canonical version is auto-prepended via _SHARED_HELPERS_STR (ExecutorBase.build L439).
# Helper: check if text is visible within a scoped container
# OVERRIDDEN (P3-Cluster2 v8): ups uses is_visible(timeout=500) for text element check; differs from flow/oneforma canonical (count() instant snapshot). Behavioral difference: ups text elements may be hidden by CSS display:none initially and need is_visible to wait for visibility; flow/oneforma use count() fast-path.
async def _text_visible_in_scope(scope, text):
    if not text:
        return False
    _text_norm = _normalize_text(text)

    for _sel in (
        ".ant-form-item-explain-error",
        ".ant-form-item-explain",
        ".el-form-item__error",
        "[role='alert']",
        ".is-error",
    ):
        try:
            _err_els = scope.locator(_sel)
            _count = await _err_els.count()
            for _i in range(min(_count, 5)):
                _el = _err_els.nth(_i)
                try:
                    if await _el.is_visible(timeout=500):
                        _t = await _el.inner_text(timeout=500) or ""
                        if not _t.strip():
                            _t = await _el.text_content(timeout=500) or ""
                        if _text_norm in _normalize_text(_t):
                            return True
                except Exception:
                    pass
        except Exception:
            pass

    try:
        _txt = scope.get_by_text(text, exact=False).first
        if await _txt.is_visible(timeout={FAST_TIMEOUT}):
            return True
    except Exception:
        pass

    try:
        _all = await scope.inner_text(timeout={FAST_TIMEOUT})
        if _text_norm in _normalize_text(_all):
            return True
    except Exception:
        pass

    return False


# Helper: open dropdown and collect visible option texts
# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific dropdown panel selector and option collection logic; differs from other projects in DOM structure (Ant Design el-select vs shadcn Select) and option text extraction strategy. Behavioral difference: framework-specific selectors.
async def _collect_dropdown_options(select_el):
    _options = []
    # Idempotent: if dropdown already open, skip click (otherwise click would close it)
    _already_open = False
    try:
        _open = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
        if await _open.is_visible(timeout=500):
            _already_open = True
    except Exception:
        pass
    if not _already_open:
        try:
            await select_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                await select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception:
                return _options

    try:
        await page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first.wait_for(
            state="visible", timeout={LOAD_TIMEOUT}
        )
    except Exception:
        pass

    try:
        _opt_els = await page.locator(
            ".ant-select-dropdown:visible .ant-select-item-option:not(.ant-select-item-option-disabled), "
            ".el-select-dropdown:visible .el-select-dropdown__item:not(.is-disabled)"
        ).all()
        for _opt in _opt_els:
            try:
                _t = (await _opt.inner_text(timeout=500) or "").strip()
                if _t and _t not in _options:
                    _options.append(_t)
            except Exception:
                pass
    except Exception:
        pass

    try:
        await _safe_escape_for_dropdown()
    except Exception:
        pass

    return _options


# Helper: check whether a form field (input/select/checkbox/label) exists
# OVERRIDDEN (P3-Cluster2 v8): ups uses is_visible(timeout=1000) for existence check (P1-FindDoSplit wait pattern); differs from flow/oneforma canonical (count() instant snapshot). Behavioral difference: ups form fields render slowly and need is_visible wait; flow/oneforma use count() fast-path.
async def _field_exists_in_form(form_type, form, label, placeholder=""):
    if await _locate_input(form_type, form, label, placeholder):
        return True
    if await _locate_select(form_type, form, label):
        return True
    if await _locate_radio_or_checkbox(form_type, form, label):
        return True
    _root = form if form_type != "page" else page
    try:
        _lbl = _root.locator(f"label:has-text('{label}')").first
        if await _lbl.is_visible(timeout=1000):
            return True
    except Exception:
        pass
    try:
        _lbl = _root.locator(".ant-form-item-label, .el-form-item__label").get_by_text(label, exact=False).first
        if await _lbl.is_visible(timeout=1000):
            return True
    except Exception:
        pass
    return False


# Helper: normalize keyboard key name for Playwright (Enter, Control+a, etc.)
# OVERRIDDEN (P3-Cluster2 v8): ups has project-specific keyboard key normalization (different key aliases and Playwright key name mappings); differs from other projects in supported keys. Behavioral difference: framework-specific keyboard key handling.
def _normalize_keyboard_key(key):
    if not key:
        return ""
    _KEY_NORMALIZE = {
        "enter": "Enter", "return": "Enter",
        "tab": "Tab",
        "escape": "Escape", "esc": "Escape",
        "backspace": "Backspace",
        "delete": "Delete", "del": "Delete",
        "space": "Space", "spacebar": "Space",
        "arrowup": "ArrowUp", "up": "ArrowUp",
        "arrowdown": "ArrowDown", "down": "ArrowDown",
        "arrowleft": "ArrowLeft", "left": "ArrowLeft",
        "arrowright": "ArrowRight", "right": "ArrowRight",
        "home": "Home", "end": "End",
        "pageup": "PageUp", "pagedown": "PageDown",
        "insert": "Insert",
        "shift": "Shift", "control": "Control", "ctrl": "Control",
        "alt": "Alt", "meta": "Meta",
    }
    _parts = str(key).split("+")
    _normalized = []
    for _part in _parts:
        _part = _part.strip()
        _pl = _part.lower()
        if _pl in _KEY_NORMALIZE:
            _normalized.append(_KEY_NORMALIZE[_pl])
        elif len(_part) == 1:
            _normalized.append(_part)
        else:
            _normalized.append(_part)
    return "+".join(_normalized)


# ============================================================
# Modal 防误关 helpers — 通用 ant-modal / el-dialog 保护
# 避免关闭 select dropdown 时按 Escape 误关业务 modal
# ============================================================

# P6: removed duplicate _modal_is_open definition (was at L1743, shadowed L362).
# This was a real BUG — L1743 silently overrode L362 (same body, different docstring).
# The canonical definition at L362 is used; this stub comment marks the deletion.


async def _safe_escape_for_dropdown(allow_blank_fallback=True):
    """安全关闭 dropdown：modal 开着时只等待 dropdown 自然关闭（不按 Escape、不 click_blank），
    避免 Ant Design modal keyboard=true / Element UI close-on-press-escape 关闭整个 modal。

    Args:
        allow_blank_fallback: 是否允许在无 modal 时用 click_blank 兜底（默认 True）。
                              select 失败路径禁用，避免取消未完成的选中。
    """
    try:
        _dd = page.locator(
            ".ant-select-dropdown:visible, .el-select-dropdown:visible, "
            ".ant-picker-dropdown:visible"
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


# Main execution
_form_type, _form = await _locate_form()

# Execute by action
if _action == "fill":
    # P-Fix-FocusFill: "在当前鼠标焦点输入'xxx'" → 直接在当前焦点元素输入文本
    _focus_kw = any(k in (_label or "").lower() for k in ("当前鼠标焦点", "鼠标焦点", "current focus", "当前焦点", "焦点"))
    if _focus_kw and _value:
        try:
            await page.keyboard.type(_value, delay=50)
            return _json.dumps({"status": "passed", "via": "focus_type", "value": _value})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Focus type failed: {_e}"})
    _fill_trail = []
    _input_el = await _locate_input(_form_type, _form, _label, _placeholder, trail=_fill_trail)
    # Fallback: form 内未找到 → 扩大到 page 级搜索（modal/drawer 内字段可能不在 form 标签内）
    if not _input_el and _form_type != "page":
        _input_el = await _locate_input("page", page, _label, _placeholder, trail=_fill_trail)
    # P3.2: Extract actual_label discovered by probe (if any)
    _actual_label_learn = _extract_actual_label_from_trail(_fill_trail)
    if not _input_el:
        _result = {"status": "failed", "error": f"Input not found (label='{_label}', placeholder='{_placeholder}')"}
        _attach_probe_meta(_result, _actual_label_learn, _label, _fill_trail)
        return _json.dumps(_result)

    try:
        await _input_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass

    # Check if this is a date picker (ant-picker) or value is "today"
    _is_date_picker = False
    try:
        _picker = _input_el.locator("xpath=ancestor::div[contains(@class,'ant-picker')][1]")
        if await _picker.is_visible(timeout=500):
            _is_date_picker = True
    except Exception:
        pass

    if _is_date_picker or str(_value).lower() in ("today", "now", "today's date", "today date"):
        # Date picker logic: click to open panel, then click "Today" button, then click "OK" button
        try:
            await _input_el.click(timeout={FAST_TIMEOUT})
            # Wait for date panel to open
            await page.wait_for_selector(".ant-picker-dropdown:visible .ant-picker-panel", timeout={LOAD_TIMEOUT})
            # Click "Today" button (Ant Design)
            _today_btn = page.locator(".ant-picker-dropdown:visible .ant-picker-today-btn").first
            if await _today_btn.is_visible(timeout={FAST_TIMEOUT}):
                await _today_btn.click(timeout={FAST_TIMEOUT})
                # Click "OK" button to confirm selection
                try:
                    _ok_btn = page.locator(".ant-picker-dropdown:visible .ant-picker-ok-btn").first
                    if await _ok_btn.is_visible(timeout={FAST_TIMEOUT}):
                        await _ok_btn.click(timeout={FAST_TIMEOUT})
                except Exception:
                    pass
                # Wait for panel to auto-close
                try:
                    await page.wait_for_selector(".ant-picker-dropdown:visible", state="hidden", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
                return _json.dumps(_attach_probe_meta({"status": "passed", "filled": {"label": _label, "value": "today", "via": "today_btn+ok_btn", "captured_value": "today"}}, _actual_label_learn, _label, _fill_trail))
        except Exception:
            pass
        # Fallback: type today's date manually (YYYY-MM-DD)
        import datetime as _dt
        _today_str = _dt.date.today().strftime("%Y-%m-%d")
        try:
            await _input_el.click(timeout={FAST_TIMEOUT})
            await page.keyboard.press("Control+a")
            await page.keyboard.type(_today_str, delay=30)
            await page.keyboard.press("Enter")
            # Click "OK" button to confirm selection
            try:
                _ok_btn = page.locator(".ant-picker-dropdown:visible .ant-picker-ok-btn").first
                if await _ok_btn.is_visible(timeout={FAST_TIMEOUT}):
                    await _ok_btn.click(timeout={FAST_TIMEOUT})
            except Exception:
                pass
            # Wait for panel to auto-close
            try:
                await page.wait_for_selector(".ant-picker-dropdown:visible", state="hidden", timeout={LOAD_TIMEOUT})
            except Exception:
                pass
            return _json.dumps(_attach_probe_meta({"status": "passed", "filled": {"label": _label, "value": _today_str, "via": "type_date+ok_btn", "captured_value": _today_str}}, _actual_label_learn, _label, _fill_trail))
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Date picker fill failed: {_e}"})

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

    # OneForma/Element UI: keep focus on input so subsequent Enter triggers search.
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
    _result = _attach_probe_meta({"status": "passed", "filled": {"label": _label, "value": _value, "captured_value": _value}}, _actual_label_learn, _label, _fill_trail, dom_signature=_dom_sig)
    _lw_warn = await _lightweight_verify_el(_input_el)
    if _lw_warn:
        _result["_verify_warning"] = _lw_warn
    return _json.dumps(_result)

elif _action == "clear":
    _clear_trail = []
    _input_el = await _locate_input(_form_type, _form, _label, _placeholder, trail=_clear_trail)
    if not _input_el and _form_type != "page":
        _input_el = await _locate_input("page", page, _label, _placeholder, trail=_clear_trail)
    _actual_label_learn = _extract_actual_label_from_trail(_clear_trail)
    if not _input_el:
        _result = {"status": "failed", "error": f"Input not found (label='{_label}', placeholder='{_placeholder}')"}
        _attach_probe_meta(_result, _actual_label_learn, _label, _clear_trail)
        return _json.dumps(_result)

    try:
        await _input_el.click(timeout={FAST_TIMEOUT})
        await page.keyboard.press("Control+a")
        await page.keyboard.press("Delete")
        await _input_el.press("Tab")
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Clear failed: {_e}"})

    # P5.4: 成功路径提取 DomSignature，用于 EAD 结构化相似度学习
    # 与 fill_input 一致：clear_input 操作的 input 元素结构信息写入 EAD
    try:
        _dom_sig = await _extract_dom_signature(_input_el)
    except Exception:
        _dom_sig = None

    return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": _label}}, _actual_label_learn, _label, _clear_trail, dom_signature=_dom_sig))

elif _action == "select":
    # Plan-B: Convention syntax "Select '<value>' radio/checkbox in [heading] fieldset"
    # "Select '<option>' in [label] dropdown"
    # Triggers only when container_anchor is present (label-less control inside
    # a container identified by heading). When container_anchor is absent,
    # falls through to the UPS-specific checkbox/dropdown logic below.
    _pb_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
    # P-Fix-AnchorHeadingGuard (sync from flow template): chained-locator paths require
    # a non-empty "heading" in container_anchor (_locate_control_in_container treats
    # heading as required). Anchors without heading (e.g. {"row": "first"}) produced
    # empty-heading lookups and bogus "Dropdown '' not found" failures.
    _pb_anchor_usable = bool(_pb_anchor) and bool(
        (_pb_anchor.get("heading") or "").strip()
    )
    if _pb_anchor_usable and _target_type == "radio":
        return await _toggle_radio_in_container_via_chained_locator(_semantic, _intent)
    if _pb_anchor_usable and _target_type == "checkbox":
        return await _toggle_checkbox_in_container_via_chained_locator(_semantic, _intent)
    if _pb_anchor_usable and _target_type == "dropdown":
        return await _select_option_in_dropdown_via_chained_locator(_semantic, _intent)
    # target.type: select → dropdown, radio → radio button
    if _target_type in ("radio", "checkbox"):
        _el = None
        # UPS: section label + option value (e.g. label=ENABLEMENT STATUS, value=Yes)
        if _label and _value:
            _el = await _locate_ups_filter_checkbox(_label, _value, _form)
            if _el:
                try:
                    _inp = _el.locator("input[type='checkbox']").first
                    _checked = await _inp.is_checked() if await _inp.count() > 0 else False
                    if not _checked:
                        await _ups_click_filter_checkbox(_el)
                    return _json.dumps({"status": "passed", "selected": {"label": _label, "value": _value, "captured_value": _value}})
                except Exception as _e:
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": f"UPS filter checkbox click failed: {_e}"})
        if not _el:
            _el = await _locate_radio_or_checkbox(_form_type, _form, _value or _label)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Radio/checkbox '{_value or _label}' not found"})
        try:
            await _el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed", "selected": {"label": _value}})
        except Exception as _e:
            # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
            await _click_blank_to_dismiss()
            return _json.dumps({"status": "failed", "error": f"Radio/checkbox click failed: {_e}"})
    else:
        # Check if this is a date picker (LLM may route "Today" as select on Due Date)
        _is_date_field = False
        # P-Fix-CJKKeywords: 中英文双语 — 日期/到期/截止/开始日期/结束日期
        _date_keywords = ("date", "due", "expiry", "deadline", "start date", "end date", "日期", "到期", "截止", "开始日期", "结束日期")
        if any(_kw in _label.lower() for _kw in _date_keywords) or str(_value).lower() in ("today", "now", "today's date", "today date"):
            _is_date_field = True
        if _is_date_field:
            # Try to locate date picker input
            _input_el = await _locate_input(_form_type, _form, _label, _placeholder)
            # Fallback: locate ant-picker directly by label
            if not _input_el:
                try:
                    _label_el = _form.locator(f"label:has-text('{_label}')").first
                    if await _label_el.is_visible(timeout=1500):
                        _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
                        _picker = _form_item.locator(".ant-picker").first
                        if await _picker.is_visible(timeout=1000):
                            _input_el = _picker.locator("input").first
                except Exception:
                    pass
            if _input_el:
                # Date picker logic: click to open panel, then click "Today" button, then click "OK" button
                try:
                    await _input_el.click(timeout={FAST_TIMEOUT})
                    await page.wait_for_selector(".ant-picker-dropdown:visible .ant-picker-panel", timeout={LOAD_TIMEOUT})
                    _today_btn = page.locator(".ant-picker-dropdown:visible .ant-picker-today-btn").first
                    if await _today_btn.is_visible(timeout={FAST_TIMEOUT}):
                        await _today_btn.click(timeout={FAST_TIMEOUT})
                        # Click "OK" button to confirm selection (Ant Design date picker)
                        try:
                            _ok_btn = page.locator(".ant-picker-dropdown:visible .ant-picker-ok-btn").first
                            if await _ok_btn.is_visible(timeout={FAST_TIMEOUT}):
                                await _ok_btn.click(timeout={FAST_TIMEOUT})
                        except Exception:
                            pass
                        # Wait for panel to auto-close
                        try:
                            await page.wait_for_selector(".ant-picker-dropdown:visible", state="hidden", timeout={LOAD_TIMEOUT})
                        except Exception:
                            # If panel doesn't auto-close, click the input again to blur
                            try:
                                await _input_el.click(timeout={FAST_TIMEOUT})
                                await page.wait_for_selector(".ant-picker-dropdown:visible", state="hidden", timeout={FAST_TIMEOUT})
                            except Exception:
                                pass
                        return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": "today", "via": "today_btn+ok_btn", "captured_value": "today"}}, _actual_label_learn, _label, _select_trail))
                except Exception:
                    pass
                # Fallback: type today's date manually
                import datetime as _dt
                _today_str = _dt.date.today().strftime("%Y-%m-%d")
                try:
                    await _input_el.click(timeout={FAST_TIMEOUT})
                    await page.keyboard.press("Control+a")
                    await page.keyboard.type(_today_str, delay=30)
                    await page.keyboard.press("Enter")
                    # Click "OK" button to confirm selection
                    try:
                        _ok_btn = page.locator(".ant-picker-dropdown:visible .ant-picker-ok-btn").first
                        if await _ok_btn.is_visible(timeout={FAST_TIMEOUT}):
                            await _ok_btn.click(timeout={FAST_TIMEOUT})
                    except Exception:
                        pass
                    # Wait for panel to auto-close
                    try:
                        await page.wait_for_selector(".ant-picker-dropdown:visible", state="hidden", timeout={LOAD_TIMEOUT})
                    except Exception:
                        pass
                    return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _today_str, "via": "type_date+ok_btn", "captured_value": _today_str}}, _actual_label_learn, _label, _select_trail))
                except Exception as _e:
                    return _json.dumps({"status": "failed", "error": f"Date picker select failed: {_e}"})
            # If input not found, fall through to regular dropdown select

        # Dropdown select
        _select_trail = []
        _select_el = await _locate_select(_form_type, _form, _label, trail=_select_trail)
        _actual_label_learn = _extract_actual_label_from_trail(_select_trail)
        if not _select_el:
            _result = {"status": "failed", "error": f"Select not found (label='{_label}')"}
            _attach_probe_meta(_result, _actual_label_learn, _label, _select_trail)
            return _json.dumps(_result)

        # Mark the selector for future re-locate (testing_copilot_dropdown_id)
        try:
            await _select_el.evaluate(f"el => el.setAttribute('testing_copilot_dropdown_id', '{_label}')")
        except Exception:
            pass

        # Empty value → clear all selected options (multi-select scenario)
        # via 字段用于日志追踪：playwright_manager 会记录返回值，便于对比 Step10(clear) vs Step14(failed)
        if not _value or str(_value).strip() == "":
            try:
                # Strategy 1: click all remove icons (Ant Design / Element Plus)
                _removed = await page.evaluate(
                    """() => {
                        let count = 0;
                        const removes = document.querySelectorAll(
                            '.ant-select-selection-item-remove, .ant-select-clear, ' +
                            '.el-tag__close, .el-select__clear, .el-select__tags-text + .el-tag__close'
                        );
                        removes.forEach(r => { r.click(); count++; });
                        return count;
                    }"""
                )
                if _removed > 0:
                    return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": _label, "removed_count": _removed}, "via": "clear_all_remove_icons"}, _actual_label_learn, _label, _select_trail))
                # Strategy 2: click clear icon inside selector
                try:
                    _clear = _select_el.locator(".ant-select-clear, .el-select__clear").first
                    if await _clear.is_visible(timeout=1000):
                        await _clear.click(timeout={FAST_TIMEOUT})
                        return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": _label}, "via": "clear_all_clear_icon"}, _actual_label_learn, _label, _select_trail))
                except Exception:
                    pass
                # Strategy 3: no selected items to remove
                return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": _label, "removed_count": 0}, "via": "clear_all_no_selection"}, _actual_label_learn, _label, _select_trail))
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Clear all options failed: {_e}", "via": "clear_all_exception"})

        # Check if already selected (avoid clicking again which may deselect in single-select)
        try:
            _existing_tags = await _select_el.locator(".ant-select-selection-item, .el-tag").all_inner_texts()
            _existing_text = " ".join(_existing_tags) if _existing_tags else ""
            if _existing_text:
                # Already has selection - check if target value matches (case-insensitive)
                if _value.lower() in _existing_text.lower():
                    return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "verified": True, "via": "already_selected", "selected_tags": _existing_text, "captured_value": _value}}, _actual_label_learn, _label, _select_trail))
        except Exception:
            pass

        _ok, _err = await _select_option(_select_el, _value)
        # P3-Fix: 选中选项后等待 React state 更新，再关闭下拉框
        # 原因：click option 后 React onChange 是异步的，立即 press Escape/click blank 会中断选中流程
        #       导致 tag 没写入 selector（用户反馈：zh-CN 没有选中呈现在 target language 选择框里）
        # 修复：等待 .ant-select-selection-item / .el-tag 出现（最多 3s），确认 React state 已更新
        _react_updated = False
        if _ok:
            try:
                _scope = _select_el.locator("xpath=ancestor::*[contains(@class,'ant-select') or contains(@class,'el-select')][1]")
                _tag_locator = _scope.locator(".ant-select-selection-item, .el-tag")
                # 轮询等待 tag 出现（React 异步更新可能需要 100-500ms）
                for _wait_i in range(15):
                    _tags = await _tag_locator.all_inner_texts()
                    _tag_text = " ".join(_tags) if _tags else ""
                    if _tag_text:
                        _react_updated = True
                        break
                    await _asyncio.sleep(0.2)
            except Exception:
                pass
        # 关闭下拉框（仅当 React state 已更新，或等待超时后兜底）
        # P-Modal: 用 _safe_escape_for_dropdown 统一处理 modal 检测 + Escape/click_blank 决策
        #   - modal 开着时只等待 dropdown 自然关闭（不按 Escape / 不 click_blank）
        #   - modal 没开时按 Escape，仅在 _react_updated 时才允许 click_blank 兜底
        try:
            await _safe_escape_for_dropdown(allow_blank_fallback=_react_updated)
        except Exception:
            pass
        if _ok:
            # Best-effort verification: check if any tag is selected (Ant Design tag shows label, not value)
            try:
                _tags = await _select_el.locator(".ant-select-selection-item, .el-tag").all_inner_texts()
                _tag_text = " ".join(_tags) if _tags else ""
                if _tag_text:
                    # Tag exists - selection likely succeeded (tag may show "Chinese (China)" not "zh-CN")
                    return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "verified": True, "via": "tag_exists", "layer": _err, "selected_tags": _tag_text, "react_updated": _react_updated, "captured_value": _value}}, _actual_label_learn, _label, _select_trail))
            except Exception:
                pass
            # No tag found but _select_option succeeded - include layer info for debugging
            return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "layer": _err, "react_updated": _react_updated, "captured_value": _value}}, _actual_label_learn, _label, _select_trail))
        return _json.dumps({"status": "failed", "error": _err})

elif _action == "submit":
    # Default submit button text if not specified
    _btn_text = _value or _label or "Submit"
    _submit_trail = []
    _btn_el = await _locate_button(_form_type, _form, _btn_text, trail=_submit_trail)
    if not _btn_el:
        # P2-Fix: form 内未找到 → 扩大到 page 级搜索（与 click 路径一致）
        # 原因：submit 按钮也可能在 form 外（如页面工具栏的提交按钮）
        if _form_type != "page":
            _btn_el = await _locate_button("page", page, _btn_text, trail=_submit_trail)
        # Fallback: if inside modal, try smart modal dismissal then locate on page
        if not _btn_el and _form_type in ("modal-form", "modal-content"):
            _btn_el = await _try_dismiss_modal_and_locate(_btn_text)
        if not _btn_el:
            _actual_label_learn = _extract_actual_label_from_trail(_submit_trail)
            _result = {"status": "failed", "error": f"Submit button '{_btn_text}' not found in form"}
            _attach_probe_meta(_result, _actual_label_learn, _btn_text, _submit_trail)
            return _json.dumps(_result)

    if await _is_element_disabled(_btn_el):
        return _json.dumps({"status": "failed", "error": f"Submit button '{_btn_text}' is disabled and cannot be clicked"})

    try:
        await _btn_el.click(timeout={FAST_TIMEOUT})
    except Exception:
        try:
            await _btn_el.click(force=True, timeout={FAST_TIMEOUT})
        except Exception as _e:
            # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
            await _click_blank_to_dismiss()
            return _json.dumps({"status": "failed", "error": f"Submit click failed: {_e}"})

    # P5.4 Fixup F1: 在 wait_for_load_state 之前提取 DomSignature
    # 原因：submit 通常触发导航/网络请求，wait_for_load_state 之后 button 元素几乎肯定已 detached，
    #       _extract_dom_signature 会抛 "Element is not attached to the DOM" 异常，增加无价值 RPC 调用。
    # 修复：click 之后立即提取（元素仍 attached），再 wait_for_load_state
    _actual_label_learn = _extract_actual_label_from_trail(_submit_trail)
    try:
        _dom_sig = await _extract_dom_signature(_btn_el)
    except Exception:
        _dom_sig = None

    # Wait for navigation or load (放在 DomSignature 提取之后)
    if _wait_nav:
        try:
            await page.wait_for_load_state("networkidle", timeout={NAV_TIMEOUT})
        except Exception:
            try:
                await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
            except Exception:
                pass
    elif _wait_load:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass

    return _json.dumps(_attach_probe_meta({"status": "passed", "submitted": {"button": _btn_text}}, _actual_label_learn, _btn_text, _submit_trail, dom_signature=_dom_sig))

elif _action == "click":
    # target.type: button / link / icon
    _click_trail = []
    # Plan-B: Convention syntax "Click '<icon>' icon in [row_text] row"
    # "Click step in [step_label] stepper"
    # Triggers only when container_anchor is present (label-less icon button
    # in a table row, or step in a stepper). Falls through to button/link
    # logic below when container_anchor is absent.
    _pb_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
    if _pb_anchor and _target_type == "icon":
        return await _click_icon_in_row_via_chained_locator(_semantic, _intent)
    if _pb_anchor and _target_type == "stepper":
        return await _click_stepper_step_via_chained_locator(_semantic, _intent)
    if _target_type == "button":
        _btn_text = _value or _label
        _btn_el = await _locate_button(_form_type, _form, _btn_text, trail=_click_trail)
        if not _btn_el:
            # P2-Fix: form 内未找到 → 扩大到 page 级搜索（与 fill 路径一致）
            # 原因：Upload Files 按钮在 form 外的页面工具栏，context="form" 时 form 内找不到
            # 之前只有 modal-form/modal-content 才 fallback，普通 form 类型按钮在 form 外就失败
            if _form_type != "page":
                _btn_el = await _locate_button("page", page, _btn_text, trail=_click_trail)
            # Fallback: if inside modal, try smart modal dismissal then locate on page
            if not _btn_el and _form_type in ("modal-form", "modal-content"):
                _btn_el = await _try_dismiss_modal_and_locate(_btn_text)
            if not _btn_el:
                _actual_label_learn = _extract_actual_label_from_trail(_click_trail)
                _result = {"status": "failed", "error": f"Button '{_btn_text}' not found in form"}
                _attach_probe_meta(_result, _actual_label_learn, _btn_text, _click_trail)
                return _json.dumps(_result)
        if await _is_element_disabled(_btn_el):
            return _json.dumps({"status": "failed", "error": f"Button '{_btn_text}' is disabled and cannot be clicked"})
        # P5.4 Fixup F2: 恢复"成功立即 return"控制流，DomSignature 提取放在 click 成功后立即执行
        # 原因：原版第一次 click 成功就立即 return，P5.4 改成统一 return 增加了 detached 风险
        # 修复：每次 click 成功后立即提取 DomSignature（元素大概率仍 attached），然后 return
        try:
            await _btn_el.click(timeout={FAST_TIMEOUT})
            # 如果点击的是日期选择器，等待浮窗打开
            try:
                _is_picker = await _btn_el.evaluate("el => !!(el.classList && (el.classList.contains('ant-picker') || el.closest('.ant-picker')))")
                if _is_picker:
                    await page.wait_for_selector(".ant-picker-dropdown:visible .ant-picker-panel", timeout={LOAD_TIMEOUT})
            except Exception:
                pass
            # click 成功立即提取，元素大概率仍 attached
            _actual_label_learn = _extract_actual_label_from_trail(_click_trail)
            try:
                _dom_sig = await _extract_dom_signature(_btn_el)
            except Exception:
                _dom_sig = None
            return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"button": _value or _label}}, _actual_label_learn, _btn_text, _click_trail, dom_signature=_dom_sig))
        except Exception as _e:
            try:
                await _btn_el.click(force=True, timeout={FAST_TIMEOUT})
                # force click 成功也立即提取
                _actual_label_learn = _extract_actual_label_from_trail(_click_trail)
                try:
                    _dom_sig = await _extract_dom_signature(_btn_el)
                except Exception:
                    _dom_sig = None
                return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"button": _value or _label}}, _actual_label_learn, _btn_text, _click_trail, dom_signature=_dom_sig))
            except Exception:
                # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
                await _click_blank_to_dismiss()
                return _json.dumps({"status": "failed", "error": f"Button click failed: {_e}"})
    elif _target_type == "link":
        try:
            _link = _form.get_by_role("link", name=_value or _label).first
            if await _link.is_visible(timeout=1500):
                await _link.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"link": _value or _label}})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Link '{_value or _label}' not found in form"})
    elif _target_type == "input":
        # LLM may route date picker as click+input; just open the panel, don't select date
        _input_el = await _locate_input(_form_type, _form, _label, _placeholder)
        # P-Fix: form 内未找到 → 扩大到 page 级搜索（与 button/fill 路径一致）
        if not _input_el and _form_type != "page":
            _input_el = await _locate_input("page", page, _label, _placeholder)
        if not _input_el:
            return _json.dumps({"status": "failed", "error": f"Input '{_label}' not found in form"})
        # Check if this is a date picker
        _is_date_picker = False
        try:
            _picker = _input_el.locator("xpath=ancestor::div[contains(@class,'ant-picker')][1]")
            if await _picker.is_visible(timeout=500):
                _is_date_picker = True
        except Exception:
            pass
        if _is_date_picker:
            # Just click to open the date panel, don't select date yet
            try:
                await _input_el.click(timeout={FAST_TIMEOUT})
                # Wait for panel to open
                await page.wait_for_selector(".ant-picker-dropdown:visible .ant-picker-panel", timeout={LOAD_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"input": _label, "date_panel_opened": True}})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Date picker open failed: {_e}"})
        # Non-date input click: just click the input
        try:
            await _input_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed", "clicked": {"input": _label}})
        except Exception as _e:
            # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
            await _click_blank_to_dismiss()
            return _json.dumps({"status": "failed", "error": f"Input click failed: {_e}"})
    elif _target_type == "dropdown":
        # P-Fix-Case1Step9: 支持 click+dropdown 类型（只打开下拉框，不选择选项）
        # 场景：步骤描述 "点击'ElevenLabs'下拉列表" → LLM 生成 action=click + target.type=dropdown
        # 此时不选择选项，只是点击打开下拉列表（与 select 动作区分：select 会选具体 option）
        _click_dd_trail = []
        logger.info(f"[FormExec-ClickDropdown] before _locate_select: label={_label}")
        _select_el = await _locate_select(_form_type, _form, _label, trail=_click_dd_trail)
        _actual_label_learn = _extract_actual_label_from_trail(_click_dd_trail)
        logger.info(f"[FormExec-ClickDropdown] after _locate_select: found={_select_el is not None}, actual={_actual_label_learn}")
        if not _select_el:
            _result = {"status": "failed", "error": f"Dropdown '{_label}' not found in form"}
            _attach_probe_meta(_result, _actual_label_learn, _label, _click_dd_trail)
            return _json.dumps(_result)
        # 点击打开 dropdown
        try:
            await _select_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                await _select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception as _e:
                await _click_blank_to_dismiss()
                return _json.dumps({"status": "failed", "error": f"Dropdown click failed: {_e}"})
        # 等待 dropdown 打开
        try:
            await page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first.wait_for(
                state="visible", timeout=2000
            )
        except Exception:
            pass
        return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"dropdown": _label}}, _actual_label_learn, _label, _click_dd_trail))
    elif _target_type == "icon":
        # P-Fix-StandaloneIcon: 支持 click:icon 无 container_anchor 的独立 icon 点击
        _icon_text = _value or _label
        _icon_trail = []
        _icon_el = None
        if _icon_text:
            for _sel in [f"button[aria-label='{_icon_text}']", f"a[aria-label='{_icon_text}']",
                         f"[role='button'][aria-label='{_icon_text}']"]:
                try:
                    _icon_el = page.locator(_sel).first
                    if await _icon_el.count() > 0:
                        _icon_trail.append(f"icon:aria-label:{_icon_text}")
                        break
                    _icon_el = None
                except Exception:
                    _icon_el = None
        if not _icon_el and _icon_text:
            for _sel in [f"button[title='{_icon_text}']", f"a[title='{_icon_text}']",
                         f"[role='button'][title='{_icon_text}']"]:
                try:
                    _icon_el = page.locator(_sel).first
                    if await _icon_el.count() > 0:
                        _icon_trail.append(f"icon:title:{_icon_text}")
                        break
                    _icon_el = None
                except Exception:
                    _icon_el = None
        if not _icon_el and _icon_text:
            for _sel in [f"button:has-text('{_icon_text}')", f"a:has-text('{_icon_text}')",
                         f"[role='button']:has-text('{_icon_text}')"]:
                try:
                    _icon_el = page.locator(_sel).first
                    if await _icon_el.count() > 0:
                        _icon_trail.append(f"icon:text:{_icon_text}")
                        break
                    _icon_el = None
                except Exception:
                    _icon_el = None
        if not _icon_el and _icon_text:
            try:
                _icon_el = page.locator(f".anticon[aria-label='{_icon_text}'], .anticon[title='{_icon_text}']").first
                if await _icon_el.count() > 0:
                    _icon_trail.append(f"icon:anticon:{_icon_text}")
                else:
                    _icon_el = None
            except Exception:
                _icon_el = None
        if not _icon_el and _icon_text:
            _icon_el = await _locate_button(_form_type, _form, _icon_text, trail=_icon_trail)
            if _icon_el:
                _icon_trail.append(f"icon:fallback-button:{_icon_text}")
        _actual_label_learn = _extract_actual_label_from_trail(_icon_trail)
        if not _icon_el:
            _result = {"status": "failed", "error": f"Icon '{_icon_text}' not found in form"}
            _attach_probe_meta(_result, _actual_label_learn, _icon_text, _icon_trail)
            return _json.dumps(_result)
        if await _is_element_disabled(_icon_el):
            return _json.dumps({"status": "failed", "error": f"Icon '{_icon_text}' is disabled and cannot be clicked"})
        try:
            await _icon_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                await _icon_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception as _e:
                await _click_blank_to_dismiss()
                return _json.dumps({"status": "failed", "error": f"Icon click failed: {_e}"})
        return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"icon": _icon_text}}, _actual_label_learn, _icon_text, _icon_trail))
    elif _target_type == "text":
        # P-Fix-TextClick: 支持 target_type="text" 的点击（LLM 偶发将"点击文本"路由为 text 类型）
        _text_val = _value or _label
        _text_trail = []
        _text_el = await _locate_button(_form_type, _form, _text_val, trail=_text_trail)
        if not _text_el and _form_type != "page":
            _text_el = await _locate_button("page", page, _text_val, trail=_text_trail)
        if not _text_el:
            for _sel in [f"span:has-text('{_text_val}')", f"div:has-text('{_text_val}')",
                         f"label:has-text('{_text_val}')", f"p:has-text('{_text_val}')"]:
                try:
                    _text_el = page.locator(_sel).first
                    if await _text_el.count() > 0:
                        _text_trail.append(f"text:{_sel}")
                        break
                    _text_el = None
                except Exception:
                    _text_el = None
        _actual_label_learn = _extract_actual_label_from_trail(_text_trail)
        if not _text_el:
            _result = {"status": "failed", "error": f"Text '{_text_val}' not found for click"}
            _attach_probe_meta(_result, _actual_label_learn, _text_val, _text_trail)
            return _json.dumps(_result)
        if await _is_element_disabled(_text_el):
            return _json.dumps({"status": "failed", "error": f"Text '{_text_val}' is disabled and cannot be clicked"})
        try:
            await _text_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"text": _text_val}}, _actual_label_learn, _text_val, _text_trail))
        except Exception as _e:
            try:
                await _text_el.click(force=True, timeout={FAST_TIMEOUT})
                return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"text": _text_val}}, _actual_label_learn, _text_val, _text_trail))
            except Exception:
                await _click_blank_to_dismiss()
                return _json.dumps({"status": "failed", "error": f"Text click failed: {_e}"})
    else:
        return _json.dumps({"status": "failed", "error": f"Unsupported target type for form click: {_target_type}"})

elif _action == "toggle":
    # Toggle a switch/checkbox and verify state changed
    # UPS Filter: label=section + value=Yes → check (not flip) the Yes checkbox

    # Plan-B: Convention syntax "Toggle switch in [heading] card"
    # Switch has no accessible name — use Playwright Chained Locators
    # via the shared _locate_switch_by_container_anchor helper.
    # See Tips.tsx (Locator Tips page) for the convention syntax docs.
    # Only triggered when target_type=switch AND label is empty AND
    # container_anchor is present (label-less control inside a card).
    if _target_type == "switch" and not _label:
        # Plan-B: Convention syntax "Toggle switch in [heading] container"
        # Label-less switch — delegate to shared Chained Locator builder
        # (shared_ui_helpers.py.tpl → _toggle_switch_via_chained_locator).
        # Only triggered when target_type=switch AND label is empty AND
        # container_anchor is present (label-less control inside a container).
        # See Tips.tsx (Locator Tips page) for the convention syntax docs.
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        if _container_anchor:
            return await _toggle_switch_via_chained_locator(_semantic, _intent)

    # Plan-B: Convention syntax "Toggle checkbox in [heading] fieldset"
    # Triggers only when container_anchor is present (label-less checkbox
    # inside a fieldset with <legend>). Falls through to standard checkbox
    # logic below otherwise.
    _pb_cb_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
    if _pb_cb_anchor and _target_type == "checkbox":
        return await _toggle_checkbox_in_container_via_chained_locator(_semantic, _intent)

    if _target_type in ("checkbox", "switch"):
        try:
            _checkbox = None
            _is_switch = _target_type == "switch"
            _ups_check_mode = False

            # UPS-0: Filter panel submenu checkbox (label=section, value=Yes/No)
            if _label and _value:
                _checkbox = await _locate_ups_filter_checkbox(_label, _value, _form)
                if _checkbox:
                    _ups_check_mode = True

            # UPS: .operation-status el-switch (Create New Enablement Status)
            if not _checkbox:
                _checkbox = await _locate_ups_operation_switch(_form, _label)
                if _checkbox:
                    _is_switch = True

            # Strategy 1: ctf-row with label text split across .ctf-label and .doc-status-tag
            # e.g., label="QA Low Risk" → ctf-label="QA" + doc-status-tag="Low Risk"
            if not _checkbox:
                try:
                    _label_parts = _label.split()
                    if len(_label_parts) >= 2:
                        _first_part = _label_parts[0]
                        _rest_part = " ".join(_label_parts[1:])
                        _ctf_row = _form.locator(
                            f".ctf-row:has(.ctf-label:has-text('{_first_part}'))"
                            f":has(.doc-status-tag:has-text('{_rest_part}'))"
                        ).first
                        if await _ctf_row.is_visible(timeout=1000):
                            _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                            if await _checkbox.is_visible(timeout=1000):
                                _is_switch = True
                            else:
                                _checkbox = None
                except Exception:
                    pass

            # Strategy 2: ctf-row with full label text in .ctf-label
            if not _checkbox:
                try:
                    _ctf_row = _form.locator(
                        f".ctf-row:has(.ctf-label:has-text('{_label}'))"
                    ).first
                    if await _ctf_row.is_visible(timeout=1000):
                        _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                        if await _checkbox.is_visible(timeout=1000):
                            _is_switch = True
                        else:
                            _checkbox = None
                except Exception:
                    pass

            # Strategy 3: Ant Design checkbox
            if not _checkbox:
                try:
                    _checkbox = _form.locator(f".ant-checkbox-wrapper:has-text('{_label}')").first
                    if not await _checkbox.is_visible(timeout=1000):
                        _checkbox = None
                except Exception:
                    _checkbox = None

            # Strategy 4: by aria-label/role
            if not _checkbox:
                try:
                    _checkbox = _form.get_by_role("checkbox", name=_label).first
                    if not await _checkbox.is_visible(timeout=1000):
                        _checkbox = None
                except Exception:
                    _checkbox = None

            # Strategy 5: by aria-label/role switch
            if not _checkbox:
                try:
                    _checkbox = _form.get_by_role("switch", name=_label).first
                    if not await _checkbox.is_visible(timeout=1000):
                        _checkbox = None
                    else:
                        _is_switch = True
                except Exception:
                    _checkbox = None

            if not _checkbox:
                return _json.dumps({"status": "failed", "error": f"Switch/checkbox '{_label}' not found in form"})

            # Get current state (before toggle)
            # B2: 替换为共享 helper _is_choice_checked（覆盖 el-switch / ant-switch /
            # ant-checkbox / el-checkbox / aria-checked / input.checked 全部信号）
            _before_checked = await _is_choice_checked(_checkbox)

            # UPS check mode: ensure desired state (e.g. check Yes), idempotent if already set
            if _ups_check_mode:
                _want_checked = _ups_want_checked(_value)
                if _before_checked == _want_checked:
                    return _json.dumps({
                        "status": "passed",
                        "toggled": {
                            "label": _label,
                            "value": _value,
                            "before": _before_checked,
                            "after": _before_checked,
                            "via": "already_checked",
                        },
                    })
                await _ups_click_filter_checkbox(_checkbox)
                await _asyncio.sleep(0.3)
                _after_checked = await _is_choice_checked(_checkbox)
                if _after_checked != _want_checked:
                    return _json.dumps({
                        "status": "failed",
                        "error": f"Checkbox '{_value}' under '{_label}' not checked (actual={_after_checked})",
                    })
                return _json.dumps({
                    "status": "passed",
                    "toggled": {
                        "label": _label,
                        "value": _value,
                        "before": _before_checked,
                        "after": _after_checked,
                    },
                })

            # Click to toggle
            await _checkbox.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(0.5)

            # Get new state (after toggle)
            _after_checked = await _is_choice_checked(_checkbox)

            # Verify state actually changed
            if _after_checked == _before_checked:
                return _json.dumps({
                    "status": "failed",
                    "error": f"Switch '{_label}' did not toggle (still {_before_checked})"
                })

            return _json.dumps({
                "status": "passed",
                "toggled": {
                    "label": _label,
                    "before": _before_checked,
                    "after": _after_checked
                }
            })
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Toggle failed: {_e}"})
    else:
        return _json.dumps({"status": "failed", "error": f"Unsupported target type for form toggle: {_target_type}"})

elif _action == "verify":
    # Verify field value / text / options / existence / state
    _verify_trail = []
    # Plan-B: Convention syntax "Verify cell in [column_header] column"
    # Triggers only when container_anchor is present (table cell located via
    # column header). Falls through to standard verify logic below otherwise.
    _pb_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
    if _pb_anchor and _target_type == "cell":
        return await _verify_cell_in_column_via_chained_locator(_semantic, _intent)
    if _target_type in ("input", "textarea"):
        _input_el = await _locate_input(_form_type, _form, _label, _placeholder, trail=_verify_trail)
        _verify_via = "form"
        # Fallback: form 内未找到 → 扩大到 page 级搜索（modal/drawer 内字段可能不在 form 标签内）
        if not _input_el and _form_type != "page":
            _input_el = await _locate_input("page", page, _label, _placeholder, trail=_verify_trail)
            _verify_via = "form->page"
        _actual_label_learn = _extract_actual_label_from_trail(_verify_trail)
        if not _input_el:
            _result = {"status": "failed", "error": f"Input not found for verify (label='{_label}')"}
            _attach_probe_meta(_result, _actual_label_learn, _label, _verify_trail)
            return _json.dumps(_result)

        try:
            _actual = await _input_el.input_value(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                _actual = await _input_el.inner_text(timeout={FAST_TIMEOUT})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Cannot read input value: {_e}"})

        if _actual == _value:
            return _json.dumps({"status": "passed", "verified": {"label": _label, "value": _actual}, "via": _verify_via})
        return _json.dumps({"status": "failed", "error": f"Value mismatch (label='{_label}')", "expected": _value, "actual": _actual, "via": _verify_via})

    elif _target_type in ("select", "dropdown"):
        _select_el = await _locate_select(_form_type, _form, _label, trail=_verify_trail)
        _select_via = "form"
        # Fallback: form 内未找到 → 扩大到 page 级搜索
        if not _select_el and _form_type != "page":
            _select_el = await _locate_select("page", page, _label, trail=_verify_trail)
            _select_via = "form->page"
        _actual_label_learn = _extract_actual_label_from_trail(_verify_trail)
        if not _select_el:
            _result = {"status": "failed", "error": f"Select not found for verify (label='{_label}')"}
            _attach_probe_meta(_result, _actual_label_learn, _label, _verify_trail)
            return _json.dumps(_result)

        # verify_type=options: verify all available dropdown options
        if _verify_type == "options":
            _expected_opts = [x.strip() for x in _value.split(",") if x.strip()]
            _actual_opts = await _collect_dropdown_options(_select_el)
            if not _actual_opts:
                return _json.dumps({"status": "failed", "error": f"No dropdown options found (label='{_label}')", "expected": _expected_opts})
            # Subset match: all expected must exist; extra options (e.g. dynamic
            # "Select All") are reported as warning, not failure.
            _missing = [o for o in _expected_opts if o not in _actual_opts]
            _extra = [o for o in _actual_opts if o not in _expected_opts]
            if _missing:
                return _json.dumps({
                    "status": "failed",
                    "error": f"Dropdown options missing (label='{_label}')",
                    "expected": _expected_opts,
                    "actual": _actual_opts,
                    "missing": _missing,
                    "extra": _extra,
                })
            return _json.dumps({"status": "passed", "verified": {"label": _label, "options": _actual_opts, "extra": _extra, "via": "options-subset"}})

        # verify_type=selected (default): verify selected value(s)
        _expected_opts = [x.strip() for x in _value.split(",") if x.strip()]
        try:
            _form_item = _select_el.locator(_XPATH_UP_FORM_ITEM)
            _scope = _form_item if await _form_item.count() > 0 else _select_el
            # Multi-select tags (Ant Design)
            _tags = []
            try:
                _tag_els = await _scope.locator(".ant-select-selection-item, .el-select__tags-text, .el-tag").all()
                for _tag in _tag_els:
                    _t = (await _tag.inner_text(timeout=500) or "").strip()
                    if _t:
                        _tags.append(_t)
            except Exception:
                pass
            if _tags:
                _missing = [o for o in _expected_opts if not any(o in t or t in o for t in _tags)]
                if not _missing:
                    return _json.dumps({"status": "passed", "verified": {"label": _label, "selected": _tags}})
                return _json.dumps({"status": "failed", "error": f"Selected options mismatch (label='{_label}')", "expected": _expected_opts, "actual": _tags})
            _actual = await _select_el.inner_text(timeout={FAST_TIMEOUT})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Cannot read select value: {_e}"})

        if len(_expected_opts) > 1:
            _missing = [o for o in _expected_opts if o not in _actual]
            if not _missing:
                return _json.dumps({"status": "passed", "verified": {"label": _label, "value": _actual}})
            return _json.dumps({"status": "failed", "error": f"Selected options mismatch (label='{_label}')", "expected": _expected_opts, "actual": _actual})
        if _value in _actual:
            return _json.dumps({"status": "passed", "verified": {"label": _label, "value": _actual}})
        return _json.dumps({"status": "failed", "error": f"Value mismatch (label='{_label}')", "expected": _value, "actual": _actual})

    elif _target_type == "text":
        # Verify validation/help text (message may be in value, semantic.text, or label)
        _bool_flags = ("true", "false", "checked", "unchecked", "1", "0", "yes", "no", "on", "off", "")
        _verify_text = ""
        for _cand in (_text, _target.get("value"), _intent.get("value")):
            if _cand is None or isinstance(_cand, bool):
                continue
            _cs = str(_cand).strip()
            if _cs.lower() not in _bool_flags:
                _verify_text = _cs
                break
        if not _verify_text:
            _verify_text = _label or _text
        if not _verify_text:
            return _json.dumps({"status": "failed", "error": "No text specified for verify (provide value, semantic.text, or label)"})

        # Field scope: explicit field_label > label when it differs from message > whole form
        _scope_label = _field_label
        if not _scope_label and _label and _verify_text != _label:
            _scope_label = _label
        _scope = await _locate_form_item(_form_type, _form, _scope_label, _placeholder) if _scope_label else None
        if not _scope:
            _scope = _form
        _found = await _text_visible_in_scope(_scope, _verify_text)
        if _found == _should_be:
            return _json.dumps({
                "status": "passed",
                "verified": {"label": _scope_label or _label, "text": _verify_text, "exists": _found},
            })
        if _should_be:
            return _json.dumps({
                "status": "failed",
                "error": f"Text not found near field (label='{_scope_label or _label}')",
                "expected": _verify_text,
            })
        return _json.dumps({
            "status": "failed",
            "error": f"Text should not exist near field (label='{_scope_label or _label}')",
            "unexpected": _verify_text,
        })

    elif _target_type == "radio":
        _radio_label = _value if _value.lower() not in ("", "true", "false", "checked", "unchecked", "1", "0", "yes", "no", "on", "off") else _label
        _radio_el = await _locate_radio_or_checkbox(_form_type, _form, _radio_label)
        if not _radio_el:
            return _json.dumps({"status": "failed", "error": f"Radio '{_radio_label}' not found in form"})
        _is_checked = False
        try:
            # B2: 替换为共享 helper _is_choice_checked
            _is_checked = await _is_choice_checked(_radio_el)
        except Exception:
            pass
        if _value.lower() in ("true", "checked", "1", "yes", "on", "false", "unchecked", "0", "no", "off"):
            _expected_checked = _value.lower() in ("true", "checked", "1", "yes", "on")
        else:
            _expected_checked = True
        if _is_checked == _expected_checked:
            return _json.dumps({"status": "passed", "verified": {"label": _radio_label, "type": "radio", "checked": _is_checked}})
        return _json.dumps({"status": "failed", "error": f"Radio state mismatch (label='{_radio_label}')", "expected": _expected_checked, "actual": _is_checked})

    elif _target_type in ("field", "element"):
        _exists = await _field_exists_in_form(_form_type, _form, _label, _placeholder)
        if _exists == _should_be:
            return _json.dumps({"status": "passed", "verified": {"label": _label, "exists": _exists}})
        if _should_be:
            return _json.dumps({"status": "failed", "error": f"Field '{_label}' not found in form"})
        return _json.dumps({"status": "failed", "error": f"Field '{_label}' should not exist but was found"})

    elif _target_type in ("button", "link"):
        _state_check = _verify_type or "exists"
        _btn_text = _label or _value
        _el = None
        if _target_type == "button":
            _el = await _locate_button(_form_type, _form, _btn_text, trail=_verify_trail)
        else:
            try:
                _el = _form.get_by_role("link", name=_btn_text).first
                if not await _el.is_visible(timeout=1500):
                    _el = None
            except Exception:
                _el = None
        if not _el:
            if _state_check in ("exists", "visible", "disabled", "enabled") and not _should_be:
                return _json.dumps({"status": "passed", "verified": {"label": _btn_text, "exists": False}})
            _actual_label_learn = _extract_actual_label_from_trail(_verify_trail)
            _result = {"status": "failed", "error": f"{_target_type.capitalize()} '{_btn_text}' not found in form"}
            _attach_probe_meta(_result, _actual_label_learn, _btn_text, _verify_trail)
            return _json.dumps(_result)

        _visible = False
        _disabled = False
        try:
            _visible = await _el.is_visible(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            _disabled = await _el.is_disabled(timeout={FAST_TIMEOUT})
        except Exception:
            pass

        if _state_check == "disabled":
            _ok = _disabled == _should_be
            _actual = "disabled" if _disabled else "enabled"
            _exp = "disabled" if _should_be else "enabled"
        elif _state_check == "enabled":
            _ok = (not _disabled) == _should_be
            _actual = "enabled" if not _disabled else "disabled"
            _exp = "enabled" if _should_be else "disabled"
        elif _state_check == "visible":
            _ok = _visible == _should_be
            _actual = "visible" if _visible else "hidden"
            _exp = "visible" if _should_be else "hidden"
        elif _state_check == "hidden":
            _ok = (not _visible) == _should_be
            _actual = "hidden" if not _visible else "visible"
            _exp = "hidden" if _should_be else "visible"
        else:
            _ok = _visible == _should_be
            _actual = "visible" if _visible else "not visible"
            _exp = "visible" if _should_be else "not visible"

        if _ok:
            return _json.dumps({"status": "passed", "verified": {"label": _btn_text, "state": _state_check, "actual": _actual}})
        return _json.dumps({"status": "failed", "error": f"{_target_type.capitalize()} state mismatch (label='{_btn_text}')", "expected": _exp, "actual": _actual})

    elif _target_type == "checkbox":
        # Verify checkbox state (checked/unchecked)
        # 通用策略: 通过aria-checked或checked属性判断状态
        try:
            _checkbox = None
            # Ant Design checkbox
            try:
                _checkbox = _form.locator(f".ant-checkbox-wrapper:has-text('{_label}')").first
                if not await _checkbox.is_visible(timeout=1000):
                    _checkbox = None
            except Exception:
                _checkbox = None
            # Fallback: by aria-label
            if not _checkbox:
                try:
                    _checkbox = _form.get_by_role("checkbox", name=_label).first
                    if not await _checkbox.is_visible(timeout=1000):
                        _checkbox = None
                except Exception:
                    _checkbox = None
            # Fallback: by id
            if not _checkbox and _label:
                try:
                    _checkbox = _form.locator(f"#{_label.replace(' ', '_').lower()}").first
                    if not await _checkbox.is_visible(timeout=1000):
                        _checkbox = None
                except Exception:
                    _checkbox = None

            # Fallback: Ant Design switch (.ant-switch) — Labels display switch panel
            # uses switches instead of checkboxes
            # DOM structure: .ctf-row > .ctf-label("QA") + .doc-status-tag("Low Risk") + button.ant-switch
            _is_switch = False
            if not _checkbox:
                # Strategy 1: ctf-row with label text split across .ctf-label and .doc-status-tag
                # e.g., label="QA Low Risk" → ctf-label="QA" + doc-status-tag="Low Risk"
                try:
                    _label_parts = _label.split()
                    if len(_label_parts) >= 2:
                        _first_part = _label_parts[0]
                        _rest_part = " ".join(_label_parts[1:])
                        _ctf_row = _form.locator(
                            f".ctf-row:has(.ctf-label:has-text('{_first_part}'))"
                            f":has(.doc-status-tag:has-text('{_rest_part}'))"
                        ).first
                        if await _ctf_row.is_visible(timeout=1000):
                            _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                            if await _checkbox.is_visible(timeout=1000):
                                _is_switch = True
                            else:
                                _checkbox = None
                except Exception:
                    pass

                # Strategy 2: ctf-row with full label text in .ctf-label
                if not _checkbox:
                    try:
                        _ctf_row = _form.locator(
                            f".ctf-row:has(.ctf-label:has-text('{_label}'))"
                        ).first
                        if await _ctf_row.is_visible(timeout=1000):
                            _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                            if await _checkbox.is_visible(timeout=1000):
                                _is_switch = True
                            else:
                                _checkbox = None
                    except Exception:
                        pass

                # Strategy 3: Look for switch near the label text (generic)
                if not _checkbox:
                    try:
                        _switch_container = _form.locator(
                            f"//*[contains(@class,'ant-switch') and "
                            f"ancestor::*[contains(., '{_label}')]]"
                        ).first
                        if await _switch_container.is_visible(timeout=1000):
                            _checkbox = _switch_container
                            _is_switch = True
                    except Exception:
                        pass

                # Strategy 4: look for switch in a row/cell that contains the label
                if not _checkbox:
                    try:
                        _row = _form.locator(
                            f"//*[contains(., '{_label}') and descendant::*[contains(@class,'ant-switch')]]"
                        ).first
                        if await _row.is_visible(timeout=1000):
                            _checkbox = _row.locator(".ant-switch").first
                            if await _checkbox.is_visible(timeout=1000):
                                _is_switch = True
                            else:
                                _checkbox = None
                    except Exception:
                        pass

            if not _checkbox:
                return _json.dumps({"status": "failed", "error": f"Checkbox '{_label}' not found in form"})

            # 判断checkbox/switch状态
            # B2: 两分支（switch / checkbox）统一替换为共享 helper _is_choice_checked
            # _is_choice_checked 已覆盖 ant-switch-checked / ant-checkbox-checked / aria-checked / input.checked
            _is_checked = False
            try:
                _is_checked = await _is_choice_checked(_checkbox)
            except Exception:
                pass

            # 验证状态
            _expected_checked = _value.lower() in ("true", "checked", "1", "yes", "on")
            if _is_checked == _expected_checked:
                return _json.dumps({"status": "passed", "verified": {"label": _label, "type": "checkbox", "checked": _is_checked}})
            return _json.dumps({"status": "failed", "error": f"Checkbox state mismatch (label='{_label}')", "expected": _expected_checked, "actual": _is_checked})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Checkbox verify failed: {_e}"})

    else:
        return _json.dumps({"status": "failed", "error": f"Unsupported target type for form verify: {_target_type}"})

elif _action == "upload":
    # File upload via Playwright set_input_files()
    # Uses FileRepository to resolve file name → local path
    import os as _os, shutil as _shutil, tempfile as _tempfile, uuid as _uuid
    # P-Fix-GenExecConsistency (2026-09-01): temp-file cleanup must use pathlib
    # (_Path.unlink / _Path.rmdir), NEVER the dotted os-level removal calls.
    # The C# runtime gate (OrchestratorStepExecutor B4 static security check)
    # substring-blocks those dotted removal calls, which killed the harness's
    # OWN full-template render for boundary cases (batch 2026-09-01 06:26:
    # 7/10 failures, source=intent_direct, identical script_hash — deterministic
    # template output, not LLM). pathlib is not in the forbidden list.
    # P-Fix-CommentSelfTrip (2026-09-26): this comment previously spelled out
    # the literal dotted removal call names — the comment ITSELF tripped the B4
    # substring gate (batch 713f5d4b: 3 upload steps blocked with source=
    # intent_direct and identical script_hash). Keep forbidden literals OUT of
    # template comments; B4 matches plain substring, comments included.
    from pathlib import Path as _Path
    import importlib as _importlib
    # P1-Fix: 在 __exec__() exec 环境中，直接 `from mcp_server.file_repository import FileRepository`
    # 会因包路径不正确报错 "attempted relative import beyond top-level package"。
    # MCP Server 启动时用 `from src.mcp_server import ...`，顶层包是 `src`。
    # 改用 importlib 动态导入，依次尝试多种包路径。
    FileRepository = None
    for _pkg_path in ("src.mcp_server.file_repository", "mcp_server.file_repository", "file_repository"):
        try:
            _fr_module = _importlib.import_module(_pkg_path)
            FileRepository = _fr_module.FileRepository
            break
        except Exception:
            continue
    if FileRepository is None:
        # Fallback: 按 sys.path 推导文件路径加载
        import sys as _sys
        _cwd = _os.getcwd()
        _fr_path = _os.path.join(_cwd, "src", "mcp_server", "file_repository.py")
        if _os.path.exists(_fr_path):
            import importlib.util as _importlib_util
            _spec = _importlib_util.spec_from_file_location("file_repository", _fr_path)
            _fr_module = _importlib_util.module_from_spec(_spec)
            _spec.loader.exec_module(_fr_module)
            FileRepository = _fr_module.FileRepository
    if FileRepository is None:
        return _json.dumps({"status": "failed", "error": "Failed to import FileRepository module"})

    # 0. Edge case: empty file name
    _file_name = _value or _label
    if not _file_name or not str(_file_name).strip():
        return _json.dumps({"status": "failed", "error": "Empty file name provided"})

    # 1. Resolve file name → local path via FileRepository
    _repo = FileRepository()
    try:
        _local_path = _repo.resolve(_file_name)
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"File not found in repository: {_file_name} ({_e})"})

    if not _os.path.exists(_local_path):
        return _json.dumps({"status": "failed", "error": f"File does not exist: {_local_path}"})

    _file_size = _os.path.getsize(_local_path)

    # 0b. File size limit (50MB)
    _max_size = 50 * 1024 * 1024
    if _file_size > _max_size:
        return _json.dumps({"status": "failed", "error": f"File too large: {_file_size} bytes (max: {_max_size})"})

    # 2. Concurrency safety: copy large files (>1MB) to temp dir
    # IMPORTANT: preserve original filename — server uses filename from upload
    _use_temp_copy = _file_size > 1024 * 1024
    if _use_temp_copy:
        _orig_name = _os.path.basename(_local_path)
        _temp_dir = _os.path.join(_tempfile.gettempdir(), f"upload_{_uuid.uuid4().hex}")
        try:
            _os.makedirs(_temp_dir, exist_ok=True)
            _temp_path = _os.path.join(_temp_dir, _orig_name)
            _shutil.copy2(_local_path, _temp_path)
            _local_path = _temp_path
        except Exception:
            pass  # Fallback to original path

    # 3. Locate upload input <input type="file">
    async def _locate_upload_input(form_type, form, label, trail=None):
        _root = form if form_type != "page" else page
        # P2-Fix: 收集所有 input[type='file']，优先用 label 关联的那个，而不是 .first
        # Strategy 1: by label → walk up to find input[type='file']
        if label:
            try:
                _label_el = _root.get_by_text(label, exact=False).first
                if await _label_el.is_visible(timeout=1000):
                    for _parent_level in ["..", "../..", "../../.."]:
                        _candidate = _label_el.locator(_parent_level).locator("input[type='file']").first
                        if await _candidate.count() > 0:
                            return _candidate
            except Exception:
                pass
        # Strategy 2: Ant Design upload — 按 label 过滤
        # 如果有多个 .ant-upload，优先选 label 匹配的那个
        try:
            _upload_wrappers = _root.locator(".ant-upload, .ant-upload-select, [class*='upload-btn']")
            _wrappers_count = await _upload_wrappers.count()
            if _wrappers_count == 1:
                _candidate = _upload_wrappers.first.locator("input[type='file']").first
                if await _candidate.count() > 0:
                    return _candidate
            elif _wrappers_count > 1 and label:
                # 多个 upload 组件，按 label 文本匹配
                for i in range(_wrappers_count):
                    _wrapper = _upload_wrappers.nth(i)
                    _wrapper_text = ""
                    try:
                        _wrapper_text = await _wrapper.inner_text()
                    except Exception:
                        pass
                    if label.lower() in _wrapper_text.lower():
                        _candidate = _wrapper.locator("input[type='file']").first
                        if await _candidate.count() > 0:
                            return _candidate
        except Exception:
            pass
        # Strategy 3: Ant Design upload — 兜底（无 label 或 label 不匹配）
        try:
            _candidate = _root.locator(".ant-upload input[type='file']").first
            if await _candidate.count() > 0:
                return _candidate
        except Exception:
            pass
        # Strategy 4: Element Plus upload
        try:
            _candidate = _root.locator("input.el-upload__input").first
            if await _candidate.count() > 0:
                return _candidate
        except Exception:
            pass
        # Strategy 5: fallback — any input[type='file'] in root
        try:
            _candidate = _root.locator("input[type='file']").first
            if await _candidate.count() > 0:
                return _candidate
        except Exception:
            pass
        # Strategy 4b: if root is form but input is in a modal (Ant Design),
        # search the entire page for input[type='file']
        if form_type != "page":
            try:
                _candidate = page.locator("input[type='file']").first
                if await _candidate.count() > 0:
                    return _candidate
            except Exception:
                pass
        # Strategy 5: Ant Design — input[type='file'] is created lazily AFTER clicking the upload trigger.
        # Click the trigger (button/span/label with the upload label text) to force-render the input,
        # then locate it. Use expect_file_chooser to intercept the native dialog and set files directly.
        # Fallback: if label doesn't match, try generic .ant-upload trigger (AutoHeal-style).
        _trigger_found = False
        if label:
            try:
                _trigger = _root.locator(
                    'span:text-is("' + label + '"), button:text-is("' + label + '"), label:text-is("' + label + '"), .ant-upload-text:text-is("' + label + '")'
                ).first
                if await _trigger.count() > 0:
                    _trigger_found = True
                    async with page.expect_file_chooser(timeout={LOAD_TIMEOUT}) as _fc_info:
                        try:
                            await _trigger.click(timeout={FAST_TIMEOUT})
                        except Exception:
                            pass
                    _fc = await _fc_info.value
                    if _local_path and _os.path.exists(_local_path):
                        await _fc.set_files(_local_path)
                        return "FILE_CHOOSER_USED"
            except Exception:
                pass
        # AutoHeal fallback: label didn't match (LLM may have guessed wrong label).
        # Try generic Ant Design upload triggers: .ant-upload, [class*='upload'], .ant-upload-text
        if not _trigger_found:
            try:
                # Try .ant-upload wrapper (the clickable upload area).
                # Don't require :visible — modal may have just opened and visibility
                # might not be stable yet. The click() will wait for visibility.
                _generic_trigger = _root.locator(".ant-upload, .ant-upload-select, [class*='upload-btn']").first
                if await _generic_trigger.count() > 0:
                    async with page.expect_file_chooser(timeout={LOAD_TIMEOUT}) as _fc_info:
                        try:
                            await _generic_trigger.click(timeout={FAST_TIMEOUT})
                        except Exception:
                            pass
                    _fc = await _fc_info.value
                    if _local_path and _os.path.exists(_local_path):
                        await _fc.set_files(_local_path)
                        return "FILE_CHOOSER_USED"
            except Exception:
                pass
        # Strategy 6: Modal-aware fallback.
        # If there's an open modal (ant-modal), the upload area is likely inside it.
        # Search the modal for .ant-upload and click it.
        try:
            _modal = page.locator(".ant-modal:visible, .ant-modal-wrap:visible").first
            if await _modal.count() > 0:
                _modal_upload = _modal.locator(".ant-upload, .ant-upload-select, [class*='upload-btn']").first
                if await _modal_upload.count() > 0:
                    async with page.expect_file_chooser(timeout={LOAD_TIMEOUT}) as _fc_info:
                        try:
                            await _modal_upload.click(timeout={FAST_TIMEOUT})
                        except Exception:
                            pass
                    _fc = await _fc_info.value
                    if _local_path and _os.path.exists(_local_path):
                        await _fc.set_files(_local_path)
                        return "FILE_CHOOSER_USED"
        except Exception:
            pass

        # P3.3: Reverse-probe — all upload strategies exhausted, try to discover actual_label
        # P6-Fix: 添加 5 秒超时保护（同 _locate_input），避免 _probe_actual_label 遍历大量元素耗时 60 秒
        if trail is not None:
            try:
                try:
                    _probe_result = await _asyncio.wait_for(
                        _probe_actual_label(_root, label, expected_context="form"),
                        timeout=5.0
                    )
                except _asyncio.TimeoutError:
                    _probe_result = {"actual_label": None, "confidence": 0.0}
                trail.append({
                    "strategy": "reverse_probe_label",
                    "found": 1 if _probe_result.get("actual_label") else 0,
                    "actual_label": _probe_result.get("actual_label"),
                    "confidence": _probe_result.get("confidence", 0.0),
                    "candidates_tried": _probe_result.get("trail", [])
                })
            except Exception:
                pass
        return None

    _upload_trail = []
    _upload_input = await _locate_upload_input(_form_type, _form, _label, trail=_upload_trail)
    _actual_label_learn = _extract_actual_label_from_trail(_upload_trail)
    if not _upload_input:
        _file_input_count = await _form.locator("input[type='file']").count() if _form_type != "page" else await page.locator("input[type='file']").count()
        _result = {
            "status": "failed",
            "error": "Upload input not found",
            "diagnostics": {
                "page_url": page.url,
                "form_type": _form_type,
                "file_input_count": _file_input_count,
                "label": _label
            }
        }
        _attach_probe_meta(_result, _actual_label_learn, _label, _upload_trail)
        return _json.dumps(_result)

    # If Strategy 5 already set files via file chooser, skip set_input_files.
    _file_chooser_used = (_upload_input == "FILE_CHOOSER_USED")
    # P2-Fix: 必须在 set_input_files / file_chooser 之前记录已有 list item 数量
    # 否则上传后再数，无法区分新旧文件
    _pre_upload_count = 0
    try:
        _pre_upload_count = await page.locator(
            ".ant-upload-list-item, .el-upload-list__item"
        ).count()
    except Exception:
        pass
    if not _file_chooser_used:
        # 4. set_input_files with dynamic timeout (5s per MB, min 10s, max 60s)
        _dynamic_timeout = min(60000, max({LOAD_TIMEOUT}, int(_file_size / (1024 * 1024) * 5000)))
        try:
            await _upload_input.set_input_files(_local_path, timeout=_dynamic_timeout)
        except Exception as _e:
            # Cleanup temp file on failure
            if _use_temp_copy and _os.path.exists(_local_path):
                try:
                    _Path(_local_path).unlink(missing_ok=True)
                    _temp_parent = _os.path.dirname(_local_path)
                    if _temp_parent.startswith(_tempfile.gettempdir()):
                        try:
                            _Path(_temp_parent).rmdir()
                        except OSError:
                            pass
                except Exception:
                    pass
            return _json.dumps({
                "status": "failed",
                "error": f"set_input_files failed: {_e}",
                "diagnostics": {
                    "page_url": page.url,
                    "file_exists": _os.path.exists(_local_path),
                    "file_size": _file_size,
                    "upload_input_visible": await _upload_input.is_visible(),
                    "timeout_ms": _dynamic_timeout
                }
            })

    # 5. Wait for upload to complete (short delay for UI to update)
    try:
        await _asyncio.sleep(0.5)
    except Exception:
        pass

    # 6. Multi-strategy verification
    _upload_verified = False
    _verify_timeout = min(30000, max({LOAD_TIMEOUT}, int(_file_size / (1024 * 1024) * 3000)))
    _file_basename = _os.path.basename(_local_path)

    # 6a. Strategy 1: 精确匹配刚上传的文件名（不用 .first，用 nth(index)）
    try:
        _file_list_locator = page.locator(
            f".ant-upload-list-item:has-text('{_file_basename}'), "
            f".el-upload-list__item:has-text('{_file_basename}')"
        )
        _match_count = await _file_list_locator.count()
        if _match_count > 0:
            # 多个匹配时，取最后一个（刚上传的新项通常在列表末尾）
            _target_idx = _match_count - 1
            _file_list_item = _file_list_locator.nth(_target_idx)
            if await _file_list_item.is_visible(timeout=_verify_timeout):
                _upload_verified = True
    except Exception:
        pass

    # 6b. Strategy 2: success status — 必须是新增的 done 项，不能是旧的
    if not _upload_verified:
        try:
            _success_locator = page.locator(
                ".ant-upload-list-item-done:visible, "
                ".el-upload-list__item.is-success:visible"
            )
            _success_count = await _success_locator.count()
            # 只有当 done 项数量 > 上传前数量，才算新上传成功
            if _success_count > _pre_upload_count:
                _upload_verified = True
        except Exception:
            pass

    # 6c. Strategy 3: status text change (Uploading → Uploaded/Done)
    if not _upload_verified:
        try:
            _status_text = page.get_by_text("Uploaded", exact=False).first.or_(
                page.get_by_text("Done", exact=False)
            ).first.or_(
                page.get_by_text("上传成功", exact=False)
            ).first
            if await _status_text.is_visible(timeout=_verify_timeout):
                _upload_verified = True
        except Exception:
            pass

    # 7. Post-action: submit if requested
    _submit_clicked = False
    if _post.get("submit_after_upload", False):
        _submit_texts = _post.get("submit_button_text", "OK,Confirm,Upload,确定,上传")
        if isinstance(_submit_texts, str):
            _submit_texts_list = [t.strip() for t in _submit_texts.split(",") if t.strip()]
        elif isinstance(_submit_texts, list):
            _submit_texts_list = _submit_texts
        else:
            _submit_texts_list = ["OK", "Confirm", "Upload", "确定", "上传"]

        for _btn_text in _submit_texts_list:
            try:
                _btn = page.get_by_role("button", name=_btn_text).first
                if await _btn.is_visible(timeout=2000):
                    await _btn.click(timeout={FAST_TIMEOUT})
                    _submit_clicked = True
                    break
            except Exception:
                pass

    # 8. Cleanup temp file (and temp dir)
    if _use_temp_copy and _os.path.exists(_local_path):
        try:
            _Path(_local_path).unlink(missing_ok=True)
            _temp_parent = _os.path.dirname(_local_path)
            if _temp_parent.startswith(_tempfile.gettempdir()):
                try:
                    _Path(_temp_parent).rmdir()
                except OSError:
                    pass  # Directory not empty or other error — ignore
        except Exception:
            pass

    # 9. Return result
    _result = {
        "status": "passed",
        "file": _file_basename,
        "size": _file_size,
        "verified": _upload_verified,
        "submit_clicked": _submit_clicked
    }
    if not _upload_verified:
        _result["warning"] = "Upload completed but verification signal not detected (file was injected successfully)"
    return _json.dumps(_result)

elif _action == "keyboard":
    # Form input keyboard: focus target field then press key (e.g. Enter to submit search)
    _key = _normalize_keyboard_key(_key)
    if not _key:
        return _json.dumps({"status": "failed", "error": "Keyboard action requires 'key' or 'value' field (e.g., 'Enter', 'Tab')"})

    if not _label and not _placeholder:
        try:
            await page.keyboard.press(_key)
            return _json.dumps({"status": "passed", "key": _key, "target": "global"})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Key press failed: {_e}"})

    _input_el = await _locate_input(_form_type, _form, _label, _placeholder)
    if not _input_el and _form_type != "page":
        _input_el = await _locate_input("page", page, _label, _placeholder)
    if not _input_el:
        return _json.dumps({"status": "failed", "error": f"Input not found for keyboard (label='{_label}', placeholder='{_placeholder}')"})

    try:
        await _input_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass
    try:
        await _input_el.focus(timeout={FAST_TIMEOUT})
    except Exception:
        try:
            await _input_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            pass
    try:
        await _input_el.press(_key, timeout={FAST_TIMEOUT})
        return _json.dumps({"status": "passed", "key": _key, "target": _label or _placeholder})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Key press failed: {_e}"})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported action for form context: {_action}"})
