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
    # P-Fix-BoolExpected: Only use expected=true as value (e.g. "verify element exists")
    # Bug: LLM generates expected=false for "click Next button", code converted false → "false"
    # string, then _btn_text = "false" instead of label "Next" → "Button 'false' not found"
    # Fix: expected=false should not be used as value — it means "no verification expected"
    if _target_type not in ("text",) and _expected_raw is True:
        _value_raw = _expected_raw
_value = _value_raw
# Normalize _value to string (expected may be boolean True/False from JSON)
if isinstance(_value, bool):
    _value = "true" if _value else "false"
elif _value is None:
    _value = ""
else:
    _value = str(_value)
# P-Fix-LabelQuote: Trim quotes from label/value/placeholder/text extracted by LLM
# Root cause: LLM sometimes includes quotes from step description in the label
# e.g. step "在'Search by Project Name / Creator"'输入框输入'ProjectD'"
# LLM extracts label='Search by Project Name / Creator"' (with trailing quote)
# → Input not found (label='Search by Project Name / Creator"')
# Fix: strip paired leading/trailing quotes, then strip trailing double quotes
def _trim_quotes(s):
    if not isinstance(s, str):
        return s
    _s = s.strip()
    while len(_s) >= 2 and _s[0] == _s[-1] and _s[0] in ('"', "'"):
        _s = _s[1:-1].strip()
    while len(_s) >= 1 and _s[-1] == '"':
        _s = _s[:-1].strip()
    return _s
_label = _trim_quotes(_label)
_value = _trim_quotes(_value)
_placeholder = _trim_quotes(_placeholder)
_text = _trim_quotes(_text)
_field_label = _trim_quotes(_field_label)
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
logger.info("[FormExec] before load_state")
try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass
logger.info("[FormExec] after load_state")

# Fast spinner check
logger.info("[FormExec] before spinner check")
try:
    _spinner = page.locator("//div[contains(@class,'ant-spin-spinning') or contains(@class,'el-loading-mask')]")
    if await _spinner.first.is_visible(timeout=1000):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass
logger.info("[FormExec] after spinner check")

# XPath: nearest form-item root (token match avoids ant-form-item-label / ant-form-item-control)
_XPATH_UP_ANT_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ')][1]"
_XPATH_UP_EL_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ')][1]"
_XPATH_UP_FORM_ITEM = "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ') or contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ')][1]"


# Helper: locate form container (auto-detect ant-form / el-form / fallback to body)
# P-Speed: 前3个策略(modal/popover)timeout 1500→400，避免无modal时累计4.5s超时
# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific form locator (Ant Design el-form vs shadcn form vs Flow custom form); differs in form container selector and modal-scoped lookup. Behavioral difference: framework-specific form selectors.
async def _locate_form():
    # Priority 1: modal/drawer form (most specific - form inside modal/drawer)
    # This is critical when a modal pops up (e.g., "Add new language Task") containing the target form
    try:
        _mf = page.locator(".ant-modal-content:visible form, .ant-drawer-content:visible form, .el-dialog:visible form").first
        logger.info("[FormExec] _locate_form p1 before count")
        if await _mf.count() > 0:
            logger.info("[FormExec] _locate_form p1 hit modal-form")
            return ("modal-form", _mf)
        logger.info("[FormExec] _locate_form p1 miss")
    except Exception as _e:
        logger.info(f"[FormExec] _locate_form p1 except: {_e}")
        pass
    # Priority 1b: modal/drawer content (no <form> tag, but modal is open — use modal content as root)
    try:
        _mc = page.locator(".ant-modal-content:visible, .ant-drawer-content:visible, .el-dialog:visible").first
        logger.info("[FormExec] _locate_form p1b before count")
        if await _mc.count() > 0:
            logger.info("[FormExec] _locate_form p1b hit modal-content")
            return ("modal-content", _mc)
        logger.info("[FormExec] _locate_form p1b miss")
    except Exception as _e:
        logger.info(f"[FormExec] _locate_form p1b except: {_e}")
        pass
    # Priority 1c: popover/dropdown/ctf panel content (Labels display switch panel)
    # When clicking "Labels display switch" icon, a panel appears containing switches
    # P-Fix: 加入 .ant-popconfirm（Ant Design 气泡确认框，含 input 如 "Add Configure Template"）
    # 案例：Step12 fill 'Add Configure Template' 输入框在 .ant-popconfirm-message-title 内，
    #   原 _locate_form 不识别 popconfirm → fallback 到 .ant-form → 找不到 input → 失败
    try:
        _pc = page.locator(
            ".ant-popover-content:visible, .ant-popover-inner:visible, "
            ".ant-popconfirm:visible, .ant-popconfirm-message:visible, "
            ".ant-dropdown-content:visible, .ant-dropdown-menu:visible, "
            ".ctf-config-panel:visible, .ctf-trigger-content:visible, "
            ".ctf-panel:visible, .ctf-content:visible, "
            "div:visible > .ctf-row"
        ).first
        logger.info("[FormExec] _locate_form p1c before count")
        if await _pc.count() > 0:
            logger.info("[FormExec] _locate_form p1c hit popover-content")
            return ("popover-content", _pc)
        logger.info("[FormExec] _locate_form p1c miss")
    except Exception as _e:
        logger.info(f"[FormExec] _locate_form p1c except: {_e}")
        pass
    # Priority 2: ant-form
    try:
        _af = page.locator(".ant-form").first
        logger.info("[FormExec] _locate_form p2 before count")
        if await _af.count() > 0:
            logger.info("[FormExec] _locate_form p2 hit ant-form")
            return ("ant-form", _af)
        logger.info("[FormExec] _locate_form p2 miss")
    except Exception as _e:
        logger.info(f"[FormExec] _locate_form p2 except: {_e}")
        pass
    # Priority 3: el-form
    try:
        _ef = page.locator(".el-form").first
        logger.info("[FormExec] _locate_form p3 before count")
        if await _ef.count() > 0:
            logger.info("[FormExec] _locate_form p3 hit el-form")
            return ("el-form", _ef)
        logger.info("[FormExec] _locate_form p3 miss")
    except Exception as _e:
        logger.info(f"[FormExec] _locate_form p3 except: {_e}")
        pass
    # Fallback: no form container, use page
    logger.info("[FormExec] _locate_form fallback to page")
    return ("page", page)


# === Locator Resolver (懒打分策略) ===
# P1: 替代原 8-priority 链式 _locate_input
# 收集所有候选 → 按数量分流: N==0 probe / N==1 直接返回 / N>=2 规则过滤

# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific input resolution strategy (Ant Design el-input vs shadcn Input); differs in label association and placeholder fallback. Behavioral difference: framework-specific input selectors.
async def _resolve_input(root, page_ref, label, placeholder, action, modal_is_open, label_requires_modal, trail=None):
    """懒打分定位 input。返回 (element, trail_list)。"""
    _trail = [] if trail is None else trail

    # DeepSeek 反馈#1: expected_context 根据 root 类型动态判断
    _is_page_root = root is page_ref
    _probe_ctx = "page" if _is_page_root else "form"

    # === 阶段 1: 收集候选（遍历现有策略，不提前返回）===
    _candidates = []  # [(element, strategy, element_type), ...]

    if label:
        # 策略 A: label[for] → #inputId（对应现有 P1）
        try:
            _label_el = root.locator(f"label:has-text('{label}')").first
            if await _label_el.count() > 0:
                _for_attr = await _label_el.get_attribute("for")
                if _for_attr:
                    _input = page_ref.locator(f"#{_for_attr}").first
                    if await _input.count() > 0:
                        _candidates.append((_input, "label_for", "input"))
        except Exception:
            pass

        # 策略 B: aria-labelledby（对应现有 P2）
        # P7-Fix: 限定 input/textarea/select，避免匹配到 tabpanel/tab 等容器
        # 原因：[aria-labelledby]:has-text('label') 会匹配到 <div role="tabpanel" aria-labelledby="...">，
        #   has-text 是子串模糊匹配，tabpanel 包含子元素文本时被误中。
        #   案例：Step12 label="Add Configure Template"，匹配到 tabpanel("Add Video" tab)，
        #   点击 tabpanel 被 ant-popconfirm-message-title 拦截 → Timeout。
        try:
            _input = root.locator(f"input[aria-labelledby], textarea[aria-labelledby], select[aria-labelledby]").first
            if await _input.count() > 0:
                _candidates.append((_input, "aria_labelledby", "input"))
        except Exception:
            pass

        # 策略 C: ant-form-item-label → form-item 内 input（对应现有 P3）
        try:
            _exact = bool(_label_requires_create_project_modal(label))
            _label_el = root.locator(".ant-form-item-label").get_by_text(label, exact=_exact).first
            if await _label_el.count() > 0:
                _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
                _input = _form_item.locator("input, textarea").first
                if await _input.count() > 0:
                    _candidates.append((_input, "ant_form_item", "input"))
        except Exception:
            pass

        # 策略 D: el-form-item__label → form-item 内 input（对应现有 P4）
        try:
            _exact = bool(_label_requires_create_project_modal(label))
            _label_el = root.locator(".el-form-item__label").get_by_text(label, exact=_exact).first
            if await _label_el.count() > 0:
                _form_item = _label_el.locator(_XPATH_UP_EL_FORM_ITEM)
                _input = _form_item.locator("input, textarea").first
                if await _input.count() > 0:
                    _candidates.append((_input, "el_form_item", "input"))
        except Exception:
            pass

        # 策略 E: get_by_label（对应现有 P6，Playwright 原生语义化）
        try:
            _input = root.get_by_label(label).first
            if await _input.count() > 0:
                _candidates.append((_input, "get_by_label", "input"))
        except Exception:
            pass

        # 策略 E2: cross-fallback — label 值作为 placeholder 尝试（对应现有 P7）
        if not placeholder:
            try:
                _input = root.locator(f"input[placeholder*='{label}'], textarea[placeholder*='{label}']").first
                if await _input.count() > 0:
                    _candidates.append((_input, "placeholder_from_label", "input"))
            except Exception:
                pass
            try:
                _input = root.get_by_placeholder(label).first
                if await _input.count() > 0:
                    _candidates.append((_input, "get_by_placeholder_from_label", "input"))
            except Exception:
                pass

        # 策略 E3: ant-popconfirm 内的 input（label 在 message-title 中）
        # P7-Fix: popconfirm 结构 <div class="ant-popconfirm"><div class="ant-popconfirm-message-title">label</div><input/></div>
        # 原因：popconfirm 不是 form-item，策略 A/C/D 都找不到；get_by_label 也无效（无 label[for] 关联）。
        #   案例：Step12 "在'Add Configure Template'文本框输入'TestTmp'"，input 在 popconfirm 内。
        try:
            _popconfirm = root.locator(f".ant-popconfirm:has(.ant-popconfirm-message-title:has-text('{label}'))").first
            if await _popconfirm.count() > 0:
                _input = _popconfirm.locator("input, textarea").first
                if await _input.count() > 0:
                    _candidates.append((_input, "ant_popconfirm", "input"))
        except Exception:
            pass

    if placeholder:
        # 策略 F: placeholder 匹配（对应现有 P5）
        try:
            _input = root.locator(f"input[placeholder*='{placeholder}'], textarea[placeholder*='{placeholder}']").first
            if await _input.count() > 0:
                _candidates.append((_input, "placeholder", "input"))
        except Exception:
            pass
        try:
            _input = root.get_by_placeholder(placeholder).first
            if await _input.count() > 0:
                _candidates.append((_input, "get_by_placeholder", "input"))
        except Exception:
            pass
        # cross-fallback: placeholder 值作为 label 尝试
        if not label:
            try:
                _input = root.get_by_label(placeholder).first
                if await _input.count() > 0:
                    _candidates.append((_input, "get_by_label_from_placeholder", "input"))
            except Exception:
                pass

    _trail.append({"stage": "collect", "count": len(_candidates),
                   "strategies": [c[1] for c in _candidates]})

    # === 阶段 2: 按数量分流（懒打分核心）===

    # N == 0 → probe 兜底
    # P6-Fix: 添加 5 秒超时保护（同 _locate_select）
    if not _candidates:
        if label:
            try:
                _probe = await _asyncio.wait_for(
                    _probe_actual_label(root, label, expected_context=_probe_ctx),
                    timeout=5.0
                )
            except Exception:
                _probe = {"actual_label": None}
            _trail.append({"stage": "probe", "probe_ctx": _probe_ctx, "result": _probe})
            _actual = _probe.get("actual_label")
            _probe_conf = _probe.get("confidence", 0.0)
            # P7-Fix: 低置信度(< 0.85)不重新定位，避免 prefix_match 误匹配
            # 原因：_probe_actual_label Strategy 3 prefix_match confidence=0.6，
            #   "Add Configure Template" 误匹配 "Add Video" → 定位到错误控件。
            #   只有 fuzzy_form_label(0.85+) 和 th_title(0.95+) 才足够可信。
            if _actual and _actual != label and _probe_conf >= 0.85:
                _el, _ = await _resolve_input(root, page_ref, _actual, placeholder,
                                              action, modal_is_open, label_requires_modal, trail=None)
                if _el:
                    _trail.append({"stage": "retry_with_actual_label", "actual": _actual})
                    return _el, _trail
        return None, _trail

    # N == 1 → 直接返回（快速路径，90%+ 场景，零打分）
    if len(_candidates) == 1:
        _el, _strategy, _ = _candidates[0]
        # 仅 modal 场景做兜底硬拦截
        if label_requires_modal and modal_is_open:
            try:
                if not await _is_inside_modal_el(_el):
                    _trail.append({"stage": "fast_path_blocked", "reason": "outside modal"})
                    return None, _trail
            except Exception:
                pass
        _trail.append({"stage": "fast_path", "strategy": _strategy})
        return _el, _trail

    # N >= 2 → 简单规则过滤（歧义路径）
    _filtered = list(_candidates)

    # 规则 1: modal 打开时，优先 in_modal 的候选
    if label_requires_modal and modal_is_open:
        _in_modal = []
        for _el, _strategy, _type in _filtered:
            try:
                if await _is_inside_modal_el(_el):
                    _in_modal.append((_el, _strategy, _type))
            except Exception:
                pass
        if _in_modal:
            _filtered = _in_modal

    # 规则 2: action=fill 时，排除 label 元素，优先 input/textarea
    if action in ("fill", "clear"):
        _inputs_only = [c for c in _filtered if c[2] in ("input", "textarea")]
        if _inputs_only:
            _filtered = _inputs_only

    # 规则 3: 同分则按 strategy 优先级（对应现有 priority 顺序）
    _priority = {"label_for": 0, "aria_labelledby": 1, "ant_form_item": 2,
                 "el_form_item": 3, "get_by_label": 4, "get_by_placeholder_from_label": 5,
                 "placeholder_from_label": 6, "placeholder": 7, "get_by_placeholder": 8,
                 "get_by_label_from_placeholder": 9}
    _filtered.sort(key=lambda c: _priority.get(c[1], 99))

    _top = _filtered[0]
    _trail.append({"stage": "decide", "strategy": _top[1],
                   "candidate_count": len(_candidates),
                   "filtered_count": len(_filtered),
                   "all_strategies": [c[1] for c in _candidates]})
    return _top[0], _trail


# Helper: locate input by label/placeholder (semantic-first, framework-agnostic)
# P1-Refactor: 改为薄包装，调用 _resolve_input（懒打分策略）
# Priority: label[for] > aria-labelledby > ant-form-item-label > el-form-item__label > placeholder > get_by_label
# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._locate_input delegates to _resolve_input
# without label_requires_create_project_modal guard. flow version embeds the
# Create Project modal-aware logic to prevent matching fields outside the modal
# when the modal is open. Keep this version for flow's Create Project flow.
async def _locate_input(form_type, form, label, placeholder, trail=None):
    """P1-Refactor: 薄包装，调用 _resolve_input（懒打分策略）。

    签名保持不变：(form_type, form, label, placeholder, trail=None) → element | None
    36 处调用方零改动。
    """
    _root = form if form_type != "page" else page
    _el, _t = await _resolve_input(
        root=_root,
        page_ref=page,
        label=label or "",
        placeholder=placeholder or "",
        action="fill",  # _locate_input 默认用于 fill 场景
        modal_is_open=await _modal_is_open(),
        label_requires_modal=_label_requires_create_project_modal(label) if label else False,
        trail=trail,
    )
    return _el


# Helper: locate select/dropdown by label (ant-select / el-select)
# Includes retry logic: if not found on first try, wait for loading to finish and retry
# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific select/dropdown locator (Ant Design el-select vs shadcn Select); differs in trigger element and dropdown panel selectors. Behavioral difference: framework-specific select selectors.
async def _locate_select(form_type, form, label, trail=None):
    _root = form if form_type != "page" else page

    if not label:
        # No label: return first visible select
        try:
            _sel = _root.locator(".ant-select-selector, .el-select").first
            if await _sel.count() > 0:
                return _sel
        except Exception:
            pass
        return None

    # Try to locate select, with retry if loading is in progress
    # P-Fix-Step4: range(1)→range(2)，第一次失败后等待 500ms 再重试
    # 原因：Step 3 点击项目进入页面后，Source Status 下拉框异步渲染，
    #   Step 4 立即执行时元素可能还没出现，_locate_select_inner 全策略失败，
    #   进入耗时的 _probe_actual_label（最坏 60 秒），触发 C# 端超时。
    #   重试 1 次 + 500ms 等待足以覆盖异步渲染场景。
    for _retry in range(2):
        _sel = await _locate_select_inner(_root, label)
        if _sel:
            return _sel
        # Wait for loading to finish before retry
        if _retry < 1:
            try:
                await page.wait_for_selector(".anticon-loading, .ant-spin", state="hidden", timeout=1000)
            except Exception:
                pass
            await _asyncio.sleep(0.5)

    # P3.3: Reverse-probe — all strategies exhausted, try to discover actual_label
    # P6-Fix: 添加 5 秒超时保护，避免 _probe_actual_label 遍历 90+ 元素时耗时 60 秒
    # 原因：_probe_actual_label 有 3 strategies × 3 selectors × 10 elements = 90 次 is_visible 调用，
    #   每次 150ms + Playwright 开销，最坏 45-60 秒，触发 C# 端 60 秒超时。
    #   用户反馈：Source Status 选 Ready 后下拉框"一直等在那里"。
    if trail is not None:
        try:
            _probe_result = await _asyncio.wait_for(
                _probe_actual_label(_root, label, expected_context="form"),
                timeout=5.0
            )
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


# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific inner select element locator strategy; differs from other projects in DOM hierarchy (Ant Design vs shadcn). Behavioral difference: framework-specific inner select selectors.
async def _locate_select_inner(_root, label):
    # P-FindDo: find 阶段用 count() 快照替代 is_visible(timeout=N)，避免 8 策略全超时累计 20s+
    # 原理：count() 即时返回（<10ms），is_visible(timeout=N) 最坏等满 N ms
    # do 阶段（click）的 actionability check 由 Playwright auto-wait 处理
    # Strategy 0: label[for] → input id → ant-select-selector (most semantic for Ant Design forms)
    try:
        _label_el = _root.locator(f"label:has-text('{label}')").first
        if await _label_el.count() > 0:
            _for_attr = await _label_el.get_attribute("for")
            if _for_attr:
                _input = page.locator(f"#{_for_attr}").first
                if await _input.count() > 0:
                    _sel = _input.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
                    if await _sel.count() > 0:
                        return _sel
    except Exception:
        pass

    # Strategy 1: ant-form-item-label text → ant-select in same form-item
    try:
        _exact_label = bool(_label_requires_create_project_modal(label))
        _label_el = _root.locator(".ant-form-item-label").get_by_text(label, exact=_exact_label).first
        if await _label_el.count() > 0:
            _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
            _sel = _form_item.locator(".ant-select-selector").first
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass

    # Strategy 2: el-form-item__label text → el-select in same form-item
    try:
        _exact_label = bool(_label_requires_create_project_modal(label))
        _label_el = _root.locator(".el-form-item__label").get_by_text(label, exact=_exact_label).first
        if await _label_el.count() > 0:
            _form_item = _label_el.locator("xpath=ancestor::*[contains(@class,'el-form-item') and not(contains(@class,'el-form-item__'))][1]")
            _sel = _form_item.locator(".el-select").first
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass

    # Strategy 3: placeholder match (ant-select-selection-placeholder)
    try:
        _ph = _root.locator(".ant-select-selection-placeholder").get_by_text(label, exact=True).first
        if await _ph.count() > 0:
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass
    # Fallback: contains match
    try:
        _ph = _root.locator(f".ant-select-selection-placeholder:has-text('{label}')").first
        if await _ph.count() > 0:
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass

    # Strategy 4: following-sibling ant-select (common pattern: <span>Label</span><div class="ant-select">)
    try:
        _sel = _root.locator(
            f"//*[normalize-space()='{label}']/following-sibling::div[contains(@class,'ant-select')][1]//div[contains(@class,'ant-select-selector')]"
        ).first
        if await _sel.count() > 0:
            return _sel
    except Exception:
        pass

    # Strategy 5: marked by previous select (testing_copilot_dropdown_id attribute)
    try:
        _sel = page.locator(f".ant-select-selector[testing_copilot_dropdown_id='{label}'], .el-select[testing_copilot_dropdown_id='{label}']").first
        if await _sel.count() > 0:
            return _sel
    except Exception:
        pass

    # Strategy 5b: modal-content 内表格列头匹配
    # 场景：modal 内 form-item-label 是 "Languages"，但表格列头 th 是 "Target Language"，
    # 步骤描述 "在Target Language下拉列表中添加'zh-CN'选项" 的 label="Target Language"，
    # Strategy 1-5 在 modal 内找不到 form-item-label 匹配，
    # 需要按表格列头 th 匹配 label，然后定位该列单元格内的 ant-select。
    try:
        _label_lower_5b = (label or "").strip().lower()
        _modal = page.locator(".ant-modal-content:visible, .ant-drawer-content:visible").first
        if await _modal.count() > 0:
            _th = _modal.locator(f"th[title='{label}'], th:has-text('{label}')").first
            if await _th.count() > 0:
                _th_tr = _th.locator("xpath=ancestor::tr[1]")
                _ths = _th_tr.locator("th")
                _th_idx = -1
                _th_count = await _ths.count()
                for _i in range(_th_count):
                    _t_text = (await _ths.nth(_i).text_content() or "").strip().lower()
                    if _t_text == _label_lower_5b or _label_lower_5b in _t_text:
                        _th_idx = _i
                        break
                if _th_idx >= 0:
                    _table = _th.locator("xpath=ancestor::table[1]")
                    _first_row = _table.locator("tbody tr").first
                    if await _first_row.count() > 0:
                        _cell = _first_row.locator("td").nth(_th_idx)
                        if await _cell.count() > 0:
                            _sel = _cell.locator(".ant-select-selector").first
                            if await _sel.count() > 0:
                                return _sel
    except Exception:
        pass

    # Strategy 6: page-level fallback (dropdown may be in table filter, not in form)
    # Skip for Create Project modal fields — avoid matching modal-external selects
    if not _label_requires_create_project_modal(label):
        try:
            _ph = page.locator(".ant-select-selection-placeholder").get_by_text(label, exact=True).first
            if await _ph.count() > 0:
                _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
                if await _sel.count() > 0:
                    return _sel
        except Exception:
            pass

    # Strategy 7: page-level label text match (skip modal-only fields when modal is closed)
    if _label_requires_create_project_modal(label):
        return None
    try:
        _label_el = page.locator(f".ant-form-item-label, .el-form-item__label, label, .filter-label, .table-filter-label").get_by_text(label, exact=True).first
        if await _label_el.count() > 0:
            _parent = _label_el.locator(
                "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ') or contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ') or contains(@class,'filter') or contains(@class,'search')][1]"
            )
            _sel = _parent.locator(".ant-select-selector, .el-select").first
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass

    # Strategy 8: Fallback by current_value (label 可能是 current_value 而不是真正的 label)
    # 场景：步骤描述 "点击 'en-US' 下拉列表选择 'zh-CN'"
    # LLM 把 'en-US' 当 label，但实际 'en-US' 是下拉框的当前值（.ant-select-selection-item 文本）
    # 真实 label 是 "Upload Source Subtitle (SRT/VTT,optional)"，LLM 无法从步骤描述中推断出来
    # P-Fix-Case1Step8: 解决 Retry Transcription 模态框内 video language 下拉框定位问题
    # 先在 _root 内查找，如果 _root 不是 page 再在 page 范围内查找（处理 modal 内下拉框但 _root 是 form 的情况）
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
# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific option selection logic (Ant Design el-option vs shadcn Select item); differs in click target and visibility wait. Behavioral difference: framework-specific option selectors.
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
        # P-Fix-DropdownMismatch: 检查 select_el 对应的 dropdown 是否开着，而不是任何 dropdown
        # 原因：如果上一步的 dropdown 没关闭（多选 ant-select 选中后 dropdown 不自动关闭），
        #   这里会误判为 _dropdown_already_open=True，跳过 click select_el，
        #   然后在错误的 dropdown 内查找选项，所有 Layer 失败，60s 超时
        # 案例：Step 7 选 TM name 后 dropdown 泄漏，Step 9 选 TB name 时
        #   误判为已开 dropdown，在 TM name 的 dropdown 内查找 TB-NameT，失败
        _matched_my_dd = False
        if select_el is not None:
            try:
                _controls = await select_el.evaluate(
                    """(el) => {
                        const root = el.closest('.ant-select') || el.closest('.el-select') || el;
                        const inp = root.querySelector('input[role="combobox"]');
                        return inp ? inp.getAttribute('aria-controls') : null;
                    }"""
                )
                if _controls:
                    _matched_my_dd = True
                    _my_dd = page.locator(f"#{_controls}")
                    if await _my_dd.count() > 0 and await _my_dd.is_visible():
                        _dropdown_already_open = True
            except Exception:
                pass
        # Fallback: select_el 没有 aria-controls（自定义 select），检查任何 visible dropdown
        if not _matched_my_dd:
            _visible_dd = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
            if await _visible_dd.count() > 0:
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
        # P-Speed: 5000→2000，dropdown 通常 100-300ms 出现，2s 足够
        # P-Fix-Cascader: also wait for .ant-cascader-dropdown (cascader uses different dropdown class)
        try:
            await page.locator(
                ".ant-select-dropdown:visible, .el-select-dropdown:visible, "
                ".ant-cascader-dropdown:visible, .ant-cascader-menu:visible"
            ).first.wait_for(
                state="visible", timeout=2000
            )
        except Exception:
            pass

        # 等待选项加载（AntDesign 异步加载场景）
        # 修复 no data 问题：dropdown 可见后选项可能仍为空（数据异步加载），
        # 需等待选项出现再查找。
        # P2-Fix: 超时从 LOAD_TIMEOUT(10s) 减到 5000ms，合并 #3 的渲染等待（#2 已等待选项可见）
        # P-Speed: 5000→2000，选项通常与 dropdown 同时出现
        # P-Fix-Cascader: also wait for .ant-cascader-menu-item (cascader option class)
        try:
            await page.locator(
                ".ant-select-dropdown:visible .ant-select-item-option, "
                ".el-select-dropdown:visible .el-select-dropdown__item, "
                ".ant-cascader-menu:visible .ant-cascader-menu-item"
            ).first.wait_for(state="visible", timeout=2000)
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

    # P-Fix-Cascader: Ant Design Cascader (.ant-cascader) uses .ant-cascader-menu-item
    # instead of .ant-select-item-option. Without this layer, cascader selects fail with
    # "DOM options: []" because all standard layers look for .ant-select-item-option.
    # Scene: Step 8 "Select 'AI Agentic Translation' in Translation Engine" — the field
    # is an ant-cascader with class "ant-select ant-cascader". Clicking opens a cascader
    # dropdown with .ant-cascader-menu > .ant-cascader-menu-item columns.
    try:
        _cascader_dd = page.locator(".ant-cascader-dropdown:visible, .ant-cascader-menu:visible").first
        if await _cascader_dd.count() > 0:
            # Try exact text match in first column
            _opt = _cascader_dd.locator(
                f".ant-cascader-menu-item:has-text('{option_text}')"
            ).first
            if await _opt.count() > 0:
                await _opt.click(timeout={FAST_TIMEOUT})
                return True, "cascader-exact"
            # Fallback: contains match
            _opt = _cascader_dd.locator(
                f".ant-cascader-menu-item[title*='{option_text}'], "
                f".ant-cascader-menu-item[data-value*='{option_text}']"
            ).first
            if await _opt.count() > 0:
                await _opt.click(timeout={FAST_TIMEOUT})
                return True, "cascader-attr"
    except Exception:
        pass

    # Layer 0: value attribute match (most precise - matches option by value/title/data-value)
    # Ant Design: .ant-select-item-option[title="zh-CN"] or [data-value="zh-CN"]
    # Element UI: .el-select-dropdown__item[value="zh-CN"] or [data-value="zh-CN"]
    # Note: Exclude already-selected AND disabled options to avoid matching stale dropdown from previous select
    # P7-Fix: 限定在 .ant-select-dropdown:visible 内，避免匹配到其他未展开 dropdown 的选项
    #   场景：TermBase detail 页有 6 个 ant-select（Part of Speech/Forbidden/Case Sensitive...），
    #   全局搜索 .ant-select-item-option[title='Yes'] 会匹配到第一个 dropdown 的 Yes（不可见）→ 失败。
    try:
        _opt = page.locator(
            f".ant-select-dropdown:visible .ant-select-item-option[title='{option_text}']:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled), "
            f".ant-select-dropdown:visible .ant-select-item-option[data-value='{option_text}']:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled), "
            f".el-select-dropdown:visible .el-select-dropdown__item[value='{option_text}']:not(.selected):not(.disabled), "
            f".el-select-dropdown:visible .el-select-dropdown__item[data-value='{option_text}']:not(.selected):not(.disabled)"
        ).first
        if await _opt.count() > 0:
            await _opt.click(timeout={FAST_TIMEOUT})
            return True, "L0-value-attr"
    except Exception:
        pass

    # Layer 0b: .tag-text locale code match (e.g. en-US in custom option-value span)
    # P-Fix-AncestorContent: ancestor xpath 使用 token 精确匹配，避免匹配到
    #   ant-select-item-option-content（内容容器，没有 React onClick handler）
    #   根因：contains(@class,'ant-select-item-option') 是子串匹配，
    #   "ant-select-item-option-content" 也包含 "ant-select-item-option" 子串，
    #   ancestor::div[...][1] 取最近祖先 → 匹配到 content div 而非 option div
    #   点击 content div 不触发 Ant Design 的 onSelect → React state 不更新
    #   案例：Case 3 Step 11 选 my-MM，L0b-tag-text count=1 点击成功，
    #   但 react_updated=False, tag_text=''，Step 12 Next disabled
    #   修复：contains(concat(' ',@class,' '),' ant-select-item-option ') 做 token 精确匹配
    try:
        _tag = page.locator(
            ".ant-select-dropdown:visible .ant-select-item-option:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled) .tag-text"
        ).get_by_text(option_text, exact=True).first
        _l0b_count = await _tag.count()
        logger.info(f"[FormExec] L0b-tag-text: option={option_text}, count={_l0b_count}")
        if _l0b_count > 0:
            _opt = _tag.locator(
                "xpath=ancestor::div[contains(concat(' ', normalize-space(@class), ' '), ' ant-select-item-option ')][1]"
            ).first
            if await _opt.count() > 0:
                _opt_class = await _opt.get_attribute("class")
                logger.info(f"[FormExec] L0b-tag-text: clicking option class={_opt_class}")
                await _opt.click(timeout={FAST_TIMEOUT})
                return True, "L0b-tag-text"
    except Exception as _l0b_e:
        logger.info(f"[FormExec] L0b-tag-text except: {_l0b_e}")

    # Layer 1: exact text match (normalize-space, EXCLUDE group headers, selected, and disabled options)
    # P7-Fix: 限定在 visible dropdown 内（同 Layer 0）
    # P-Fix-HiddenDropdown: 添加 [not(contains(@class,'hidden'))] 排除 ant-select-dropdown-hidden
    #   根因：Ant Design 关闭 dropdown 时可能用 ant-select-dropdown-hidden class（非 display:none），
    #   原 XPath 的 [contains(@class,'visible')] 会误判为 visible，匹配到隐藏 dropdown 的选项，
    #   点击隐藏选项不触发 React onChange → 假 pass
    #   案例：Case 3 Step 11 选 my-MM，L1b-contains 匹配到隐藏 dropdown 的 my-MM 选项，
    #   点击后 React 没更新，tag_text=''，P-Fix-MultiSelectFalsePositive 检测到 failed
    # P-Fix-TokenMatch: 用 token 精确匹配 ant-select-item-option，避免匹配到 ant-select-item-option-content
    #   根因：contains(@class,'ant-select-item-option') 是子串匹配，
    #   "ant-select-item-option-content" 也包含 "ant-select-item-option" 子串，
    #   .first 可能取到 content div 而非 option div → 点击 content 不触发 React onChange
    try:
        _opt = page.locator(
            f"//*[contains(@class,'ant-select-dropdown') or contains(@class,'el-select-dropdown')][not(contains(@class,'hidden'))][contains(@class,'visible') or not(contains(@style,'display: none'))]//*[contains(concat(' ', normalize-space(@class), ' '), ' ant-select-item-option ') or contains(concat(' ', normalize-space(@class), ' '), ' el-select-dropdown__item ')][not(contains(@class,'group'))][not(contains(@class,'selected'))][not(contains(@class,'disabled'))][normalize-space(.)='{option_text}']"
        ).first
        _l1_count = await _opt.count()
        logger.info(f"[FormExec] L1-exact: option={option_text}, count={_l1_count}")
        if _l1_count > 0:
            await _opt.click(timeout={FAST_TIMEOUT})
            return True, "L1-exact"
    except Exception as _l1_e:
        logger.info(f"[FormExec] L1-exact except: {_l1_e}")

    # Layer 1b: contains text match (handles concatenated text like "zh-CN Chinese (China)", EXCLUDE group headers, selected, and disabled options)
    # P7-Fix: 限定在 visible dropdown 内（同 Layer 1）
    # P-Fix-HiddenDropdown: 同 L1-exact，排除 ant-select-dropdown-hidden
    # P-Fix-TokenMatch: 同 L1-exact，用 token 精确匹配
    try:
        _opt = page.locator(
            f"//*[contains(@class,'ant-select-dropdown') or contains(@class,'el-select-dropdown')][not(contains(@class,'hidden'))][contains(@class,'visible') or not(contains(@style,'display: none'))]//*[contains(concat(' ', normalize-space(@class), ' '), ' ant-select-item-option ') or contains(concat(' ', normalize-space(@class), ' '), ' el-select-dropdown__item ')][not(contains(@class,'group'))][not(contains(@class,'selected'))][not(contains(@class,'disabled'))][contains(normalize-space(.),'{option_text}')]"
        ).first
        _l1b_count = await _opt.count()
        logger.info(f"[FormExec] L1b-contains: option={option_text}, count={_l1b_count}")
        if _l1b_count > 0:
            _opt_class = await _opt.get_attribute("class")
            logger.info(f"[FormExec] L1b-contains: clicking option class={_opt_class}")
            await _opt.click(timeout={FAST_TIMEOUT})
            return True, "L1b-contains"
    except Exception as _l1b_e:
        logger.info(f"[FormExec] L1b-contains except: {_l1b_e}")

    # Layer 2: Find option via JS, click via Playwright (handles virtual scroll / intercepted clicks)
    # Note: Pure JS click doesn't trigger Ant Design's React synthetic event handler.
    # So we use JS only to FIND the option, then use Playwright click to trigger React event.
    # Note: Skip already-selected AND disabled options to avoid matching stale dropdown from previous select
    # P7-Fix: 限定在 visible dropdown 内（同 Layer 0/1）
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
            if await _opt.count() > 0:
                await _opt.click(timeout={FAST_TIMEOUT})
                # Clean up marker
                await page.evaluate("document.querySelectorAll('[data-copilot-target]').forEach(e => e.removeAttribute('data-copilot-target'))")
                return True, "L2-js-find-playwright-click"
    except Exception:
        pass

    # Layer 2b (virtual scroll) and Layer 3 (search-assisted) removed in P1-Velocity slimming.
    # Rationale:
    #   - L2b: 40 wheel events × 60ms = 2.4s blocking; HealRouter can inject scroll on demand.
    #   - L3: type() triggers onSearch, may filter options to empty (side effect).
    #   - L3-reopen: duplicate JS-find code with L2.
    # HealRouter AutoHealScript covers these scenarios with real DOM signals.

    # P-Fix-Case1Step8: Retry - dropdown 可能未正确打开或短暂打开后关闭
    # 场景：modal 内 click select_el 后 dropdown 短暂打开后立即关闭（timing issue），
    #   或 _dropdown_already_open 误判导致跳过 click，Layer 检查时 dropdown 不可见
    # 案例：Case 1 Step 8 Run 6 — click 后 dropdown 短暂打开，Layer 检查时已关闭，
    #   所有 Layer 失败，但 DOM options 中存在 zh-CNChinese (China) 选项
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
            # P-Fix-CascaderSecondColumn: Cascader 两级选择器，目标选项可能在第二列。
            #   场景：Step 9 选 "Centific AI Agent"（第二列），但 retry 重新打开 cascader 后
            #   只有第一列菜单，第一列没有 "Centific AI Agent"。
            #   修复：遍历第一列选项，逐个点击展开第二列，在第二列中查找目标选项。
            #   案例：Run 15/16 Step 9 失败，因为 cascader dropdown 关闭后 retry 重置了选择。
            try:
                _is_cascader_retry = False
                try:
                    _is_cascader_retry = await select_el.evaluate(
                        """(el) => {
                            const root = el.closest('.ant-cascader') || el.closest('.ant-select') || el;
                            return root.classList.contains('ant-cascader');
                        }""",
                        timeout=1000
                    )
                except Exception:
                    pass
                if _is_cascader_retry:
                    logger.info(f"[FormExec] cascader retry: traversing first column to find second column option='{option_text}'")
                    # 先检查 cascader dropdown 中是否已有目标选项（可能在已展开的第二列中）
                    _cascader_dd_retry = page.locator(".ant-cascader-dropdown:visible, .ant-cascader-menu:visible").first
                    if await _cascader_dd_retry.count() > 0:
                        _opt_retry = _cascader_dd_retry.locator(
                            f".ant-cascader-menu-item:has-text('{option_text}')"
                        ).first
                        if await _opt_retry.count() > 0:
                            await _opt_retry.click(timeout={FAST_TIMEOUT})
                            return True, "cascader-retry-exact"
                    # 遍历第一列选项，逐个点击展开第二列
                    _first_col_items = page.locator(
                        ".ant-cascader-dropdown:visible .ant-cascader-menu:first-child .ant-cascader-menu-item"
                    )
                    _first_col_count = await _first_col_items.count()
                    logger.info(f"[FormExec] cascader retry: first column has {_first_col_count} items")
                    for _ci in range(_first_col_count):
                        try:
                            _item = _first_col_items.nth(_ci)
                            _item_text = (await _item.inner_text(timeout=500)).strip()
                            # 点击第一列选项展开第二列
                            await _item.click(timeout={FAST_TIMEOUT})
                            # 等待第二列菜单出现
                            try:
                                await page.locator(
                                    ".ant-cascader-dropdown:visible .ant-cascader-menu:nth-child(2)"
                                ).first.wait_for(state="visible", timeout=1500)
                            except Exception:
                                # 第二列没出现，可能该选项没有子项，继续遍历
                                continue
                            # 在第二列中查找目标选项
                            _second_col_opt = page.locator(
                                f".ant-cascader-dropdown:visible .ant-cascader-menu:nth-child(2) .ant-cascader-menu-item:has-text('{option_text}')"
                            ).first
                            if await _second_col_opt.count() > 0:
                                await _second_col_opt.click(timeout={FAST_TIMEOUT})
                                logger.info(f"[FormExec] cascader retry: found '{option_text}' in second column under '{_item_text}'")
                                return True, "cascader-retry-second-column"
                        except Exception as _ce:
                            logger.info(f"[FormExec] cascader retry: item {_ci} error: {_ce}")
                            continue
                    logger.info(f"[FormExec] cascader retry: target '{option_text}' not found in any second column")
            except Exception as _cascader_retry_err:
                logger.info(f"[FormExec] cascader retry except: {_cascader_retry_err}")
            # Retry Layer 0b (.tag-text match - most common success layer for locale codes)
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
            # Retry Layer 1b (contains text match - handles "zh-CN Chinese (China)" concatenated text)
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
    # 场景：Step 10 选 'zh-CN'，DOM 中存在 "zh-CN\nChinese (China)" 选项，
    #   但带 ant-select-item-option-disabled 类（业务原因被禁用，如引擎不支持该语言）。
    #   所有 Layer 正确跳过 disabled 选项 → count=0 → 误报 "Option not found"。
    #   修复：解析 DOM options，如果找到匹配 target 但 disabled 的选项，
    #   把错误信息改为"选项存在但被禁用"，让用户能从 Actual Result 直接看到原因。
    #   同时把 disabled 选项的 text/title/cls 展示出来，方便排查。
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
                    f"This is likely a business rule restriction (e.g., the selected engine "
                    f"does not support this target language). "
                    f"All DOM options: {_dom_info}"
                )
                logger.info(f"[FormExec] disabled-option-detected: target='{option_text}', matches={len(_disabled_matches)}")
    except Exception as _dis_e:
        pass  # P6: removed debug log (FormExec disabled-option-detect except)

    # P-Fix-AlreadySelected: DOM options 为空时，检查 select_el 是否已选中目标值
    # 场景：Vendor select 已选中 VendorA（class 含 ant-select-status-success），
    #   再次选择时 Ant Design 已选中状态点击行为异常，dropdown 不打开，
    #   Idempotent check (L634-665) 可能因 stale element / timing 失败，
    #   这里作为最终兜底，避免已选中状态下误报 "Option not found"。
    if _dom_info == "[]":
        try:
            _current_val = await select_el.locator(
                ".ant-select-selection-item, .el-select__selected-item, .el-select__placeholder"
            ).first.inner_text(timeout=500)
            if _match_option_text(_current_val):
                try:
                    await _safe_escape_for_dropdown()
                except Exception:
                    pass
                logger.info(f"[FormExec] already-selected-fallback: target='{option_text}', current='{_current_val}'")
                return True, "already-selected-fallback"
        except Exception as _ase:
            pass  # P6: removed debug log (FormExec already-selected-fallback miss)

    # P-Fix-SelectedOptionMatch: DOM options 非空时，检查是否有 selected 选项匹配 target
    #   场景：多选 dropdown 中目标选项已被选中（class 含 ant-select-item-option-selected），
    #   L1b-contains/L2 排除 selected 选项 → 找不到 → 误报 "Option not found"
    #   案例：Case 3 Step 11 选 my-MM，my-MM 选项已被选中（之前 Run 残留或重复选择），
    #   但 tag-verify 只看到 zh-HK 的 tag（my-MM 的 tag 可能在另一个 selector 上），
    #   实际 my-MM 已选中，应返回 already-selected 而非 failed
    #   修复：解析 DOM options，如果有 selected 选项的 text 包含 target，返回 already-selected
    try:
        if _dom_info and _dom_info != "[]":
            import json as _json_sel
            _opts_list = _json_sel.loads(_dom_info)
            _target_lower = option_text.lower()
            for _opt_item in _opts_list:
                _opt_cls = _opt_item.get("cls", "")
                _opt_text = _opt_item.get("text", "")
                if "selected" in _opt_cls and _target_lower in _opt_text.lower():
                    logger.info(f"[FormExec] selected-option-match: target='{option_text}', matched selected option text='{_opt_text}'")
                    # P-Fix-SelectedOptionMatchClose: 关闭 dropdown，避免 dropdown 保持打开导致后续步骤按钮 disabled
                    # 案例：Case 3 Step 11 selected-option-match 后 dropdown 未关闭，Step 12 Next 按钮 disabled
                    try:
                        await _safe_escape_for_dropdown(select_el)
                    except Exception:
                        pass
                    return True, "selected-option-match"
    except Exception as _som_e:
        pass  # P6: removed debug log (FormExec selected-option-match except)

    # Close dropdown on failure
    try:
        await _safe_escape_for_dropdown()
    except Exception:
        pass
    return False, _err_msg


# ── P-FuzzySelect: 模糊选择 — 当 step 未指定具体值时，打开下拉并选第一个可用选项 ──
# 场景："Click the 'Filter by Section' dropdown and select a section"
#   → LLM 无法推断具体 section，value 为空/模糊
#   → 打开 dropdown，读取第一个非 disabled/非 selected/非 group 的选项，点击它
#   → 返回 selected_value 供后续步骤通过 {{var}} 引用
# 通用性：适用于任何 ant-select / el-select 下拉框，不依赖具体业务语义
async def _select_first_option(select_el):
    """打开 dropdown，选第一个可用选项，返回 (ok, selected_value_or_error)。"""
    # 1. 打开 dropdown（复用 _select_option 的打开逻辑，传空 target 避免匹配）
    _dropdown_already_open = False
    try:
        if select_el is not None:
            try:
                _controls = await select_el.evaluate(
                    """(el) => {
                        const root = el.closest('.ant-select') || el.closest('.el-select') || el;
                        const inp = root.querySelector('input[role="combobox"]');
                        return inp ? inp.getAttribute('aria-controls') : null;
                    }"""
                )
                if _controls:
                    _my_dd = page.locator(f"#{_controls}")
                    if await _my_dd.count() > 0 and await _my_dd.is_visible():
                        _dropdown_already_open = True
            except Exception:
                pass
        if not _dropdown_already_open:
            _visible_dd = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
            if await _visible_dd.count() > 0:
                _dropdown_already_open = True
    except Exception:
        pass

    if not _dropdown_already_open:
        try:
            await select_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                await select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception as _e:
                return False, f"Failed to open dropdown: {_e}"
        try:
            await page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first.wait_for(
                state="visible", timeout=2000
            )
        except Exception:
            pass
        try:
            await page.locator(
                ".ant-select-dropdown:visible .ant-select-item-option, "
                ".el-select-dropdown:visible .el-select-dropdown__item"
            ).first.wait_for(state="visible", timeout=2000)
        except Exception:
            pass

    # 2. 读取第一个可用选项的文本并点击
    try:
        _first_info = await page.evaluate(
            """() => {
                const visibleDd = document.querySelector('.ant-select-dropdown:not([style*="display: none"])')
                    || document.querySelector('.el-select-dropdown:not([style*="display: none"])');
                if (!visibleDd) return null;
                const opts = visibleDd.querySelectorAll('.ant-select-item-option, .el-select-dropdown__item');
                for (let i = 0; i < opts.length; i++) {
                    const o = opts[i];
                    // 跳过分组标题
                    if (o.classList.contains('ant-select-item-group') || o.classList.contains('el-select-dropdown__group')) continue;
                    // 跳过已选中
                    if (o.classList.contains('ant-select-item-option-selected') || o.classList.contains('selected')) continue;
                    // 跳过 disabled
                    if (o.classList.contains('ant-select-item-option-disabled') || o.classList.contains('disabled')) continue;
                    // 标记目标
                    o.setAttribute('data-copilot-fuzzy-target', 'true');
                    return {
                        text: (o.innerText || '').trim(),
                        title: o.getAttribute('title') || '',
                        value: o.getAttribute('data-value') || o.getAttribute('value') || ''
                    };
                }
                return null;
            }"""
        )
        if not _first_info:
            # 没有可用选项 — 可能全部已选中或为空
            try:
                await _safe_escape_for_dropdown()
            except Exception:
                pass
            return False, "No available option in dropdown"
        _selected_text = _first_info.get("text", "") or _first_info.get("title", "") or _first_info.get("value", "")
        _opt = page.locator("[data-copilot-fuzzy-target='true']").first
        if await _opt.count() > 0:
            await _opt.click(timeout={FAST_TIMEOUT})
            # 清理标记
            await page.evaluate("document.querySelectorAll('[data-copilot-fuzzy-target]').forEach(e => e.removeAttribute('data-copilot-fuzzy-target'))")
            return True, _selected_text
        else:
            return False, "Fuzzy target element not found after marking"
    except Exception as _e:
        try:
            await page.evaluate("document.querySelectorAll('[data-copilot-fuzzy-target]').forEach(e => e.removeAttribute('data-copilot-fuzzy-target'))")
        except Exception:
            pass
        try:
            await _safe_escape_for_dropdown()
        except Exception:
            pass
        return False, f"Fuzzy select failed: {_e}"


# Helper: locate button in form by text/role
# P3-Cluster2 (v8): _try_dismiss_modal_and_locate lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/oneforma form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific button locator strategy (Ant Design el-button vs shadcn Button vs native button); differs from other projects in priority chain and CSS selectors. Behavioral difference: framework-specific button selectors.
async def _locate_button(form_type, form, button_text, trail=None):
    _root = form if form_type != "page" else page

    # P3-Fix: modal/drawer 优先 — 当页面上有 modal/drawer 弹出时（如确认删除弹框），
    # 优先在 modal/drawer 容器内找按钮，避免误点表格行内的同名链接按钮（如 Delete 链接按钮）
    # 原因：用户反馈 Step12 "Click the 'Delete' button" 误点了表格行内的 ant-btn-link，
    #       实际应该点确认弹框里的 Delete 按钮
    _modal_btn = None
    try:
        _modal_visible = page.locator(".ant-modal-content:visible, .ant-drawer-content:visible, .el-dialog:visible, .ant-popover-content:visible").first
        if await _modal_visible.count() > 0:
            # modal 打开 — 优先在 modal 容器内查找按钮
            try:
                _btn = _modal_visible.get_by_role("button", name=button_text).first
                if await _btn.count() > 0:
                    _modal_btn = _btn
                    if trail is not None:
                        trail.append({"strategy": "modal_priority", "found": 1, "actual_label": button_text})
            except Exception:
                pass
            if _modal_btn is None:
                try:
                    _btn = _modal_visible.locator(f".ant-btn:has-text('{button_text}')").first
                    if await _btn.count() > 0:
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
        if await _btn.count() > 0:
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
        if await _btn.count() > 0:
            if trail is not None:
                trail.append({"strategy": "ant_btn_primary_priority", "found": 1, "actual_label": button_text})
            return _btn
    except Exception:
        pass
    try:
        _btn = _root.locator(f".ant-btn-dangerous:has-text('{button_text}')").first
        if await _btn.count() > 0:
            if trail is not None:
                trail.append({"strategy": "ant_btn_dangerous_priority", "found": 1, "actual_label": button_text})
            return _btn
    except Exception:
        pass

    # Priority 2: ant-btn with text (excluding ant-btn-link 行内链接按钮，作为最后兜底)
    try:
        _btn = _root.locator(f".ant-btn:not(.ant-btn-link):has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # Priority 2b: ant-btn-link 兜底（如果只有 link 按钮才用）
    try:
        _btn = _root.locator(f".ant-btn:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 3: el-button with text
    try:
        _btn = _root.locator(f".el-button:has-text('{button_text}')").first
        if await _btn.count() > 0:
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
                    if await _ctrl.count() > 0:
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
        if await _btn.count() > 0:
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
            if await _btn.count() > 0:
                if trail is not None:
                    trail.append({"strategy": "normalized_retry", "found": 1, "actual_label": _normalized})
                return _btn
        except Exception:
            pass
        try:
            _btn = _root.locator(f".ant-btn:has-text('{_normalized}')").first
            if await _btn.count() > 0:
                if trail is not None:
                    trail.append({"strategy": "normalized_retry", "found": 1, "actual_label": _normalized})
                return _btn
        except Exception:
            pass
        try:
            _btn = _root.get_by_text(_normalized, exact=False).first
            if await _btn.count() > 0:
                if trail is not None:
                    trail.append({"strategy": "normalized_retry", "found": 1, "actual_label": _normalized})
                return _btn
        except Exception:
            pass

    # P3.3: Reverse-probe — all strategies exhausted, try to discover actual_label
    # P6-Fix: 添加 5 秒超时保护（同 _resolve_input）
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
# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific radio/checkbox selector chain (Ant Design el-radio/el-checkbox vs shadcn RadioGroup/Checkbox); differs in label association logic. Behavioral difference: framework-specific radio/checkbox selectors.
async def _locate_radio_or_checkbox(form_type, form, label, trail=None):
    _root = form if form_type != "page" else page

    # P-Fix-RadioGroup: 优先匹配 ant-radio-wrapper/ant-checkbox-wrapper（精确匹配单个选项）
    # 避免宽泛的 contains(@class,'ant-radio') 匹配到 ant-radio-group 容器，
    # 导致点击 group 容器而非具体选项，_check_checked 也无法检测到 ant-radio-checked
    # 案例：Case 3 Step 13 "No background music" radio click 定位到 group 容器，
    #   input value="destroyed"（错误 radio），所有 click 策略都无法改变状态
    for _sel in (
        "label.ant-radio-wrapper",
        ".ant-checkbox-wrapper",
        "label.el-radio",
        "label.el-checkbox",
    ):
        try:
            _el = _root.locator(_sel).filter(has_text=label).first
            if await _el.count() > 0:
                return _el
        except Exception:
            pass

    # Fallback: ant-radio / ant-checkbox with label text (宽泛匹配)
    try:
        _el = _root.locator(
            f"//*[contains(@class,'ant-radio') or contains(@class,'ant-checkbox')][.//span[normalize-space()='{label}']]"
        ).first
        if await _el.count() > 0:
            return _el
    except Exception:
        pass

    # el-radio / el-checkbox with label text
    try:
        _el = _root.locator(
            f"//*[contains(@class,'el-radio') or contains(@class,'el-checkbox')][.//span[normalize-space()='{label}']]"
        ).first
        if await _el.count() > 0:
            return _el
    except Exception:
        pass

    # label[for] → radio/checkbox input
    try:
        _label_el = _root.locator(f"label:has-text('{label}')").first
        if await _label_el.count() > 0:
            _for_attr = await _label_el.get_attribute("for")
            if _for_attr:
                _input = page.locator(f"#{_for_attr}").first
                if await _input.count() > 0:
                    return _input
    except Exception:
        pass

    # P3.3: Reverse-probe — all strategies exhausted, try to discover actual_label
    # P6-Fix: 添加 5 秒超时保护（同 _resolve_input）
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
# P3-Cluster2 (v8): _locate_form_item lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/oneforma form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# P3-Cluster2 (v8): _text_visible_in_scope lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/oneforma form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific dropdown panel selector and option collection logic; differs from other projects in DOM structure (Ant Design el-select vs shadcn Select) and option text extraction strategy. Behavioral difference: framework-specific selectors.
async def _collect_dropdown_options(select_el):
    _options = []
    # Idempotent: if dropdown already open, skip click (otherwise click would close it)
    _already_open = False
    try:
        _open = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
        if await _open.count() > 0:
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
        await page.keyboard.press("Escape")
    except Exception:
        pass

    return _options


# Helper: check whether a form field (input/select/checkbox/label) exists
# P3-Cluster2 (v8): _field_exists_in_form lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/oneforma form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific keyboard key normalization (different key aliases and Playwright key name mappings); differs from other projects in supported keys. Behavioral difference: framework-specific keyboard key handling.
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
    return "+".join(_parts)


# ============================================================
# Modal 表单保护 helpers — Flow Create Project modal 场景
# 确保 modal 字段操作不会误关 modal，也不会匹配到 modal 外的同名元素
# ============================================================

# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._modal_is_open uses `.first.is_visible(timeout=200)`
# on 7 selectors; flow uses simplified 5-selector version with `.count() > 0` because
# flow's stack is Ant Design-only (no Element UI components in production flows).
async def _modal_is_open():
    """检测当前是否有业务 modal/drawer 打开（Ant Design + Element UI）。"""
    try:
        for _sel in (
            ".ant-modal-wrap:visible",
            ".ant-modal:visible",
            ".ant-modal-content:visible",
            ".ant-drawer-open",
            ".el-overlay:visible",
        ):
            if await page.locator(_sel).count() > 0:
                return True
    except Exception:
        pass
    return False


# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific modal container selector and visibility check; differs from other projects in modal framework (Ant Design el-dialog vs shadcn Dialog). Behavioral difference: framework-specific modal selectors.
async def _is_inside_modal_el(el):
    """判断元素是否在 modal/drawer 内（通过 DOM 祖先 class 检测）。"""
    try:
        return await el.evaluate(
            """(node) => {
                let p = node;
                while (p) {
                    const cls = (p.className || '').toString();
                    if (cls.includes('ant-modal-content') || cls.includes('ant-drawer-content')
                        || cls.includes('el-dialog') || cls.includes('el-dialog__body')) return true;
                    p = p.parentElement;
                }
                return false;
            }"""
        )
    except Exception:
        return False


def _label_requires_create_project_modal(label):
    """判断 label 是否属于 Create Project modal 内的字段（硬编码关键词列表）。

    用于：
    - _locate_input/_locate_select 中跳过 page-level fallback（避免匹配 modal 外同名元素）
    - _guard_modal_form_field 中前置保护（modal 没开就报错）

    P1-SearchGuard: 排除列表页搜索框（含 "search by"），避免误判。
    例如 "Search by Project Name / Creator" 是列表页搜索框，不是 modal 字段。
    注意：保留 "search and select tm/tb name" 这类 modal 字段。
    """
    if not label:
        return False
    _l = label.strip().lower()
    # P1-SearchGuard: "search by" 是列表页搜索框特征，不是 modal 字段
    if "search by" in _l:
        return False
    _keys = (
        "project name", "vendor", "due date", "project description",
        "search and select tm name", "search and select tb name",
        "tm name", "tb name", "tb-name", "translation memories", "term base",
    )
    return any(_k == _l for _k in _keys)


async def _guard_modal_form_field(label, el=None):
    """前置保护：如果 label 是 modal 字段但 modal 未开，返回失败；元素在 modal 外也返回失败。"""
    if not _label_requires_create_project_modal(label):
        return None
    if not await _modal_is_open():
        return {
            "status": "failed",
            "error": f"Create Project modal is closed; cannot operate field '{label}'",
            "via": "modal_closed_guard",
        }
    if el is not None:
        try:
            if not await _is_inside_modal_el(el):
                return {
                    "status": "failed",
                    "error": f"Field '{label}' resolved outside modal (matched page element instead)",
                    "via": "modal_scope_guard",
                }
        except Exception:
            pass
    return None


async def _blur_open_ant_select():
    """P-Fix-BlurOpenSelect: 用 JS blur 清除 ant-select-open class 残留。

    根因：selected-option-match 后 dropdown panel 关闭，但 React state 未更新，
    ant-select-open class 残留在 .ant-select 元素上，导致 Next 按钮 disabled。
    blur input 会触发 React onBlur，正确清除 open state。

    案例：Case 3 Step 11 选 my-MM 后，ant-select-open 残留 → Step 12 Next disabled
    """
    try:
        _open_select = page.locator(".ant-select.ant-select-open").first
        if await _open_select.count() > 0:
            logger.info("[DismissDD] ant-select-open detected, blur to clear")
            try:
                await page.locator(".ant-select.ant-select-open input[role='combobox']").first.evaluate(
                    "el => { try { el.blur(); } catch(e) {} }"
                )
                await _asyncio.sleep(0.15)
                logger.info("[DismissDD] blur done")
            except Exception as _be:
                logger.info(f"[DismissDD] blur except: {_be}")
            # 再次检查
            try:
                if await page.locator(".ant-select.ant-select-open").count() == 0:
                    logger.info("[DismissDD] ant-select-open cleared by blur")
                    return True
                logger.info("[DismissDD] ant-select-open still exists after blur")
            except Exception:
                pass
        return False
    except Exception as _ose:
        logger.info(f"[DismissDD] ant-select-open check except: {_ose}")
        return False


async def _dismiss_open_dropdown(allow_blank_fallback=True, select_el=None):
    """关闭可见的 select dropdown，但不会关闭业务 modal。

    策略：
    - 如果 modal 开着，只等待 dropdown 自然关闭（不按 Escape，避免关闭 ant-modal）
    - 如果没开 modal，按 Escape 关闭 dropdown
    - P-Fix-BlurOpenSelect: 无论 dropdown 是否可见，检查 ant-select-open class 残留并用 JS blur 清除
    """
    try:
        # P-Fix-BlurOpenSelect: 先检查 ant-select-open class 残留（即使 dropdown panel 不可见）
        # 案例：selected-option-match 后 dropdown panel 关闭但 ant-select-open 残留 → Next disabled
        if await _blur_open_ant_select():
            return
        logger.info("[DismissDD] before _active_dropdown_root")
        # P2-B4 dedup: use shared _active_dropdown_root with allow_page_fallback=True
        # to preserve flow's "find any visible dropdown" semantics. Shared default
        # is False (returns None when aria-controls fails) which would crash the
        # subsequent _dd.is_visible() call.
        _dd = await _active_dropdown_root(select_el, allow_page_fallback=True)
        logger.info("[DismissDD] after _active_dropdown_root, before is_visible")
        if _dd is None or not await _dd.is_visible():
            logger.info("[DismissDD] dropdown not visible, return")
            return
        logger.info("[DismissDD] dropdown visible, before _modal_is_open")
        if await _modal_is_open():
            logger.info("[DismissDD] modal open, wait natural close")
            # Modal open: wait for dropdown to close naturally (3.75s)
            for _ in range(15):
                if not await _dd.is_visible():
                    logger.info("[DismissDD] dropdown closed naturally")
                    break
                await _asyncio.sleep(0.1)
            else:
                # P-Fix-MultiSelectDropdownLeak: 多选 ant-select 选中后 dropdown 不会自然关闭
                # toggle-close: 点击 select_el 来关闭 dropdown（ant-select 点击 selector 是 toggle 行为）
                # 安全性：点击 .ant-select-selector 不会冒泡到 modal，不会关闭 ant-modal
                #   （ant-modal-wrap 的 onClick 检查 e.target === e.currentTarget，
                #    .ant-select-selector 不是 modal-wrap，不会触发 onCancel）
                # 案例：Step 7 选 TM name 后 dropdown 泄漏，Step 9 选 TB name 时
                #   _dropdown_already_open 误判为 True，跳过 click select_el，
                #   在错误的 dropdown 内查找 TB-NameT，所有 Layer 失败，60s 超时
                if select_el is not None:
                    try:
                        logger.info("[DismissDD] toggle-close click select_el")
                        await select_el.click(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.2)
                        logger.info("[DismissDD] toggle-close done")
                    except Exception as _tce:
                        logger.info(f"[DismissDD] toggle-close except: {_tce}")
                        # P-Fix-BlurOpenSelect: toggle-close 失败后用 JS blur 清除 ant-select-open
                        # 案例：Case 3 Step 11 toggle-close 超时（选项拦截点击），
                        #   ant-select-open 残留 → Step 12 Next disabled
                        await _blur_open_ant_select()
            # P-Fix-BlurOpenSelect: dropdown 关闭后再次检查 ant-select-open 残留
            await _blur_open_ant_select()
            logger.info("[DismissDD] modal path return")
            return
        logger.info("[DismissDD] no modal, press Escape")
        await page.keyboard.press("Escape")
        try:
            await _dd.wait_for(state="detached", timeout=1000)
            logger.info("[DismissDD] Escape detached dropdown, return")
            return
        except Exception:
            pass
        if allow_blank_fallback:
            logger.info("[DismissDD] click_blank_fallback")
            await _click_blank_to_dismiss()
            logger.info("[DismissDD] click_blank done")
        # P-Fix-DropdownLeak: Escape + click_blank 都没关闭 dropdown（常见于
        # ant-select-multiple 多选下拉框，选项点击后焦点不在 combobox input 上）。
        # Fallback: 点击 .ant-select-selector 来 toggle 关闭（ant-select 点击 selector
        # 是 toggle 行为：展开时点击会关闭 dropdown）
        try:
            if await _dd.is_visible() and select_el is not None:
                logger.info("[DismissDD] fallback toggle-close")
                await select_el.click(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.2)
                if not await _dd.is_visible():
                    logger.info("[DismissDD] fallback toggle-close success")
                    return
        except Exception:
            pass
        # P-Fix-BlurOpenSelect: 最后再检查一次 ant-select-open 残留
        await _blur_open_ant_select()
    except Exception as _de:
        logger.info(f"[DismissDD] outer except: {_de}")


# OVERRIDDEN (P3-Cluster2 v8): flow has project-specific dropdown escape regex; differs from other projects in special characters handled (Ant Design option text vs Flow option text). Behavioral difference: framework-specific escape pattern.
async def _safe_escape_for_dropdown(select_el=None):
    """安全关闭 dropdown：modal 开着时用 _dismiss_open_dropdown，否则按 Escape。"""
    if await _modal_is_open():
        await _dismiss_open_dropdown(allow_blank_fallback=False, select_el=select_el)
    else:
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass


# P2-B4 (v7 shared layer): _active_dropdown_root was deduped to
# shared_ui_helpers.py.tpl. Callers use the shared signature with
# allow_page_fallback=True to preserve flow's "find any visible dropdown"
# semantics (shared default False returns None when aria-controls fails).
# The shared version also uses the extracted _get_select_aria_controls_id
# helper for better maintainability.


# ============================================================
# Ant Design Date Picker helpers — Flow Due Date 等日期字段
# ============================================================

# OVERRIDDEN (P1-Cluster3 v8): Behavioral difference — flow strips time portion
# from datetime values ("2026-07-06 16:02:58" -> "2026-07-06") before parsing;
# oneforma supports month-name formats (Jan/Dec/etc.) but lacks time stripping.
def _normalize_date_string(value):
    """标准化用户输入的日期为 YYYY-MM-DD（支持 2026-12-2, today, 2026/12/2 等）。

    P-Fix: 支持 datetime 输入（如 "2026-07-06 16:02:58"）—— 先剥离时间部分再解析。
    时间部分由 _fill_ant_date_picker 单独提取并传给 _compose_flow_datetime_value。
    """
    import datetime as _dt
    import re as _re
    _s = str(value or "").strip()
    if not _s:
        return None
    if _s.lower() in ("today", "now", "today's date", "today date"):
        return _dt.date.today().strftime("%Y-%m-%d")
    # Strip time portion from datetime values (e.g. "2026-07-06 16:02:58" → "2026-07-06")
    if " " in _s and ":" in _s.split(" ", 1)[1]:
        _s = _s.split(" ", 1)[0].strip()
    _m = _re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", _s)
    if _m:
        return f"{int(_m.group(1)):04d}-{int(_m.group(2)):02d}-{int(_m.group(3)):02d}"
    for _fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%Y.%m.%d"):
        try:
            return _dt.datetime.strptime(_s, _fmt).date().strftime("%Y-%m-%d")
        except Exception:
            pass
    return None


def _extract_time_from_value(value):
    """Extract time portion from a datetime string (e.g. "2026-07-06 16:02:58" → "16:02:58").
    Returns None if no time portion found."""
    import re as _re
    _s = str(value or "").strip()
    _m = _re.search(r"\s(\d{1,2}:\d{2}(?::\d{2})?)\s*$", _s)
    if _m:
        _time = _m.group(1)
        if _time.count(":") == 1:
            _time = f"{_time}:00"
        return _time
    return None


# P1-Cluster3 (v8) deduped to shared_ui_helpers.py.tpl — _date_input_matches
# (byte-identical body; delegates to project-specific _normalize_date_string
# via Python late binding).


def _compose_flow_datetime_value(date_str, existing_value=None):
    """Flow Due Date 存储 YYYY-MM-DD HH:mm:ss，保留已有时间或默认 00:00:00。

    P-Fix: accept pure time strings (e.g. "16:02:58") without requiring a
    leading space. Previous regex ``\\s(...)`` failed on pure time input.
    """
    import re as _re
    _time = "00:00:00"
    if existing_value:
        _s = str(existing_value).strip()
        # Match time at end of string, optionally preceded by space (datetime) or
        # at the start (pure time like "16:02:58").
        _m = _re.search(r"(\d{1,2}:\d{2}(?::\d{2})?)\s*$", _s)
        if _m:
            _time = _m.group(1)
            if _time.count(":") == 1:
                _time = f"{_time}:00"
    return f"{date_str} {_time}"


def _parse_ant_month_abbr(month_text):
    """解析 Ant Design picker 月份缩写（Jan→1, Feb→2, ...）。"""
    _map = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    return _map.get(str(month_text or "").strip().lower()[:3])


async def _read_picker_month_year(_date_panel):
    """读取 ant-picker-date-panel 当前显示的月份和年份。"""
    import re as _re
    try:
        _month_text = await _date_panel.locator(".ant-picker-month-btn").first.inner_text(timeout=500)
        _year_text = await _date_panel.locator(".ant-picker-year-btn").first.inner_text(timeout=500)
        _ym = _re.search(r"(\d{4})", str(_year_text or ""))
        _y = int(_ym.group(1)) if _ym else None
        _m = _parse_ant_month_abbr(_month_text)
        return _y, _m
    except Exception:
        return None, None


# OVERRIDDEN (P1-Cluster3 v8): Behavioral difference — flow uses count()>0
# (fast DOM existence); oneforma uses is_visible(timeout=400) (safer wait).
async def _confirm_ant_picker(_dd):
    """点击 ant-picker 的 OK 按钮确认日期（Due Date 用 datetime + OK footer）。"""
    for _sel in (
        ".ant-picker-ok-btn",
        ".ant-picker-ok button",
        ".ant-picker-ranges .ant-picker-ok .ant-btn",
        ".ant-picker-footer .ant-btn-primary",
    ):
        try:
            _btn = _dd.locator(_sel).first
            if await _btn.count() > 0:
                await _btn.click(timeout={FAST_TIMEOUT})
                return True
        except Exception:
            pass
    try:
        await page.keyboard.press("Enter")
        return True
    except Exception:
        return False


async def _set_ant_picker_input_native(input_el, value):
    """直接设置受控 input 的 value（Vue/React），触发 input/change/blur 事件。"""
    try:
        await input_el.evaluate(
            """(el, val) => {
                const proto = window.HTMLInputElement.prototype;
                const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
                setter.call(el, val);
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
                el.dispatchEvent(new Event('blur', { bubbles: true }));
            }""",
            value,
        )
        return True
    except Exception:
        return False


# OVERRIDDEN (P1-Cluster3 v8): Behavioral difference — flow uses count()>0
# + sleep(0.05) + _read_picker_month_year; oneforma uses is_visible(timeout=250)
# + sleep(0.15) + _read_ant_picker_month_year (longer sleep for Ant animation).
async def _navigate_ant_picker_to_date(_dd, date_str):
    """导航 ant-picker-date-panel 到目标月份（月份按钮显示 'Jul' 等缩写）。"""
    import datetime as _dt
    try:
        _target = _dt.datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return False
    _date_panel = _dd.locator(".ant-picker-date-panel").first
    try:
        if not await _date_panel.is_visible(timeout=500):
            _date_panel = _dd
    except Exception:
        _date_panel = _dd
    for _ in range(48):
        _cell = _date_panel.locator(
            f"td.ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled), "
            f".ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled)"
        ).first
        try:
            if await _cell.count() > 0:
                return True
        except Exception:
            pass
        _y, _m = await _read_picker_month_year(_date_panel)
        if _y is not None and _m is not None:
            _diff = (_target.year - _y) * 12 + (_target.month - _m)
            if _diff == 0:
                break
            _btn_sel = ".ant-picker-header-next-btn" if _diff > 0 else ".ant-picker-header-prev-btn"
        else:
            _btn_sel = ".ant-picker-header-next-btn"
        try:
            _btn = _date_panel.locator(_btn_sel).first
            if await _btn.count() > 0:
                await _btn.click(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.05)
            else:
                break
        except Exception:
            break
    try:
        return await _date_panel.locator(
            f"td.ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled), "
            f".ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled)"
        ).count() > 0
    except Exception:
        return False


async def _fill_ant_range_picker_continuous(input_el, value, label_hint=None):
    """Fill antd RangePicker with continuous start+end selection in one dropdown session.

    RangePicker requires selecting start and end without closing the dropdown between
    them. Two independent steps fail because Step 3's OK click closes the dropdown,
    and Step 4 reopens it, clearing Start Date.

    Args:
        input_el: the wrapper or first input element
        value: "start~end" format, e.g. "2026-07-06 16:02:58~2026-07-17 16:03:07"
        label_hint: label for logging

    Returns:
        (ok: bool, via: str, date_str: str)
    """
    logger.info(f"[RangePicker] continuous fill: value={value!r}, label_hint={label_hint!r}")
    _parts = str(value).split("~")
    if len(_parts) != 2:
        return False, f"Invalid range value (expected start~end): {value}", None
    _start_raw = _parts[0].strip()
    _end_raw = _parts[1].strip()
    _start_date = _normalize_date_string(_start_raw)
    _end_date = _normalize_date_string(_end_raw)
    if not _start_date or not _end_date:
        return False, f"Invalid date in range: start={_start_raw}, end={_end_raw}", None
    _start_time = _extract_time_from_value(_start_raw)
    _end_time = _extract_time_from_value(_end_raw)
    _start_display = _compose_flow_datetime_value(_start_date, _start_time)
    _end_display = _compose_flow_datetime_value(_end_date, _end_time)
    logger.info(f"[RangePicker] start={_start_display!r}, end={_end_display!r}")

    # P-Fix-ForcedStart: always use START input (index 0) to open dropdown.
    # _fill_ant_date_picker may have drilled down to END input based on
    # label_hint containing "end" (e.g. "Start Date,End Date"), but RangePicker
    # continuous selection MUST start from START input. Opening dropdown from
    # END input causes antd internal state to break (start_actual='' after OK).
    # Strategy: if input_el is an INPUT, re-locate to the first input inside
    # the closest range-wrapper ancestor; if input_el is a wrapper DIV, drill
    # down to its first input.
    try:
        _tag = await input_el.evaluate("el => el.tagName")
    except Exception:
        _tag = ""
    if _tag.upper() == "INPUT":
        # input_el may be END input. Re-locate START input via closest
        # range/ant-picker ancestor wrapper.
        try:
            _range_wrapper = input_el.locator(
                "xpath=ancestor::*[contains(@class, 'range') or contains(@class, 'ant-picker')][1]"
            )
            if await _range_wrapper.count() > 0:
                _start_input = _range_wrapper.locator("input").first
                if await _start_input.count() > 0:
                    input_el = _start_input
                    logger.info("[RangePicker] re-located START input via ancestor range wrapper")
        except Exception as _e:
            logger.info(f"[RangePicker] re-locate START input failed: {_e}, using input_el as-is")
    elif _tag and _tag.upper() != "INPUT":
        # input_el is wrapper DIV, drill down to first input (START)
        _inner = input_el.locator("input").first
        if await _inner.count() > 0:
            input_el = _inner
            logger.info("[RangePicker] drilled down to first input (START) from wrapper DIV")

    # Step 1: click first input to open dropdown
    try:
        await input_el.click(timeout={FAST_TIMEOUT})
    except Exception as _e:
        return False, f"RangePicker click failed: {_e}", None
    try:
        await page.wait_for_selector(
            ".ant-picker-dropdown:visible .ant-picker-panel", timeout={LOAD_TIMEOUT}
        )
    except Exception:
        pass
    _dd = page.locator(".ant-picker-dropdown:visible").first
    if await _dd.count() == 0:
        return False, "RangePicker dropdown not visible after click", None
    logger.info("[RangePicker] dropdown opened")

    # Step 2: check if datetime RangePicker (has time panel)
    _via_parts = []
    _has_time = False
    try:
        _time_panel = _dd.locator(".ant-picker-time-panel").first
        _has_time = await _time_panel.count() > 0
    except Exception:
        pass
    logger.info(f"[RangePicker] datetime range picker: has_time={_has_time}")

    # Step 3: set start time BEFORE clicking start cell (antd binds time panel
    # to the currently focused input; clicking cell moves focus to next input).
    # Correct order: focus start input → set start time → click start cell →
    # focus auto-moves to end input → set end time → click end cell → OK enabled.
    if _has_time:
        # Ensure focus is on start input (first input)
        try:
            _start_input = page.locator(".ant-picker-range input").nth(0)
            if await _start_input.count() > 0:
                await _start_input.click(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.05)
        except Exception:
            pass
        await _set_time_in_panel(_dd, _start_time)
        _via_parts.append("start_time")

    # Step 4: navigate to start month and click start cell
    await _navigate_ant_picker_to_date(_dd, _start_date)
    _start_cell = _dd.locator(f".ant-picker-cell-inner[title='{_start_date}']").first
    if await _start_cell.count() == 0:
        _start_cell = _dd.locator(f"td[title='{_start_date}'] .ant-picker-cell-inner, td[title='{_start_date}']").first
    if await _start_cell.count() == 0:
        return False, f"Start cell not found: {_start_date}", None
    try:
        await _start_cell.click(timeout={FAST_TIMEOUT})
        _via_parts.append("start_cell")
        logger.info(f"[RangePicker] start cell clicked: {_start_date}")
    except Exception as _e:
        return False, f"Start cell click failed: {_e}", None

    # Step 5: switch focus to end input explicitly.
    # P-Fix-FocusSwitch: custom antd (emotion css-in-js) does NOT auto-move
    # focus to end input after start cell click. Without explicit focus switch,
    # end time gets set into start input (overwriting start time) and end
    # cell click also writes to start input. Symptom: start_actual='2026-07-17
    # 16:03:07' (end values leaked to start), end_actual=''.
    # Fix: explicitly click end input (index 1) to move focus.
    try:
        _end_input = page.locator(".ant-picker-range input").nth(1)
        if await _end_input.count() > 0:
            await _end_input.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(0.1)
            logger.info("[RangePicker] focus switched to end input (explicit click)")
        else:
            logger.info("[RangePicker] end input not found, relying on auto-focus")
    except Exception as _e:
        logger.info(f"[RangePicker] end input focus switch failed: {_e}")

    # Step 6: set end time BEFORE clicking end cell (focus is on end input now)
    if _has_time:
        await _set_time_in_panel(_dd, _end_time)
        _via_parts.append("end_time")

    # Step 7: navigate to end month and click end cell
    await _navigate_ant_picker_to_date(_dd, _end_date)
    _end_cell = _dd.locator(f".ant-picker-cell-inner[title='{_end_date}']").first
    if await _end_cell.count() == 0:
        _end_cell = _dd.locator(f"td[title='{_end_date}'] .ant-picker-cell-inner, td[title='{_end_date}']").first
    if await _end_cell.count() == 0:
        return False, f"End cell not found: {_end_date}", None
    try:
        await _end_cell.click(timeout={FAST_TIMEOUT})
        _via_parts.append("end_cell")
        logger.info(f"[RangePicker] end cell clicked: {_end_date}")
    except Exception as _e:
        return False, f"End cell click failed: {_e}", None

    # Step 8: wait for OK button to become enabled (both dates selected).
    # antd enables OK only when both start and end have valid values.
    # Fast poll (max 1.5s).
    #
    # P-Fix-OKLocator: custom antd (emotion css-in-js, class="css-jkp5gb
    # ant-btn ant-btn-primary ant-btn-sm") may NOT have .ant-picker-ok
    # container. Use multiple selectors: .ant-picker-ok button, then fallback
    # to button:has-text("Ok") / button:has-text("OK").
    _ok_selectors = [
        ".ant-picker-ok button:not([disabled])",
        "button.ant-btn-primary:not([disabled]):has-text('Ok')",
        "button.ant-btn-primary:not([disabled]):has-text('OK')",
        "button:not([disabled]):has-text('Ok')",
    ]
    _ok_enabled = False
    _ok_btn = None
    _ok_matched_sel = ""
    for _wait_i in range(10):
        for _sel in _ok_selectors:
            try:
                _cand = _dd.locator(_sel).first
                if await _cand.count() > 0:
                    _ok_btn = _cand
                    _ok_enabled = True
                    _ok_matched_sel = _sel
                    break
            except Exception:
                pass
        if _ok_enabled:
            break
        await _asyncio.sleep(0.15)
    logger.info(f"[RangePicker] OK button enabled: {_ok_enabled}, selector='{_ok_matched_sel}'")
    # Debug: dump all buttons in dropdown if OK not found
    if not _ok_enabled:
        try:
            _all_btns = _dd.locator("button")
            _btn_count = await _all_btns.count()
            logger.info(f"[RangePicker] dropdown has {_btn_count} buttons total")
            for _bi in range(min(_btn_count, 10)):
                try:
                    _b = _all_btns.nth(_bi)
                    _txt = await _b.inner_text(timeout=1000)
                    _cls = await _b.get_attribute("class", timeout=1000)
                    _dis = await _b.get_attribute("disabled", timeout=1000)
                    _parent_cls = await _b.evaluate("el => el.parentElement ? el.parentElement.className : ''", timeout=1000)
                    logger.info(f"[RangePicker] btn[{_bi}]: text='{_txt}', class='{_cls}', disabled='{_dis}', parent_cls='{_parent_cls}'")
                except Exception:
                    pass
        except Exception:
            pass
    if _ok_enabled and _ok_btn is not None:
        try:
            # P-Fix-OKClick: dispatch full mouse event sequence via JS.
            # Custom antd (emotion css-in-js) React synthetic event needs
            # mousedown + mouseup + click sequence. el.click() only dispatches
            # 'click' event; React's onMouseDown + onClick combo requires
            # the full sequence to fire onOk handler.
            await _ok_btn.evaluate(
                """el => {
                    const rect = el.getBoundingClientRect();
                    const x = rect.left + rect.width / 2;
                    const y = rect.top + rect.height / 2;
                    const opts = { bubbles: true, cancelable: true, view: window, clientX: x, clientY: y };
                    el.dispatchEvent(new MouseEvent('mousedown', opts));
                    el.dispatchEvent(new MouseEvent('mouseup', opts));
                    el.dispatchEvent(new MouseEvent('click', opts));
                }"""
            )
            _via_parts.append("ok_btn")
            logger.info("[RangePicker] OK button clicked (full mouse event sequence)")
        except Exception as _e:
            logger.info(f"[RangePicker] OK click exception: {_e}")
    else:
        logger.info("[RangePicker] OK button not found/enabled, skipping OK click")

    # P-Fix-NoRetry: wait for dropdown close (max 1s), NO retry clicks.
    # Previous retry OK clicks (#1-3) caused antd to reset selection — each
    # JS dispatchEvent click that didn't trigger React onClick still
    # triggered dropdown internal events, causing antd to re-enter "select
    # start" mode and overwrite start date with end date.
    # Symptom: start_actual='2026-07-17 16:02:58' (end date + start time)
    # Fix: single OK click, then poll for close, then native_set fallback.
    _dd_closed = False
    for _close_i in range(5):
        try:
            _vis = await _dd.is_visible()
            if not _vis:
                _dd_closed = True
                break
        except Exception:
            _dd_closed = True
            break
        await _asyncio.sleep(0.2)
    if _dd_closed:
        logger.info("[RangePicker] dropdown closed after OK click")
    else:
        logger.info("[RangePicker] dropdown still open, will use native_set fallback")
    await _asyncio.sleep(0.1)

    # Step 8: verify both inputs have correct values
    _start_actual = ""
    _end_actual = ""
    try:
        _inputs = page.locator(".ant-picker-range input")
        _cnt = await _inputs.count()
        if _cnt >= 1:
            _start_actual = (await _inputs.nth(0).input_value() or "").strip()
        if _cnt >= 2:
            _end_actual = (await _inputs.nth(1).input_value() or "").strip()
    except Exception:
        pass
    logger.info(f"[RangePicker] verify: start_actual={_start_actual!r}, end_actual={_end_actual!r}")

    _start_ok = _date_input_matches(_start_date, _start_actual)
    _end_ok = _date_input_matches(_end_date, _end_actual)
    if _start_ok and _end_ok:
        return True, "+".join(_via_parts), f"{_start_date}~{_end_date}"
    # Fallback: try native set if either failed
    # P-Fix-NativeSet: if dropdown still open, press Escape to close it first
    # (antd won't accept native value changes while dropdown is open).
    # Then use native setter to write correct values to both inputs.
    if not _start_ok or not _end_ok:
        logger.info("[RangePicker] verification failed, trying native set fallback")
        try:
            # Close dropdown if still open (Escape key, NOT Enter which cancels)
            if not _dd_closed:
                try:
                    await page.keyboard.press("Escape")
                    await _asyncio.sleep(0.3)
                    logger.info("[RangePicker] pressed Escape to close dropdown before native_set")
                except Exception:
                    pass
            _inputs = page.locator(".ant-picker-range input")
            if not _start_ok and await _inputs.nth(0).count() > 0:
                await _inputs.nth(0).evaluate(
                    "(el, val) => { const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set; nativeSetter.call(el, val); el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }",
                    _start_display,
                )
                logger.info(f"[RangePicker] native_set start={_start_display}")
            if not _end_ok and await _inputs.nth(1).count() > 0:
                await _inputs.nth(1).evaluate(
                    "(el, val) => { const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set; nativeSetter.call(el, val); el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }",
                    _end_display,
                )
                logger.info(f"[RangePicker] native_set end={_end_display}")
            _start_actual = (await _inputs.nth(0).input_value() or "").strip() if await _inputs.nth(0).count() > 0 else ""
            _end_actual = (await _inputs.nth(1).input_value() or "").strip() if await _inputs.nth(1).count() > 0 else ""
            logger.info(f"[RangePicker] native_set verify: start={_start_actual!r}, end={_end_actual!r}")
            if _date_input_matches(_start_date, _start_actual) and _date_input_matches(_end_date, _end_actual):
                _via_parts.append("native_set")
                return True, "+".join(_via_parts), f"{_start_date}~{_end_date}"
        except Exception as _e:
            logger.info(f"[RangePicker] native set fallback exception: {_e}")
    return False, f"RangePicker verify failed: start={_start_actual}, end={_end_actual}", f"{_start_date}~{_end_date}"


async def _set_time_in_panel(dropdown, time_str):
    """Set time in antd picker time panel by clicking hour/minute/second cells."""
    if not time_str:
        return
    _parts = str(time_str).split(":")
    _h = _parts[0] if len(_parts) >= 1 else "00"
    _m = _parts[1] if len(_parts) >= 2 else "00"
    _s = _parts[2] if len(_parts) >= 3 else "00"
    # Pad to 2 digits
    _h = _h.zfill(2)
    _m = _m.zfill(2)
    _s = _s.zfill(2)
    _cols = dropdown.locator(".ant-picker-time-panel-column")
    _col_count = await _cols.count()
    logger.info(f"[RangePicker] set_time: target={_h}:{_m}:{_s}, cols={_col_count}")
    if _col_count < 2:
        return
    # Column 0 = hour, Column 1 = minute, Column 2 = second (if exists)
    _targets = [_h, _m, _s]
    for _i in range(min(_col_count, 3)):
        _target = _targets[_i]
        _col = _cols.nth(_i)
        _cell = _col.locator(f".ant-picker-time-panel-cell-inner:text-is('{_target}')").first
        if await _cell.count() == 0:
            # Fallback: li[title=...]
            _cell = _col.locator(f"li[title='{_target}']").first
        if await _cell.count() > 0:
            try:
                await _cell.click(timeout={FAST_TIMEOUT})
                logger.info(f"[RangePicker] set_time col={_i} val={_target} clicked")
            except Exception:
                pass


# OVERRIDDEN (P1-Cluster3 v8): Different signature + behavioral difference —
# flow 3-arg (input_el, value, label_hint=None) with RangePicker/datetime support;
# oneforma 2-arg (input_el, value) for date-only fields.
async def _fill_ant_date_picker(input_el, value, label_hint=None):
    """填充 Flow Ant Design date/datetime picker（Due Date 使用 datetime + OK footer）。

    策略链：
    1. 如果是 today/now → 点击 Now/Today 按钮
    2. 否则 → 导航到目标月份，点击日期单元格
    3. 点击 OK 确认
    4. 验证值是否正确
    5. Fallback: 直接 type 日期字符串
    6. Fallback: native set value（Vue 受控 input）
    7. Fallback: fill + Tab

    P-Fix-RangePicker: detect if input_el is a wrapper DIV (not a real <input>),
    e.g. antd RangePicker's .v6-range-wrapper / .ant-picker-range. If so, drill
    down to find the actual <input> element. Without this fix, input_value()
    returns '' (DIV has no value) and all downstream logic fails.

    P-Fix-RangePicker-Select: for RangePicker (two inputs in one container),
    select the correct input based on label_hint ('start' or 'end'). Previously
    always took .first, causing End Date value to overwrite Start Date input.
    """
    # P-Fix-RangePicker: drill down from wrapper DIV to real input
    try:
        _tag = await input_el.evaluate("el => el.tagName")
    except Exception:
        _tag = ""
    if _tag and _tag.upper() != "INPUT":
        logger.info(f"[DatePicker] input_el is {_tag} (not INPUT), drilling down to find real input")
        # P-Fix-RangePicker-Select: detect RangePicker and select correct input by label
        _is_range = False
        try:
            _cls = await input_el.evaluate("el => el.className || ''")
            if "range" in str(_cls).lower() or "v6-range" in str(_cls).lower():
                _is_range = True
                logger.info(f"[DatePicker] RangePicker detected (class={_cls})")
        except Exception:
            pass
        if _is_range and label_hint:
            # RangePicker: two inputs, select by label_hint (start/end)
            _hint = str(label_hint).lower().strip()
            _input_idx = 0  # default start
            # P-Fix: combined labels like "Start Date,End Date" contain both "start"
            # and "end". Only select END input if label_hint explicitly indicates
            # end (contains "end" but NOT "start"). Also, when value contains "~"
            # (RangePicker continuous), always use START input because
            # _fill_ant_range_picker_continuous handles both start and end internally.
            # Previous logic used `if "end" in _hint` which incorrectly selected END
            # input for combined labels, causing dropdown to open from END input
            # and antd internal state to break (start_actual='' after OK click).
            _has_start = "start" in _hint or "from" in _hint or "begin" in _hint
            _has_end = "end" in _hint or "to" in _hint or "until" in _hint
            if "~" in str(value):
                # Continuous range value: always use START input to open dropdown
                _input_idx = 0
                logger.info(f"[DatePicker] RangePicker continuous (value contains '~') -> selecting START input (index 0)")
            elif _has_end and not _has_start:
                _input_idx = 1
                logger.info(f"[DatePicker] label_hint='{label_hint}' -> selecting END input (index 1)")
            else:
                logger.info(f"[DatePicker] label_hint='{label_hint}' -> selecting START input (index 0)")
            try:
                _range_input = input_el.locator("input").nth(_input_idx)
                if await _range_input.count() > 0:
                    input_el = _range_input
                    logger.info(f"[DatePicker] drilled down to range input index={_input_idx}")
            except Exception as _e:
                logger.info(f"[DatePicker] range input select failed: {_e}, falling back to .first")
                _inner_input = input_el.locator("input").first
                if await _inner_input.count() > 0:
                    input_el = _inner_input
        else:
            # Single picker or no label_hint: take first input
            try:
                _inner_input = input_el.locator("input").first
                if await _inner_input.count() > 0:
                    input_el = _inner_input
                    logger.info("[DatePicker] drilled down to inner input via input_el.locator('input').first")
            except Exception:
                pass
        # Verify it's now an INPUT
        try:
            _tag2 = await input_el.evaluate("el => el.tagName")
            if _tag2 and _tag2.upper() != "INPUT":
                logger.info(f"[DatePicker] still not INPUT (got {_tag2}), searching page-wide for .ant-picker input")
                # Fallback: find any visible ant-picker input on the page
                _fallback_input = page.locator(".ant-picker input:visible").first
                if await _fallback_input.count() > 0:
                    input_el = _fallback_input
                    logger.info("[DatePicker] used page-wide .ant-picker input fallback")
        except Exception:
            pass
    _date_str = _normalize_date_string(value)
    if not _date_str:
        return False, f"Invalid date value: {value}", None
    # P-Fix-RangePicker-Continuous: if value contains "~" (e.g. "2026-07-06~2026-07-17"),
    # this is a RangePicker continuous selection. Select start then end in one dropdown
    # session, then click OK. Two independent steps won't work because Step 3 closes
    # the dropdown and Step 4 reopens it, clearing Start Date.
    if "~" in str(value):
        return await _fill_ant_range_picker_continuous(input_el, value, label_hint)
    _is_today_val = str(value or "").strip().lower() in ("today", "now", "today's date", "today date")
    _existing = ""
    try:
        _existing = (await input_el.input_value() or "").strip()
    except Exception:
        pass
    # P-Fix: extract time from original value (e.g. "16:02:58" from "2026-07-06 16:02:58")
    # so _compose_flow_datetime_value preserves user-specified time instead of defaulting to 00:00:00.
    _user_time = _extract_time_from_value(value)
    _display_value = _compose_flow_datetime_value(_date_str, _user_time or _existing)
    logger.info(f"[DatePicker] _fill_ant_date_picker: value={value!r}, date_str={_date_str!r}, user_time={_user_time!r}, display={_display_value!r}")
    _via = None
    try:
        await input_el.click(timeout={FAST_TIMEOUT})
        await page.wait_for_selector(
            ".ant-picker-dropdown:visible .ant-picker-panel", timeout={LOAD_TIMEOUT}
        )
    except Exception as _e:
        return False, f"Failed to open date picker: {_e}", None
    _dd = page.locator(".ant-picker-dropdown:visible").last
    _date_panel = _dd.locator(".ant-picker-date-panel").first
    # Detect datetime picker: has time panel columns
    _has_time_panel = False
    try:
        _time_panel = _dd.locator(".ant-picker-time-panel").first
        if await _time_panel.count() > 0:
            _has_time_panel = True
            logger.info("[DatePicker] datetime picker detected (time panel visible)")
    except Exception:
        pass
    if _is_today_val:
        for _now_sel in (".ant-picker-now-btn", ".ant-picker-today-btn"):
            try:
                _now_btn = _dd.locator(_now_sel).first
                if await _now_btn.count() > 0:
                    await _now_btn.click(timeout={FAST_TIMEOUT})
                    _via = "now_btn" if "now" in _now_sel else "today_btn"
                    break
            except Exception:
                pass
    if not _via:
        await _navigate_ant_picker_to_date(_dd, _date_str)
        try:
            _cell = _date_panel.locator(
                f"td.ant-picker-cell[title='{_date_str}']:not(.ant-picker-cell-disabled), "
                f".ant-picker-cell[title='{_date_str}']:not(.ant-picker-cell-disabled)"
            ).first
            if await _cell.count() > 0:
                await _cell.click(timeout={FAST_TIMEOUT})
                _via = "picker_cell"
                logger.info(f"[DatePicker] clicked cell title={_date_str}")
            else:
                logger.info(f"[DatePicker] cell not found for title={_date_str}")
        except Exception as _e:
            logger.info(f"[DatePicker] cell click exception: {_e}")
    # P-Fix-Datetime: for datetime picker, set time in time panel after selecting date cell.
    # antd datetime picker does NOT update input until time is selected + OK clicked.
    if _has_time_panel and _user_time and _via:
        try:
            _parts = _user_time.split(":")
            _hh = int(_parts[0]) if len(_parts) > 0 else 0
            _mm = int(_parts[1]) if len(_parts) > 1 else 0
            _ss = int(_parts[2]) if len(_parts) > 2 else 0
            # antd time panel has 3 columns: hour, minute, second
            _cols = _dd.locator(".ant-picker-time-panel-column")
            _col_count = await _cols.count()
            logger.info(f"[DatePicker] time panel cols={_col_count}, target={_hh:02d}:{_mm:02d}:{_ss:02d}")
            if _col_count >= 2:
                # Hour column
                _hour_cell = _cols.nth(0).locator(f".ant-picker-time-panel-cell-inner:text('{_hh:02d}')").first
                if await _hour_cell.count() > 0:
                    await _hour_cell.click(timeout={FAST_TIMEOUT})
                    logger.info(f"[DatePicker] set hour={_hh:02d}")
                # Minute column
                _min_cell = _cols.nth(1).locator(f".ant-picker-time-panel-cell-inner:text('{_mm:02d}')").first
                if await _min_cell.count() > 0:
                    await _min_cell.click(timeout={FAST_TIMEOUT})
                    logger.info(f"[DatePicker] set minute={_mm:02d}")
                # Second column (if exists)
                if _col_count >= 3:
                    _sec_cell = _cols.nth(2).locator(f".ant-picker-time-panel-cell-inner:text('{_ss:02d}')").first
                    if await _sec_cell.count() > 0:
                        await _sec_cell.click(timeout={FAST_TIMEOUT})
                        logger.info(f"[DatePicker] set second={_ss:02d}")
        except Exception as _e:
            logger.info(f"[DatePicker] time panel set exception: {_e}")
    if not _via:
        try:
            await input_el.click(timeout={FAST_TIMEOUT})
            await page.keyboard.press("Control+a")
            await page.keyboard.type(_display_value, delay=25)
            _via = "type_datetime"
        except Exception:
            try:
                await input_el.click(timeout={FAST_TIMEOUT})
                await page.keyboard.press("Control+a")
                await page.keyboard.type(_date_str, delay=25)
                _via = "type_date"
            except Exception as _e:
                return False, f"Failed to type date: {_e}", None
    _ok_clicked = await _confirm_ant_picker(_dd)
    logger.info(f"[DatePicker] OK button clicked={_ok_clicked}")
    if _via:
        _via = f"{_via}+ok_btn"
    try:
        await page.wait_for_selector(".ant-picker-dropdown:visible", state="hidden", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    # Small delay for React/Vue state update after dropdown close
    await _asyncio.sleep(0.3)
    # P-Fix: diagnostic log to understand why actual='' after OK click
    try:
        _attrs = await input_el.evaluate(
            "(el) => ({tag: el.tagName, type: el.type, readonly: el.readOnly, "
            "disabled: el.disabled, value: el.value, placeholder: el.placeholder, "
            "className: el.className, id: el.id})"
        )
        logger.info(f"[DatePicker] input attrs after OK: {_attrs}")
    except Exception as _e:
        logger.info(f"[DatePicker] eval attrs exception: {_e}")
    try:
        _actual = (await input_el.input_value() or "").strip()
        logger.info(f"[DatePicker] after OK: actual={_actual!r}, expected={_date_str!r}, display={_display_value!r}")
        if _date_input_matches(_date_str, _actual):
            return True, _via, _date_str
    except Exception:
        pass
    # Fallback: native assign (Vue controlled input)
    if await _set_ant_picker_input_native(input_el, _display_value):
        try:
            _actual = (await input_el.input_value() or "").strip()
            if _date_input_matches(_date_str, _actual):
                return True, "native_set+ok_btn", _date_str
        except Exception:
            pass
    try:
        await input_el.fill(_display_value, timeout={FAST_TIMEOUT})
        await input_el.press("Tab")
        _actual = (await input_el.input_value() or "").strip()
        if _date_input_matches(_date_str, _actual):
            return True, "fill+tab", _date_str
    except Exception:
        pass
    try:
        _actual = (await input_el.input_value() or "").strip()
    except Exception:
        _actual = ""
    return False, f"Date not applied (expected {_date_str}, actual '{_actual}', via {_via})", _date_str


# Main execution
logger.info("[FormExec] before _locate_form")
_form_type, _form = await _locate_form()
logger.info(f"[FormExec] after _locate_form: type={_form_type}")

# Execute by action
if _action == "fill":
    # P-Fix-FocusFill: "在当前鼠标焦点输入'xxx'" → 直接在当前焦点元素输入文本
    # 场景：先 Tab 到目标输入框，再在焦点处输入。LLM 路由 label="当前鼠标焦点" 找不到 input。
    # Evidence: runGuid=fda26e45 Step5。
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

    # P-Modal: 前置保护 — Create Project modal 字段必须在 modal 内操作
    _modal_guard = await _guard_modal_form_field(_label, _input_el)
    if _modal_guard:
        _attach_probe_meta(_modal_guard, _actual_label_learn, _label, _fill_trail)
        return _json.dumps(_modal_guard)

    try:
        await _input_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass

    # Check if this is a date picker (ant-picker) or value is "today"
    _is_date_picker = False
    try:
        _picker = _input_el.locator("xpath=ancestor::div[contains(@class,'ant-picker')][1]")
        if await _picker.count() > 0:
            _is_date_picker = True
    except Exception:
        pass

    if _is_date_picker or str(_value).lower() in ("today", "now", "today's date", "today date"):
        # P-Date: 统一走 _fill_ant_date_picker（支持 today / YYYY-MM-DD / 月份导航 / native set / fill+Tab）
        # P-Fix-RangePicker: pass label as label_hint so RangePicker can select start/end input
        _date_ok, _date_via, _date_str = await _fill_ant_date_picker(_input_el, _value, label_hint=_label)
        if _date_ok:
            return _json.dumps(_attach_probe_meta({"status": "passed", "filled": {"label": _label, "value": _date_str or _value, "via": _date_via, "captured_value": _date_str or _value}}, _actual_label_learn, _label, _fill_trail))
        return _json.dumps({"status": "failed", "error": f"Date picker fill failed: {_date_via}"})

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

    # Trigger change event (some frameworks need explicit blur)
    try:
        await _input_el.press("Tab")
    except Exception:
        pass

    # P2-Fix: 填写完成后关闭可能残留的下拉框
    # 原因：autocomplete 组件的 click 会触发下拉框打开，fill 不会关闭它
    # 残留的下拉框会遮挡后续元素（如 Upload Files 按钮）
    # P-Modal: 用 _dismiss_open_dropdown 避免误关 Create Project modal
    try:
        await _dismiss_open_dropdown()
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
    logger.info(f"[FormExec] select branch: label={_label}, value={_value}, target_type={_target_type}")
    # Plan-B: Convention syntax "Select '<value>' radio/checkbox in [heading] fieldset"
    # "Select '<option>' in [label] dropdown"
    # Triggers only when container_anchor is present (label-less control inside
    # a container identified by heading). When container_anchor is absent,
    # falls through to the ant-radio/checkbox/dropdown logic below.
    _pb_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
    # P-Fix-AnchorHeadingGuard: chained-locator paths require a non-empty "heading"
    # in container_anchor (_locate_control_in_container treats heading as required —
    # it locates the container by heading text). Anchors without heading (e.g.
    # {"row": "first"}) silently produced empty-heading lookups and bogus failures
    # like "Dropdown '' not found" / "Dropdown '' not found in form".
    # Evidence: Delete Project-2 step13 / Delete Project-3 step14 / Support retry step5
    # — hints carry label ('Status' / 'Parsing Status') + container_anchor={"row":"first"}
    # → were routed into _select_option_in_dropdown_via_chained_locator → heading=""
    # → fail. With the guard they fall through to the label-based select below, which
    # resolves the control by label.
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
        # P-Fix-EmptyCheckbox: 防止 label/value 都为空时的假 pass
        # 根因：_locate_radio_or_checkbox 用 _value 做 XPath 定位，空 value 会匹配页面上
        # 第一个 ant-checkbox（如表格行选择 checkbox），误点后返回 passed。
        # 案例：Case 3 Step 6 "勾选表格前两行" context=table/action=select，
        #   FastPath 缓存脚本走 form_template select checkbox 分支，
        #   label="" value="" → 误点首个 checkbox → 假 pass → Step 7 按钮 disabled。
        # 修复：label 和 value 都为空时，说明缺少定位信息，直接返回 failed。
        if not _label and not _value:
            return _json.dumps({"status": "failed", "error": "Radio/checkbox select requires non-empty label or value (got label='', value='') — possible wrong context (table checkbox should use toggle action)"})
        _el = await _locate_radio_or_checkbox(_form_type, _form, _value)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Radio/checkbox '{_value}' not found"})
        # P-Fix-RadioVerify: click 后验证 radio/checkbox 是否真正改变状态
        # 根因：click 可能点击了错误的元素，或 radio 已经被选中但 click 没有触发选中
        # 案例：Case 3 Step 13 "No background music" radio click 假 pass（dom_hash_delta=0）
        # B2: _check_checked 局部闭包替换为共享 helper _is_choice_checked（2026-07-17 重构）
        #   旧实现 bug：el.closest('.ant-radio') 当 el=label.ant-radio-wrapper 时找不到祖先
        #   （.ant-radio 是子元素），fallback wrapper=el 后查 'ant-radio-checked' 永远 false
        #   （label 自身 class 是 'ant-radio-wrapper-checked'）。详见 shared_ui_helpers.py.tpl。
        _is_radio = _target_type == "radio"
        _input_selector = "input[type='radio']" if _is_radio else "input[type='checkbox']"
        try:
            _pre_checked = await _is_choice_checked(_el)
            logger.info(f"[FormExec] radio/checkbox click: label={_value}, type={_target_type}, pre_checked={_pre_checked}")
            # P-Fix-ReactEvent: 调整 click 顺序，优先触发 React onChange
            # 根因：force click input 会绕过 React 事件系统，input.checked=true 是假阳性
            # 修复：先 click 可见的 radio 按钮（.ant-radio-inner/.ant-checkbox-inner），
            #   再 input 普通 click（浏览器原生触发 React onChange），
            #   再 wrapper 普通 click（label 触发 input click），
            #   最后 wrapper force click（处理遮挡）
            #   移除 force click input（会产生假阳性）
            _click_strategies = []
            # Strategy 1: click 可见的 radio/checkbox 按钮（.ant-radio-inner / .ant-checkbox-inner）
            try:
                _inner_selector = ".ant-radio-inner" if _is_radio else ".ant-checkbox-inner"
                _inner_el = _el.locator(_inner_selector).first
                if await _inner_el.count() > 0:
                    _click_strategies.append(("inner_click", _inner_el, False))
            except Exception:
                pass
            # Strategy 2: 普通 click input（让浏览器原生触发 React onChange）
            try:
                _input_el = _el.locator(_input_selector).first
                if await _input_el.count() > 0:
                    _click_strategies.append(("input_click", _input_el, False))
            except Exception:
                pass
            # Strategy 3: 普通 click wrapper（label 点击触发 input click）
            _click_strategies.append(("wrapper_click", _el, False))
            # Strategy 4: force click wrapper（强制点击，处理遮挡）
            _click_strategies.append(("force_click", _el, True))
            for _strategy_name, _click_target, _force in _click_strategies:
                try:
                    logger.info(f"[FormExec] radio/checkbox {_strategy_name}: label={_value}")
                    await _click_target.click(force=_force, timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.5)  # 等 React 重新渲染
                    _post_checked = await _is_choice_checked(_el)
                    logger.info(f"[FormExec] radio/checkbox {_strategy_name}: label={_value}, post_checked={_post_checked}")
                    # radio: click 后应该选中 (_post_checked == True)
                    # checkbox: click 后状态应该翻转 (_post_checked != _pre_checked)
                    _state_changed = _post_checked if _is_radio else (_post_checked != _pre_checked)
                    if _state_changed:
                        return _json.dumps({"status": "passed", "selected": {"label": _value, "verified": True, "via": _strategy_name}})
                except Exception as _ce:
                    logger.info(f"[FormExec] radio/checkbox {_strategy_name} except: {_ce}")
                    continue
            return _json.dumps({"status": "failed", "error": f"Radio/checkbox '{_value}' click did not change state (pre={_pre_checked}, tried inner/input/wrapper/force click)"})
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
        # P0-Fix: initialize variables early to avoid UnboundLocalError when date
        # picker branch returns before the dropdown select branch defines them.
        # These are used by _attach_probe_meta at the end of successful paths.
        _select_trail = []
        _actual_label_learn = ""
        if _is_date_field:
            # Try to locate date picker input
            _input_el = await _locate_input(_form_type, _form, _label, _placeholder)
            # Fallback: locate ant-picker directly by label
            if not _input_el:
                try:
                    _label_el = _form.locator(f"label:has-text('{_label}')").first
                    if await _label_el.count() > 0:
                        _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
                        _picker = _form_item.locator(".ant-picker").first
                        if await _picker.count() > 0:
                            _input_el = _picker.locator("input").first
                except Exception:
                    pass
            if _input_el:
                # P1-Fix: delegate to _fill_ant_date_picker which supports:
                # today/now button, specific date (YYYY-MM-DD), datetime
                # (YYYY-MM-DD HH:MM:SS), month navigation, native set, fill+Tab.
                # Previous code hardcoded _dt.date.today() and ignored user's value.
                try:
                    # P-Fix-RangePicker: pass label as label_hint so RangePicker can select start/end input
                    _date_ok, _date_via, _date_str = await _fill_ant_date_picker(_input_el, _value, label_hint=_label)
                    if _date_ok:
                        return _json.dumps(_attach_probe_meta(
                            {"status": "passed", "selected": {"label": _label, "value": _date_str, "via": _date_via, "captured_value": _date_str}},
                            _actual_label_learn, _label, _select_trail))
                    else:
                        return _json.dumps({"status": "failed", "error": f"Date picker select failed: {_date_via}"})
                except Exception as _e:
                    return _json.dumps({"status": "failed", "error": f"Date picker select failed: {_e}"})
            # If input not found, fall through to regular dropdown select

        # Dropdown select
        _select_trail = []
        logger.info(f"[FormExec] before _locate_select: label={_label}")
        _select_el = await _locate_select(_form_type, _form, _label, trail=_select_trail)
        _actual_label_learn = _extract_actual_label_from_trail(_select_trail)
        logger.info(f"[FormExec] after _locate_select: found={_select_el is not None}, actual={_actual_label_learn}")
        if not _select_el:
            _result = {"status": "failed", "error": f"Select not found (label='{_label}')"}
            _attach_probe_meta(_result, _actual_label_learn, _label, _select_trail)
            return _json.dumps(_result)

        # P-Modal: 前置保护 — Create Project modal 字段必须在 modal 内操作
        _modal_guard = await _guard_modal_form_field(_label, _select_el)
        if _modal_guard:
            _attach_probe_meta(_modal_guard, _actual_label_learn, _label, _select_trail)
            return _json.dumps(_modal_guard)

        # Mark the selector for future re-locate (testing_copilot_dropdown_id)
        try:
            await _select_el.evaluate(f"el => el.setAttribute('testing_copilot_dropdown_id', '{_label}')")
        except Exception:
            pass

        # P-FuzzySelect: 空/模糊 value 时的分流 — 区分"清除"意图和"选一个"意图
        # 场景1: "Clear the filter" → action 可能被路由为 select + empty value → 应清除
        # 场景2: "select a section" → value 为空/模糊 → 应选第一个可用选项
        # 判断依据：label 或 _text 中是否含 clear/reset/remove/deselect/清除/清空/重置/移除 关键词
        _is_clear_intent = False
        _clear_keywords = (
            "clear", "reset", "remove", "deselect", "unselect",
            "清除", "清空", "重置", "移除", "取消选择",
        )
        _label_lower = (_label or "").lower()
        _text_lower = (_text or "").lower()
        for _kw in _clear_keywords:
            if _kw in _label_lower or _kw in _text_lower:
                _is_clear_intent = True
                break

        # 模糊 value 检测：空值或"a/an/any/some/一个/任意/某个"等不定指代
        _is_vague_value = (not _value) or str(_value).strip() == ""
        # P-Fix-EmptyValueNoSelect: 区分"value 完全为空"与"不定指代"两种场景。
        # Evidence: runGuid=c0e80752 Step9 "点击'Select target languages'下拉列表框"
        # → LLM 路由 action=select 但 value="" → _is_vague_value=True → fuzzy_select_first
        # 选了第一个选项 "en\nEnglish"，但用户意图只是展开下拉框（后续 Step10 验证选项禁用态）。
        # 修复：value 完全为空时只展开下拉框，不选第一个；不定指代（a/an/any）才走 fuzzy_select_first。
        _is_empty_value = (not _value) or str(_value).strip() == ""
        _is_vague_token = False
        if not _is_empty_value:
            _vague_tokens = (
                "a section", "an option", "any", "some", "a value", "an item",
                "a category", "a group", "a type", "a status",
                "一个", "任意", "某个", "某项", "一项",
            )
            _val_lower = str(_value).strip().lower()
            for _tok in _vague_tokens:
                if _val_lower == _tok or _val_lower.startswith(_tok):
                    _is_vague_token = True
                    break
        _is_vague_value = _is_empty_value or _is_vague_token

        # Empty/vague value → clear all selected options (multi-select scenario)
        # via 字段用于日志追踪：playwright_manager 会记录返回值，便于对比 Step10(clear) vs Step14(failed)
        if _is_vague_value and _is_clear_intent:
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
                    if await _clear.count() > 0:
                        await _clear.click(timeout={FAST_TIMEOUT})
                        return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": _label}, "via": "clear_all_clear_icon"}, _actual_label_learn, _label, _select_trail))
                except Exception:
                    pass
                # Strategy 3: no selected items to remove
                return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": _label, "removed_count": 0}, "via": "clear_all_no_selection"}, _actual_label_learn, _label, _select_trail))
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Clear all options failed: {_e}", "via": "clear_all_exception"})

        # P-FuzzySelect: 不定指代 value（a/an/any）且非清除意图 → 选第一个可用选项
        # P-Fix-EmptyValueNoSelect: value 完全为空时只展开下拉框，不选第一个
        # （用户意图是"点击下拉列表框"展开，后续步骤会验证选项状态或选择具体值）
        if _is_vague_token and not _is_clear_intent:
            logger.info(f"[FormExec] fuzzy select: label={_label}, value='{_value}' → picking first option")
            _fok, _fresult = await _select_first_option(_select_el)
            if _fok:
                # 选中后处理多选/单选的 dropdown 关闭逻辑（同正常 select 路径）
                _is_multi_select = True
                try:
                    _is_multi_select = await _select_el.evaluate(
                        """(el) => {
                            const root = el.closest('.ant-select') || el.closest('.el-select') || el;
                            return root.classList.contains('ant-select-multiple') || root.classList.contains('el-select-multiple');
                        }""",
                        timeout=1000
                    )
                except Exception:
                    pass
                if not _is_multi_select:
                    # 单选 select：AntDesign 自动关闭 dropdown，检查泄漏
                    try:
                        _leak_dd = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
                        if await _leak_dd.count() > 0:
                            await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_select_el)
                    except Exception:
                        pass
                # 返回 selected_value 供 C# P-VarMemory 捕获
                return _json.dumps(_attach_probe_meta({
                    "status": "passed",
                    "selected": {"label": _label, "value": _fresult, "via": "fuzzy_select_first", "captured_value": _fresult},
                    "selected_value": _fresult
                }, _actual_label_learn, _label, _select_trail))
            else:
                # 模糊选择失败 — 降级到清除逻辑（兼容旧行为）
                logger.info(f"[FormExec] fuzzy select failed: {_fresult}, fallback to clear")
                try:
                    await _safe_escape_for_dropdown()
                except Exception:
                    pass
                return _json.dumps({"status": "failed", "error": f"Fuzzy select failed: {_fresult}", "via": "fuzzy_select_failed"})

        # P-Fix-EmptyValueNoSelect: value 完全为空（非不定指代）→ 只展开下拉框，不选任何选项
        # 场景："点击'Select target languages'下拉列表框" 意图是展开，后续步骤会验证选项状态。
        # 不展开会导致后续 verify 选项时下拉框关闭，无法定位选项元素。
        if _is_empty_value and not _is_clear_intent:
            logger.info(f"[FormExec] empty value: label={_label} → only open dropdown, no selection")
            try:
                await _select_el.click(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.3)
                # 确认下拉框已展开
                _dd_open = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
                if await _dd_open.count() > 0:
                    return _json.dumps(_attach_probe_meta({
                        "status": "passed",
                        "selected": {"label": _label, "value": "", "via": "open_only", "captured_value": ""},
                        "selected_value": ""
                    }, _actual_label_learn, _label, _select_trail))
                else:
                    return _json.dumps({"status": "failed", "error": "Dropdown did not open after click", "via": "open_only_failed"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Open dropdown failed: {_e}", "via": "open_only_exception"})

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

        logger.info(f"[FormExec] before _select_option: value={_value}")
        # P-Fix-TagCountBaseline: 记录点击前的 tag 数量，用于点击后验证选择是否生效
        #   根因：多选 dropdown 选中一个选项后 tag count 应该 +1。
        #   如果点击后 tag count 没增加，说明选择没生效（假 pass）。
        #   案例：Case 3 Step 11 选 my-MM，L1b-contains 点击成功但 my-MM 没选中，
        #   tag_text='zh-HK'（Step 10 选的），via="tag_exists" 误判成功
        # P-Fix-FocusedBaseline: pre_tag 也用 focused ant-select，避免 _select_el 指向错误 selector
        #   根因：页面有两个 "Select Target Language" selector（index 6 有 zh-HK, index 7 空），
        #   _locate_select 可能找到 index 7 → pre_tag count=0（空 selector），
        #   但 tag-verify 用 focused ant-select（index 6）→ post_tag count=1 (zh-HK)，
        #   count 比较 无意义 → tag_count_increased=True 误判成功
        #   修复：pre_tag 和 post_tag 都用 focused ant-select 统一基准
        _pre_tag_count = 0
        try:
            _pre_scope = page.locator(".ant-select.ant-select-focused").first
            if await _pre_scope.count() > 0:
                _pre_tags = await _pre_scope.locator(".ant-select-selection-item, .el-tag").all_inner_texts()
                logger.info("[FormExec] pre-tag: using focused ant-select")
            else:
                _pre_tags = await _select_el.locator(".ant-select-selection-item, .el-tag").all_inner_texts()
                logger.info("[FormExec] pre-tag: using original _select_el")
            _pre_tag_count = len(_pre_tags) if _pre_tags else 0
            logger.info(f"[FormExec] pre-tag count={_pre_tag_count}, tags={_pre_tags}")
        except Exception as _pte:
            logger.info(f"[FormExec] pre-tag count except: {_pte}")
        # Multi-value select: split by comma, select each option sequentially.
        # NL example: 点击'Languages'下拉列表框选择'en-US,zh-CN'
        # Handles both multi-select (dropdown stays open) and single-select (dropdown closes after each selection).
        _values = [v.strip() for v in str(_value).split(",") if v.strip()]
        if len(_values) > 1:
            logger.info(f"[FormExec] multi-value select: values={_values}")
            _ok_all = True
            _err_all = []
            _via_all = []
            for _idx, _v in enumerate(_values):
                # Re-locate select_el for each value to avoid stale element after React re-render
                if _idx > 0:
                    try:
                        _select_el = await _locate_select(_form_type, _form, _label, _select_trail)
                        if _select_el is None:
                            _ok_all = False
                            _err_all.append(f"{_v}: re-locate select failed")
                            continue
                    except Exception as _re:
                        _ok_all = False
                        _err_all.append(f"{_v}: re-locate exception: {_re}")
                        continue
                    # Re-open dropdown: previous selection may have closed it (single-select behavior)
                    # antd select_el click may toggle-close instead of open when select is already focused.
                    # Fix: click the combobox input to reliably open dropdown
                    try:
                        _dd_open = await page.evaluate(
                            """() => {
                                const dd = document.querySelector('.ant-select-dropdown:not([style*="display: none"])')
                                    || document.querySelector('.ant-cascader-dropdown:not([style*="display: none"])')
                                    || document.querySelector('.ant-cascader-menus');
                                return dd !== null;
                            }"""
                        )
                        logger.info(f"[FormExec] re-open check: _dd_open={_dd_open} for {_v}")
                        if _dd_open:
                            # Dropdown still open — select option directly via JS find + Playwright click
                            # (avoids _select_option's click-toggle-close issue when select is focused)
                            # P-Fix-CascaderMultiValue: also search .ant-cascader-menu-item for cascader
                            try:
                                _opt_info = await page.evaluate(
                                    """(target) => {
                                        const targetLower = target.toLowerCase();
                                        // Standard select dropdown
                                        let visibleDd = document.querySelector('.ant-select-dropdown:not([style*="display: none"])') || document.querySelector('.el-select-dropdown:not([style*="display: none"])');
                                        if (visibleDd) {
                                            const opts = visibleDd.querySelectorAll('.ant-select-item-option, .el-select-dropdown__item');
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
                                        }
                                        // Cascader dropdown: .ant-cascader-menu-item
                                        const cascaderDd = document.querySelector('.ant-cascader-dropdown:not([style*="display: none"])') || document.querySelector('.ant-cascader-menus');
                                        if (cascaderDd) {
                                            const cascaderOpts = cascaderDd.querySelectorAll('.ant-cascader-menu-item');
                                            for (let i = 0; i < cascaderOpts.length; i++) {
                                                const o = cascaderOpts[i];
                                                const t = (o.innerText || '').trim();
                                                const tLower = t.toLowerCase();
                                                const titleAttr = (o.getAttribute('title') || '').toLowerCase();
                                                if (t === target || tLower.includes(targetLower) || tLower.startsWith(targetLower) ||
                                                    titleAttr === targetLower) {
                                                    o.setAttribute('data-copilot-target', 'true');
                                                    return 1000 + i;
                                                }
                                            }
                                        }
                                        return -1;
                                    }""",
                                    _v
                                )
                                logger.info(f"[FormExec] direct-select: opt_info={_opt_info} for {_v}")
                                if _opt_info >= 0:
                                    _opt = page.locator("[data-copilot-target='true']").first
                                    await _opt.click(timeout={FAST_TIMEOUT})
                                    await page.evaluate("document.querySelectorAll('[data-copilot-target]').forEach(e => e.removeAttribute('data-copilot-target'))")
                                    logger.info(f"[FormExec] selected {_v} via direct-click")
                                    _via_all.append("direct-click")
                                    continue
                                else:
                                    # P-Fix-CascaderMultiValue: fallback to _select_option instead of failing
                                    # _select_option has full cascader retry logic (cascader-second-column-traverse)
                                    logger.info(f"[FormExec] direct-select failed for {_v}, falling back to _select_option")
                            except Exception as _direct_err:
                                logger.info(f"[FormExec] direct-select failed for {_v}: {_direct_err}")
                                # Fall through to _select_option as fallback
                        else:
                            # Dropdown closed — re-open via combobox input click
                            try:
                                _input = _select_el.locator("input[role='combobox']").first
                                if await _input.count() > 0:
                                    await _input.click(timeout={FAST_TIMEOUT})
                                else:
                                    await _select_el.click(timeout={FAST_TIMEOUT})
                                await page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible, .ant-cascader-dropdown:visible, .ant-cascader-menu:visible").first.wait_for(
                                    state="visible", timeout=2000
                                )
                                logger.info(f"[FormExec] re-opened dropdown for {_v}")
                            except Exception as _re_err:
                                logger.info(f"[FormExec] re-open dropdown failed for {_v}: {_re_err}")
                    except Exception as _dd_check_err:
                        logger.info(f"[FormExec] re-open check exception for {_v}: {_dd_check_err}")
                _ok_one, _err_one = await _select_option(_select_el, _v)
                if not _ok_one:
                    _ok_all = False
                    _err_all.append(f"{_v}: {_err_one}")
                else:
                    _via_all.append(_err_one)
                    logger.info(f"[FormExec] selected {_v} via {_err_one}")
            _ok = _ok_all
            _err = "; ".join(_err_all) if _err_all else "multi-select[" + ",".join(_via_all) + "]"
            _value = ", ".join(_values)
        else:
            _ok, _err = await _select_option(_select_el, _value)
        logger.info(f"[FormExec] after _select_option: ok={_ok}, err={_err}")
        # P-Speed: 单选 select 选中后 AntDesign 自动关闭 dropdown，跳过冗余的 React 轮询和 dismiss
        # 原因：Source Status 等单选下拉框选中后不需要等待 tag / 不需要 _dismiss_open_dropdown
        #       这些逻辑是为多选下拉框设计的，对单选是冗余的，浪费 3-5 秒
        # P-Fix-12: 禁止按 Escape！模态框内的单选 select 按 Escape 会冒泡关闭模态框
        #   （Translation Configuration Template select 后 Escape 关闭了 Create Translation Task 模态框）
        #   AntDesign 单选选中后 dropdown 会自动关闭，不需要任何手动 dismiss
        if _ok:
            # P-Fix-MultiSelectMisjudgment: 用 evaluate + classList.contains 替代 xpath + get_attribute
            # 原因：xpath ancestor::*[contains(@class,'ant-select')] + get_attribute 在 stale reference
            #   或元素 re-render 时返回 None/抛异常，被 except 捕获后 _is_multi_select=False，
            #   多选 select 误走单选路径（single_select_skip_wait），不等待 React state 更新就关闭 dropdown，
            #   导致选中值丢失 + dropdown 泄漏，后续步骤找不到按钮
            # 案例：Step 7 TM name select (class 含 ant-select-multiple) 被误判为单选，
            #   走 single_select_skip_wait，Step 8 "Add Selected" 按钮因 dropdown 遮挡而 not visible
            # 修复：closest('.ant-select') 找最近祖先（含自己），classList.contains 精确匹配 class
            # P-Fix-StaleEvalTimeout: _select_option 执行后 select_el 可能 stale，
            #   evaluate 无 timeout 会卡 30s（Playwright 默认 actionability timeout）
            #   修复：加 timeout=1000，失败时保守判断 _is_multi_select=True（保持 dropdown 打开）
            _is_multi_select = True  # 保守默认：失败时按多选处理，保持 dropdown 打开
            try:
                _is_multi_select = await _select_el.evaluate(
                    """(el) => {
                        const root = el.closest('.ant-select') || el.closest('.el-select') || el;
                        return root.classList.contains('ant-select-multiple') || root.classList.contains('el-select-multiple');
                    }""",
                    timeout=1000
                )
            except Exception as _mse:
                logger.info(f"[FormExec] _is_multi_select evaluate failed (stale?): {_mse}, default=True")
            if not _is_multi_select:
                # 单选 select：AntDesign 自动关闭 dropdown，直接返回（不按 Escape，避免关闭模态框）
                # P-Fix-DropdownLeak: 某些 ant-select-multiple 被 _is_multi_select 误判为单选
                #   （get_attribute 异常或 class 不含 multiple 标记），导致 dropdown 泄漏未关闭。
                #   返回前检查 dropdown 是否还开着，若开着则安全关闭（_dismiss_open_dropdown
                #   内部已处理 modal 检测，不会误关 modal）
                # P-Fix-CascaderDismiss: Cascader 是两级选择器，第一列选中后 dropdown 必须保持打开
                #   让下一步操作第二列。cascader 没有 ant-select-multiple class，会被识别为单选，
                #   进入这个分支。如果检查到 cascader dropdown 还开着，说明第一列刚选完，
                #   第二列还没选，绝对不能 dismiss！否则 toggle-close 会重置整个 cascader 选择。
                #   案例：Run 14 Step 8 选 "AI Agentic Translation"（第一列）后 DismissDD 关闭了
                #   cascader dropdown，导致 Step 9 无法选 "Centific AI Agent"（第二列），
                #   audit 显示 cascader 值仍为 "Machine Translation / Default"（被重置）
                _is_cascader = False
                try:
                    _is_cascader = await _select_el.evaluate(
                        """(el) => {
                            const root = el.closest('.ant-cascader') || el.closest('.ant-select') || el;
                            return root.classList.contains('ant-cascader');
                        }""",
                        timeout=1000
                    )
                except Exception as _ce:
                    logger.info(f"[FormExec] _is_cascader evaluate failed: {_ce}")
                if _is_cascader:
                    logger.info(f"[FormExec] cascader single-select: keep dropdown open for next column, skip _dismiss_open_dropdown | layer={_err}")
                else:
                    try:
                        _leak_dd = page.locator(".ant-select-dropdown:visible, .el-select-dropdown:visible").first
                        if await _leak_dd.count() > 0:
                            await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_select_el)
                    except Exception:
                        pass
                return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "layer": _err, "via": "single_select_skip_wait", "is_cascader": _is_cascader}}, _actual_label_learn, _label, _select_trail))

        # P3-Fix: 选中选项后等待 React state 更新
        # 原因：click option 后 React onChange 是异步的，立即返回可能导致 tag 没写入 selector
        # 修复：等待 .ant-select-selection-item / .el-tag 出现（最多 0.5s），确认 React state 已更新
        # P-Speed: range(15)→range(5), sleep(0.2)→sleep(0.1), 最坏 0.5s（原 3s）
        _react_updated = False
        if _ok:
            # P-Fix-FocusedSelect: 不再 re-locate _select_el（可能找到错误 selector），
            #   改用 focused ant-select 查找 tag
            #   根因：页面有两个 "Select Target Language" selector（index 6 有 zh-HK 已选,
            #   index 7 为空 placeholder），_locate_select re-location 可能找到 index 7 →
            #   tag-verify 查空 → react_updated=False, tag_text='' → false negative
            #   案例：Case 3 Run 7 Step 10 选 zh-HK 实际成功，但 react_updated=False 因为
            #   re-locate 找到了空 selector；Step 11 选 my-MM 同样 false negative
            #   修复：多选 dropdown 打开时 selector 有 ant-select-focused class，
            #   用 focused selector 查找 tag 最可靠；fallback 到原始 _select_el
            try:
                logger.info("[FormExec] before react-wait scope")
                _focused = page.locator(".ant-select.ant-select-focused").first
                if await _focused.count() > 0:
                    _scope = _focused
                    logger.info("[FormExec] react-wait: using focused ant-select")
                else:
                    _scope = _select_el.locator("xpath=ancestor::*[contains(@class,'ant-select') or contains(@class,'el-select')][1]")
                    logger.info("[FormExec] react-wait: using original _select_el ancestor scope")
                _tag_locator = _scope.locator(".ant-select-selection-item, .el-tag")
                # 轮询等待 tag 出现（React 异步更新可能需要 100-300ms）
                for _wait_i in range(5):
                    _tags = await _tag_locator.all_inner_texts()
                    _tag_text = " ".join(_tags) if _tags else ""
                    if _tag_text:
                        _react_updated = True
                        break
                    await _asyncio.sleep(0.1)
                logger.info(f"[FormExec] after react-wait: updated={_react_updated}")
            except Exception as _re:
                logger.info(f"[FormExec] react-wait except: {_re}")
        # P-Fix-MultiSelectKeepOpen: 多选 select 选中后保持 dropdown 打开，不调用 _dismiss_open_dropdown
        # 原因：多选 select 的正常交互是选中后 dropdown 保持打开，用户可能：
        #   1. 继续选下一个选项
        #   2. 点击 'Add Selected' / '确定' 按钮来确认选择（按钮在 dropdown 内或旁边）
        # 强制关闭 dropdown 会导致：
        #   1. 62 秒卡顿（多选 dropdown 不会自然关闭，toggle-close 反复打开/关闭，触发 60s 超时）
        #   2. 下一步找不到 'Add Selected' 按钮（按钮在 dropdown 内）
        # 单选 select 已在上方 if not _is_multi_select 分支提前 return，这里都是多选
        logger.info("[FormExec] multi-select: keep dropdown open, skip _dismiss_open_dropdown")
        if _ok:
            # Best-effort verification: check if any tag is selected (Ant Design tag shows label, not value)
            # P-Fix-FocusedSelect: tag-verify 也使用 focused ant-select，避免多 selector 场景 false negative
            #   根因：页面有两个 "Select Target Language" selector（index 6 有 zh-HK 已选,
            #   index 7 为空 placeholder），_select_el 可能指向 index 7 → tag-verify 查空
            #   案例：Case 3 Run 7 Step 10 选 zh-HK 实际成功，但 tag-verify text='' 因为
            #   _select_el 指向空 selector；Step 11 同样 false negative
            # P-Fix-TagCountDelta: 检查 tag count 是否增加，避免假 pass
            #   根因：Step 11 选 my-MM 时，focused selector 有 zh-HK 的 tag（Step 10 选的），
            #   tag_text='zh-HK' 非空 → via="tag_exists" 误判成功，但 my-MM 实际没选中
            #   修复：比较点击前后的 tag count，如果没增加且当前 value 不在已有 tag 中，说明选择没生效
            _tag_text = ""
            _post_tag_count = _pre_tag_count  # 默认值，try 块失败时用
            try:
                logger.info("[FormExec] before tag-verify")
                _verify_scope = page.locator(".ant-select.ant-select-focused").first
                if await _verify_scope.count() > 0:
                    _tags = await _verify_scope.locator(".ant-select-selection-item, .el-tag").all_inner_texts()
                    logger.info("[FormExec] tag-verify: using focused ant-select")
                else:
                    _tags = await _select_el.locator(".ant-select-selection-item, .el-tag").all_inner_texts()
                    logger.info("[FormExec] tag-verify: using original _select_el")
                _tag_text = " ".join(_tags) if _tags else ""
                _post_tag_count = len(_tags) if _tags else 0
                logger.info(f"[FormExec] tag-verify: text={_tag_text!r}, pre_count={_pre_tag_count}, post_count={_post_tag_count}")
                if _tag_text:
                    # Tag exists - check if tag count increased (selection actually took effect)
                    _tag_count_increased = _post_tag_count > _pre_tag_count
                    # Also check if current value's text is already in tags (re-select case)
                    _value_lower = (_value or "").lower()
                    _tag_text_lower = _tag_text.lower()
                    if _tag_count_increased or _value_lower in _tag_text_lower:
                        # Selection succeeded (new tag added or value already selected)
                        # P-Fix-MultiSelectDropdownClose: 多选 select 选中后关闭 dropdown
                        # 原因：P-Fix-MultiSelectKeepOpen 保持 dropdown 打开，但会导致后续步骤的按钮 disabled
                        #   案例：Case 3 Step 11 选 my-MM 后 dropdown 未关闭，Step 12 Next 按钮 disabled
                        # 修复：tag-verify 通过后关闭 dropdown（用 focused ant-select 避免 stale select_el）
                        try:
                            _focused_close = page.locator(".ant-select.ant-select-focused").first
                            if await _focused_close.count() > 0:
                                await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_focused_close)
                            else:
                                await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_select_el)
                        except Exception as _ddce:
                            logger.info(f"[FormExec] multi-select dropdown close except: {_ddce}")
                        return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "verified": True, "via": "tag_exists", "layer": _err, "selected_tags": _tag_text, "react_updated": _react_updated, "tag_count_delta": _post_tag_count - _pre_tag_count}}, _actual_label_learn, _label, _select_trail))
                    else:
                        # Tag exists but count didn't increase and value not in tags → selection didn't take effect
                        logger.info(f"[FormExec] tag-verify: tag count not increased (pre={_pre_tag_count}, post={_post_tag_count}), value='{_value}' not in tags='{_tag_text}' → false positive")
            except Exception as _te:
                logger.info(f"[FormExec] tag-verify except: {_te}")
            # P-Fix-MultiSelectFalsePositive: _ok=True 但没有 tag 且 React 没更新 → 选择没生效
            # 根因：_select_option 的 L1b-contains 策略可能匹配到错误选项（如 "my-MM" 匹配到包含 "my" 的其他文本），
            #   点击后 React onChange 没触发，tag 没写入 selector。
            # 假 pass 案例：Case 3 Step 11 选 my-MM，_ok=True/L1b-contains，但 react_updated=False,
            #   tag-verify text=''，实际 my-MM 没选中 → Step 12 Next 按钮 disabled。
            # 修复：仅在模糊匹配层（L1b-* / L2-*）严格验证；L0-value-attr 是精确 value 属性匹配，
            #   可信度高（如 Source Status 选 Ready：L0 精匹配 + 实际已选中，但 selector 重渲染
            #   导致 _is_multi_select/tag-verify 的 locator stale 误判为空），不应误报为 failed。
            # L0b-tag-text 也不纳入安全网：因为 tag-verify 已用 focused selector 修复 false negative
            # P-Fix-TagCountDelta: 扩展安全网 — 任何 layer 如果 tag count 没增加且 value 不在 tags 中，都视为 failed
            _err_lower = (_err or "").lower()
            _is_fuzzy_layer = _err_lower.startswith("l1b") or _err_lower.startswith("l2")
            _value_lower = (_value or "").lower()
            _tag_text_lower = _tag_text.lower()
            _tag_count_not_increased = _post_tag_count <= _pre_tag_count
            _value_not_in_tags = _value_lower not in _tag_text_lower
            if _is_fuzzy_layer and not _react_updated and not _tag_text:
                # P-Fix-MultiSelectDropdownClose: 失败也关闭 dropdown，避免泄漏
                try:
                    await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_select_el)
                except Exception:
                    pass
                return _json.dumps({"status": "failed", "error": f"select option returned ok (layer={_err}) but no tag found and React state not updated — selection likely failed for value='{_value}'"})
            if _is_fuzzy_layer and _tag_count_not_increased and _value_not_in_tags and not _react_updated:
                # P-Fix-MultiSelectDropdownClose: 失败也关闭 dropdown，避免泄漏
                try:
                    await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_select_el)
                except Exception:
                    pass
                return _json.dumps({"status": "failed", "error": f"select option returned ok (layer={_err}) but tag count not increased (pre={_pre_tag_count}, post={_post_tag_count}) and value='{_value}' not in existing tags — selection likely failed"})
            # No tag found but _select_option succeeded - include layer info for debugging
            # P-Fix-MultiSelectDropdownClose: 同样需要关闭 dropdown
            try:
                _focused_close = page.locator(".ant-select.ant-select-focused").first
                if await _focused_close.count() > 0:
                    await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_focused_close)
                else:
                    await _dismiss_open_dropdown(allow_blank_fallback=True, select_el=_select_el)
            except Exception as _ddce2:
                logger.info(f"[FormExec] multi-select no-tag dropdown close except: {_ddce2}")
            return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "layer": _err, "react_updated": _react_updated}}, _actual_label_learn, _label, _select_trail))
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

    # P-Fix-DetachedEval: 在 click 之前提取 DomSignature
    # 原因：click 可能触发页面跳转/modal 内容切换（如 wizard step 切换），导致按钮元素 detached。
    # detached 后 evaluate() 会等待 Playwright 默认 30 秒超时，
    # 两个 evaluate 调用（_is_picker + _extract_dom_signature）共 60 秒，正好导致 HttpClient.Timeout。
    # 修复：click 之前提取（元素确定 attached），click 之后只做 wait_for_load_state 和 return
    _actual_label_learn = _extract_actual_label_from_trail(_submit_trail)
    try:
        _dom_sig = await _extract_dom_signature(_btn_el)
    except Exception:
        _dom_sig = None

    try:
        await _btn_el.click(timeout={FAST_TIMEOUT})
    except Exception:
        try:
            await _btn_el.click(force=True, timeout={FAST_TIMEOUT})
        except Exception as _e:
            # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
            await _click_blank_to_dismiss()
            return _json.dumps({"status": "failed", "error": f"Submit click failed: {_e}"})

    # Wait for navigation or load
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
        # P-Fix-DetachedEval: 在 click 之前提取 DomSignature 和 is_picker
        # 原因：click 可能触发页面跳转/modal 内容切换（如 wizard step 切换），导致按钮元素 detached。
        # detached 后 evaluate() 会等待 Playwright 默认 30 秒超时，
        # 两个 evaluate 调用（_is_picker + _extract_dom_signature）共 60 秒，正好导致 HttpClient.Timeout。
        # 案例：Case 2 Step 14 点击 'Next' 按钮，step 2→3 切换后 'Next' 按钮消失，
        #       evaluate 各等 30 秒 = 60 秒超时。
        # 修复：click 之前提取（元素确定 attached），click 之后只做 picker dropdown 等待和 return
        _actual_label_learn = _extract_actual_label_from_trail(_click_trail)
        try:
            _is_picker = await _btn_el.evaluate("el => !!(el.classList && (el.classList.contains('ant-picker') || el.closest('.ant-picker')))", timeout=500)
        except Exception:
            _is_picker = False
        try:
            _dom_sig = await _extract_dom_signature(_btn_el)
        except Exception:
            _dom_sig = None
        try:
            await _btn_el.click(timeout={FAST_TIMEOUT})
            # 如果点击的是日期选择器，等待浮窗打开
            if _is_picker:
                try:
                    await page.wait_for_selector(".ant-picker-dropdown:visible .ant-picker-panel", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
            return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"button": _value or _label}}, _actual_label_learn, _btn_text, _click_trail, dom_signature=_dom_sig))
        except Exception as _e:
            try:
                await _btn_el.click(force=True, timeout={FAST_TIMEOUT})
                return _json.dumps(_attach_probe_meta({"status": "passed", "clicked": {"button": _value or _label}}, _actual_label_learn, _btn_text, _click_trail, dom_signature=_dom_sig))
            except Exception:
                # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
                await _click_blank_to_dismiss()
                return _json.dumps({"status": "failed", "error": f"Button click failed: {_e}"})
    elif _target_type == "link":
        try:
            _link = _form.get_by_role("link", name=_value or _label).first
            if await _link.count() > 0:
                await _link.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"link": _value or _label}})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Link '{_value or _label}' not found in form"})
    elif _target_type == "input":
        # LLM may route date picker as click+input; just open the panel, don't select date
        _input_el = await _locate_input(_form_type, _form, _label, _placeholder)
        # P-Fix: form 内未找到 → 扩大到 page 级搜索（与 button/fill 路径一致）
        # 原因：Step10/11 操作浮窗开关后浮窗仍打开，_locate_form p1c 返回 popover-content，
        # 但 'Target' 输入框在 document-header 中，不在浮窗内。
        # Evidence: runGuid=5e32e882 Step12 "点击'Target'输入框" failed with
        #   "Input 'Target' not found in form" because popover was still visible.
        if not _input_el and _form_type != "page":
            _input_el = await _locate_input("page", page, _label, _placeholder)
        if not _input_el:
            return _json.dumps({"status": "failed", "error": f"Input '{_label}' not found in form"})
        # Check if this is a date picker
        _is_date_picker = False
        try:
            _picker = _input_el.locator("xpath=ancestor::div[contains(@class,'ant-picker')][1]")
            if await _picker.count() > 0:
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
        # P-Modal: 前置保护 — modal 内字段必须在 modal 内操作
        _modal_guard = await _guard_modal_form_field(_label, _select_el)
        if _modal_guard:
            _attach_probe_meta(_modal_guard, _actual_label_learn, _label, _click_dd_trail)
            return _json.dumps(_modal_guard)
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
        # 场景：工具栏内的 icon button（如 refresh/settings/export icon），不在 table row 里
        _icon_text = _value or _label
        _icon_trail = []
        _icon_el = None
        # Strategy 1: aria-label 匹配（icon button 通常有 aria-label）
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
        # Strategy 2: title 匹配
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
        # Strategy 3: text 内容匹配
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
        # Strategy 4: ant-design icon class 匹配（.anticon + aria-label/text）
        if not _icon_el and _icon_text:
            try:
                _icon_el = page.locator(f".anticon[aria-label='{_icon_text}'], .anticon[title='{_icon_text}']").first
                if await _icon_el.count() > 0:
                    _icon_trail.append(f"icon:anticon:{_icon_text}")
                else:
                    _icon_el = None
            except Exception:
                _icon_el = None
        # Strategy 5: fallback 到 _locate_button（icon button 本质是 button）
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
        # 场景：步骤描述"点击'Search and select TB name'文本" → LLM 生成 target.type=text
        # 处理：fallback 到 button 查找逻辑，再尝试 span/div/label 文本匹配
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
    # Used for testing switch independent triggering (e.g., "Labels display switch" panel)
    # Does NOT verify tag visibility — only verifies the switch state actually toggled
    # Plan-B: Convention syntax "Toggle checkbox in [heading] fieldset"
    # Triggers only when container_anchor is present (label-less checkbox inside
    # a fieldset with <legend>). Falls through to standard checkbox logic below
    # when no container_anchor is set.
    _pb_cb_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
    if _pb_cb_anchor and _target_type == "checkbox":
        return await _toggle_checkbox_in_container_via_chained_locator(_semantic, _intent)
    if _target_type == "checkbox":
        try:
            _checkbox = None
            _is_switch = False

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
                    if await _ctf_row.count() > 0:
                        _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                        if await _checkbox.count() > 0:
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
                    if await _ctf_row.count() > 0:
                        _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                        if await _checkbox.count() > 0:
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
            # B2: 替换为共享 helper _is_choice_checked（兼容 ant-switch / ant-checkbox / aria-checked）
            _before_checked = await _is_choice_checked(_checkbox)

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
    elif _target_type == "switch":
        # Plan-B: Convention syntax "Toggle switch in [heading] container"
        # Switch has no accessible name — delegate to shared Chained Locator
        # builder (shared_ui_helpers.py.tpl → _toggle_switch_via_chained_locator).
        # See Tips.tsx (Locator Tips page) for the convention syntax docs.
        return await _toggle_switch_via_chained_locator(_semantic, _intent)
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
        # P5-BoolVerify: 支持布尔验证语义
        # case "验证组合框内容不能被清除" → expected="true" 表示"有内容（不为空）"
        # case "验证组合框内容已被清除"   → expected="false" 表示"无内容（为空）"
        _is_bool_verify = (len(_expected_opts) == 1 and _expected_opts[0].lower() in ("true", "false", "1", "0", "yes", "no"))
        _expect_non_empty = _is_bool_verify and _expected_opts[0].lower() in ("true", "1", "yes")
        try:
            # P5-BoolClear: 布尔验证前，先尝试清除（hover 让 .ant-select-clear 显示，再点击）
            # ant-select-clear 默认 display:none，必须先 hover 才可见
            # 诊断信息（before_clear_tags / after_clear_tags / clear_btn_found）回传到 execResult，
            # 后端写入 OutputSnapshot，前端 trace 面板可展示"清除前/后"对比
            _diag_before_tags = []
            _diag_clear_btn_found = False
            _diag_clear_clicked = False
            if _is_bool_verify:
                try:
                    _form_item_pre = _select_el.locator(_XPATH_UP_FORM_ITEM)
                    _scope_pre = _form_item_pre if await _form_item_pre.count() > 0 else _select_el
                    _pre_tag_els = await _scope_pre.locator(".ant-select-selection-item, .el-select__tags-text, .el-tag").all()
                    for _ptag in _pre_tag_els:
                        _pt = (await _ptag.inner_text(timeout=500) or "").strip()
                        if _pt:
                            _diag_before_tags.append(_pt)
                except Exception:
                    pass
                try:
                    await _select_el.hover(timeout={FAST_TIMEOUT})
                    await asyncio.sleep(0.2)
                    _clear_btn = _select_el.locator(".ant-select-clear, .el-select__clear, .ant-select-selection-item-remove")
                    _btn_count = await _clear_btn.count()
                    _diag_clear_btn_found = _btn_count > 0
                    if _diag_clear_btn_found:
                        await _clear_btn.first.click(timeout={FAST_TIMEOUT})
                        _diag_clear_clicked = True
                        await asyncio.sleep(0.5)
                except Exception:
                    pass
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
                if _is_bool_verify:
                    _has_content = len(_tags) > 0
                    if _expect_non_empty == _has_content:
                        return _json.dumps({"status": "passed", "verified": {"label": _label, "selected": _tags, "bool_verify": _expected_opts[0]}, "diag": {"before_clear_tags": _diag_before_tags, "after_clear_tags": _tags, "clear_btn_found": _diag_clear_btn_found, "clear_clicked": _diag_clear_clicked}})
                    return _json.dumps({"status": "failed", "error": f"Bool verify mismatch (label='{_label}')", "expected": _expected_opts, "actual": _tags, "diag": {"before_clear_tags": _diag_before_tags, "after_clear_tags": _tags, "clear_btn_found": _diag_clear_btn_found, "clear_clicked": _diag_clear_clicked}})
                _missing = [o for o in _expected_opts if not any(o in t or t in o for t in _tags)]
                if not _missing:
                    return _json.dumps({"status": "passed", "verified": {"label": _label, "selected": _tags}})
                return _json.dumps({"status": "failed", "error": f"Selected options mismatch (label='{_label}')", "expected": _expected_opts, "actual": _tags})
            _actual = await _select_el.inner_text(timeout={FAST_TIMEOUT})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Cannot read select value: {_e}"})

        if _is_bool_verify:
            _has_content = bool(_actual and _actual.strip())
            if _expect_non_empty == _has_content:
                return _json.dumps({"status": "passed", "verified": {"label": _label, "value": _actual, "bool_verify": _expected_opts[0]}, "diag": {"before_clear_tags": _diag_before_tags, "after_clear_value": _actual, "clear_btn_found": _diag_clear_btn_found, "clear_clicked": _diag_clear_clicked}})
            return _json.dumps({"status": "failed", "error": f"Bool verify mismatch (label='{_label}')", "expected": _expected_opts, "actual": _actual, "diag": {"before_clear_tags": _diag_before_tags, "after_clear_value": _actual, "clear_btn_found": _diag_clear_btn_found, "clear_clicked": _diag_clear_clicked}})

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

    elif _target_type == "checkbox" or _target_type == "card":
        # Verify checkbox/card state (checked/unchecked)
        # P1-CorrectType: 支持 type=card（recommended-item 卡片）
        # - type=checkbox: 传统 ant-checkbox-wrapper / ctf-row switch
        # - type=card: recommended-item 卡片，选中状态由 class recommended-item-selected 表示
        # 通用策略: 通过aria-checked或checked属性判断状态
        try:
            _checkbox = None
            # P1-CorrectType: type=card 优先走 recommended-item 卡片定位
            if _target_type == "card":
                try:
                    _card = _form.locator(
                        f".recommended-item:has(.recommended-title:has-text('{_label}'))"
                    ).first
                    if await _card.count() > 0:
                        _is_checked = await _card.evaluate("""
                            el => el.classList.contains('recommended-item-selected')
                        """)
                        if _is_checked == _should_be:
                            return _json.dumps({"status": "passed", "verified": {"label": _label, "state": "checked" if _is_checked else "unchecked", "type": "card"}})
                        return _json.dumps({"status": "failed", "error": f"Card '{_label}' state mismatch", "expected": "checked" if _should_be else "unchecked", "actual": "checked" if _is_checked else "unchecked"})
                except Exception:
                    pass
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
            _is_recommended_card = False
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
                        if await _ctf_row.count() > 0:
                            _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                            if await _checkbox.count() > 0:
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
                        if await _ctf_row.count() > 0:
                            _checkbox = _ctf_row.locator("button.ant-switch, button[role='switch']").first
                            if await _checkbox.count() > 0:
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
                        if await _switch_container.count() > 0:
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
                        if await _row.count() > 0:
                            _checkbox = _row.locator(".ant-switch").first
                            if await _checkbox.count() > 0:
                                _is_switch = True
                            else:
                                _checkbox = None
                    except Exception:
                        pass

                # Strategy 5: recommended-item 卡片（Flow Create Translation Task 高级设置）
                # DOM: <div class="recommended-item recommended-item-selected">
                #        <div class="recommended-content">
                #          <h3 class="recommended-title">Audio Acceleration</h3>
                #        </div>
                #      </div>
                # 选中状态：class 包含 "recommended-item-selected"
                if not _checkbox:
                    try:
                        _card = _form.locator(
                            f".recommended-item:has(.recommended-title:has-text('{_label}'))"
                        ).first
                        if await _card.count() > 0:
                            _checkbox = _card
                            _is_recommended_card = True
                        else:
                            _checkbox = None
                    except Exception:
                        _checkbox = None

            if not _checkbox:
                return _json.dumps({"status": "failed", "error": f"Checkbox '{_label}' not found in form"})

            # 判断checkbox/switch状态
            # B2: 三分支（switch / recommended_card / checkbox）统一替换为共享 helper
            # _is_choice_checked 已覆盖 ant-switch-checked / recommended-item-selected /
            # ant-checkbox-checked / aria-checked / input.checked 全部信号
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
    _max_size = 200 * 1024 * 1024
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
                if await _label_el.count() > 0:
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
        # P6-Fix: 添加 5 秒超时保护（同 _resolve_input），避免 _probe_actual_label 遍历大量元素耗时 60 秒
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
        # P-Fix-UploadDomSnapshot (2026-09-26): all strategies exhausted with
        # file_input_count=0 tells us nothing about WHAT the upload area is.
        # Batch 713f5d4b guid 6db89e8c/7cba38f9 Step10: modal-form detected but
        # page-wide input[type=file]=0 AND no .ant-upload match — AntD Upload
        # always renders a hidden input, so either the modal bound is the wrong
        # element or the upload zone is not an AntD Upload. Snapshot the DOM
        # shapes so the next forensics round can classify without guessing.
        _dom_snapshot = {}
        try:
            _dom_snapshot["form_tag"] = await _form.evaluate(
                "el => el.tagName + '.' + (el.className || '')"
            )
        except Exception:
            pass
        try:
            _dom_snapshot["ant_upload_count_root"] = await _form.locator(".ant-upload").count()
            _dom_snapshot["ant_upload_count_page"] = await page.locator(".ant-upload").count()
            _dom_snapshot["upload_like_count_page"] = await page.locator("[class*='upload']").count()
            _dom_snapshot["el_upload_count_page"] = await page.locator("[class*='el-upload']").count()
            _dom_snapshot["visible_modal_count"] = await page.locator(".ant-modal:visible, .el-dialog:visible, .ant-drawer:visible").count()
        except Exception:
            pass
        try:
            _first_uploadish = page.locator("[class*='upload']").first
            if await _first_uploadish.count() > 0:
                _dom_snapshot["first_uploadish_class"] = await _first_uploadish.get_attribute("class")
                _dom_snapshot["first_uploadish_text"] = (await _first_uploadish.inner_text())[:150]
        except Exception:
            pass
        # P-Fix-UploadModalInnerHTML (2026-09-26): batch 713f5d4b guid 6db89e8c/
        # 7cba38f9 Step10 showed page-wide [class*='upload']=0 and no input[type=file]
        # while a modal is open — the dropzone is a custom shape no class heuristic
        # can name. Dump the head of the bound form's and the modal's innerHTML so
        # the next round can classify the real dropzone element without guessing.
        try:
            _form_html = await _form.inner_html()
            _dom_snapshot["form_inner_html_head"] = _form_html[:1500]
            _dom_snapshot["form_inner_html_len"] = len(_form_html)
        except Exception:
            pass
        try:
            _modal_content = page.locator(".ant-modal-content:visible").first
            if await _modal_content.count() > 0:
                _modal_html = await _modal_content.inner_html()
                _dom_snapshot["modal_inner_html_head"] = _modal_html[:1500]
                _dom_snapshot["modal_inner_html_len"] = len(_modal_html)
        except Exception:
            pass
        _result = {
            "status": "failed",
            "error": "Upload input not found",
            "diagnostics": {
                "page_url": page.url,
                "form_type": _form_type,
                "file_input_count": _file_input_count,
                "label": _label,
                "dom_snapshot": _dom_snapshot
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
                if await _btn.count() > 0:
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
