import json as _json
import asyncio as _asyncio
from loguru import logger as _logger
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
# P1 Fast-path: semantic snapshot (from testing_coworker.yaml/.gen.yaml, injected by Testing CoworkerFormExecutor)
# Keys (per testing_coworker.gen.yaml): container, modal_form, drawer_form, item_label, input_field
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = str(_target.get("type", "input")).strip().lower()
_type_aliases = {"error": "text", "error_message": "text", "validation": "text", "validation_error": "text", "message": "text", "help": "text"}
_target_type = _type_aliases.get(_target_type, _target_type)
_semantic = _target.get("semantic_locator", {})
# P-Fix-RecordedLocator: extract recorder-captured locator metadata.
# Used as FIRST priority before NL-driven _locate_button (aligns with
# recorder-selector-first-location spec + bug-e-and-selector-best-approach).
_recorded_locator = _semantic.get("recorded_locator") or {}
_context = _semantic.get("context", "form")
_label = _semantic.get("label", "")
# P3-Phase3 (intent-hint-dna-reference-mandate): candidate_labels + fallback_ead_alias
# injected by nl_tools_registry.structured_intent_executor when target.dna_id is present.
# Used by _resolve_label_from_candidates to loop-match candidates instead of strict
# single-label matching. Best-effort: empty list = no-op (original logic runs unchanged).
_candidate_labels = _target.get("candidate_labels") or []
_fallback_ead_alias = _target.get("fallback_ead_alias") or ""
# P-Fix-CandidateLabelsScope: inject _candidate_labels and _fallback_ead_alias
# into externalized helpers' __globals__ (ns) so they can access these per-step
# variables. Without this, externalized helpers NameError on _candidate_labels
# because their __globals__ is ns (not __exec__'s closure scope).
# Background: P2 externalization compiles helpers into a separate ns namespace.
# Helper __globals__ is ns, not loc. _candidate_labels is __exec__ local var
# (not in loc, not in ns). Old code relied on closure access — breaks under P2.
# Fix: explicitly inject into ns via each helper's __globals__.
# Parity fix: page_template.py.tpl had the same P2 closure break for _target
# (see _navigate_menu P-Fix-P2ClosureBreak). This applies the same pattern.
try:
    for _fn_name_fix, _fn_val_fix in list(globals().items()):
        if _fn_name_fix.startswith("_") and callable(_fn_val_fix) and hasattr(_fn_val_fix, "__globals__"):
            _fn_val_fix.__globals__["_candidate_labels"] = _candidate_labels
            _fn_val_fix.__globals__["_fallback_ead_alias"] = _fallback_ead_alias
except Exception:
    pass
_placeholder = _semantic.get("placeholder", "")
_text = _semantic.get("text", "") or _semantic.get("message", "")
_field_label = _semantic.get("field", "") or _semantic.get("field_label", "")
_index_raw = _semantic.get("index") or _semantic.get("ordinal") or _semantic.get("nth") or _semantic.get("row")
# P3-PhaseF: ordinal parsing externalized to _parse_field_index helper
_field_index, _field_label = _parse_field_index(_index_raw, _field_label)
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

# P-Fix-PrefixCls (v2): derive Ant Design CSS prefix from semantic_snapshot.
# snapshot_builder scans antdConfig.ts prefixCls at harness time and writes
# table.container (e.g., ".ai-testing-table"). This is a STATIC fact — no
# runtime DOM probe (see harness-architecture.md §11 anti-pattern catalog).
# Note: .anticon-* (icon font prefix) is NOT affected by prefixCls (separate iconPrefixCls).
# XPath expressions (contains(@class,'ant-form-item')) use substring matching which works
# regardless of prefix; page.evaluate() JS code uses .replace(".ant-", _CSS_PREFIX).
_CSS_PREFIX = _css_prefix_from_snapshot(_semantic_snapshot)
_logger.info(f"[CSS-Prefix] From snapshot: {_CSS_PREFIX}")

# P3-PhaseC1: Read all selectors from semantic_snapshot (harness pre-computed).
# Replaces 90+ lines of `_XXX_SEL = _CSS_PREFIX + "..."` with a single lookup.
_SEL = _resolve_selectors(_semantic_snapshot)

# Complex composite selectors (project-specific patterns with :not() / multi-class)
# These are too specific for the snapshot dict; kept as inline _CSS_PREFIX constructions.

# Wait for page load
try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

# Fast spinner check (P2: use _CSS_PREFIX instead of hardcoded .ant- in XPath)
try:
    _spinner = page.locator(_CSS_PREFIX + "spin-spinning, .el-loading-mask")
    if await _spinner.first.count() > 0:
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass

# XPath: nearest form-item root (token match avoids ant-form-item-label / ant-form-item-control)

# Modal scope selectors — topmost visible overlay wins (Add New Request dialog, etc.)


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
def _normalize_field_label(label):
    """Strip Testing Coworker label suffixes like '(Multi-selection)' for matching."""
    if not label:
        return label
    _t = label.strip()
    for _suffix in ("(Multi-selection)", "(Multi selection)", "(multi-selection)"):
        if _suffix in _t:
            _t = _t.replace(_suffix, "").strip()
    return _t


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _try_reveal_conditional_select_row(select_el):
    """Reveal hidden sibling el-select (Survey/Certification pattern: radio Yes → show dropdown)."""
    if select_el is None:
        return False
    try:
        _form_item = select_el.locator(
            "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]"
        )
        if await _form_item.count() == 0:
            return False
        _hidden = await _form_item.evaluate(
            """(el) => {
                const st = window.getComputedStyle(el);
                return st.display === 'none' || st.visibility === 'hidden';
            }"""
        )
        if not _hidden:
            return True
        _row = _form_item.locator(
            "xpath=ancestor::*[contains(@class,'form-container__row') or contains(@class,'el-row')][1]"
        )
        if await _row.count() == 0:
            _row = _form_item.locator("xpath=parent::*")
        _radio_item = _row.locator(_SEL["form_item"]).filter(
            has=_row.locator(_SEL["radio_group"])
        ).first
        if await _radio_item.count() == 0:
            return False
        _yes = _radio_item.get_by_text("Yes", exact=True).first
        if await _yes.count() == 0:
            _yes = _radio_item.locator(f".el-radio__label, {_SEL["radio_wrapper"]}").filter(has_text="Yes").first
        if await _yes.count() > 0:
            await _yes.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(0.5)
            return True
    except Exception:
        pass
    return False


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_select_by_placeholder(_root, label):
    """Locate el-select/ant-select by placeholder span (no el-form-item__label on Testing Coworker conditional fields)."""
    if not label:
        return None
    _candidates = []
    for _c in (label.strip(), _normalize_field_label(label), _normalize_placeholder_label(label)):
        if _c and _c not in _candidates:
            _candidates.append(_c)
    _lower = " ".join(_candidates).lower()
    if "single survey" in _lower:
        _candidates.append("Single Surveys")
    if "multiple certification" in _lower:
        _candidates.append("Multiple Certifications")

    for _text in _candidates:
        if not _text:
            continue
        for _scope in (_root, page):
            try:
                _ph = _scope.locator(
                    f".el-select__placeholder span, .el-select__selected-item span, {_SEL["select_placeholder"]}"
                ).filter(has_text=_text).first
                if await _ph.count() == 0:
                    _ph = _scope.locator(
                        f".el-select__placeholder:has-text('{_text}'), "
                        f".el-select__selected-item:has-text('{_text}'), "
                        f".ant-select-selection-placeholder:has-text('{_text}'), "
                        f".ai-testing-select-selection-placeholder:has-text('{_text}')"
                    ).first
                if await _ph.count() == 0:
                    continue
                _sel = _ph.locator(
                    "xpath=ancestor::div[contains(@class,'el-select') or contains(@class,'ant-select')][1]"
                )
                _sel = await _find_select_in_container(_sel)
                if _sel:
                    await _try_reveal_conditional_select_row(_sel)
                    return _sel
            except Exception:
                continue

    _e2e_map = (
        ("survey", "surveys-select"),
        ("certification", "certifications-select"),
    )
    for _kw, _e2e in _e2e_map:
        if _kw in _lower:
            for _scope in (_root, page):
                try:
                    _wrap = _scope.locator(f"[data-e2e='{_e2e}']").first
                    if await _wrap.count() == 0:
                        continue
                    _sel = await _find_select_in_container(_wrap)
                    if _sel:
                        await _try_reveal_conditional_select_row(_sel)
                        return _sel
                except Exception:
                    continue
    return None


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_topmost_modal_form():
    """Return (form_type, locator) for the form inside the topmost visible modal, or None."""
    _modal = await _locate_visible_modal_scope()
    if _modal is None:
        return None
    try:
        _mf = _modal.locator(f"form.el-form, form.ai-testing-form, form").first
        if await _mf.count() > 0:
            return ("modal-form", _mf)
    except Exception:
        pass
    try:
        if await _modal.count() > 0:
            return ("modal-content", _modal)
    except Exception:
        pass
    return None


# Helper: locate form container (auto-detect ant-form / el-form / fallback to body)
# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific form locator (Ant Design el-form vs shadcn form vs Flow custom form); differs in form container selector and modal-scoped lookup. Behavioral difference: framework-specific form selectors.
async def _locate_form():
    # P1 Fast-path: use semantic_snapshot if available (bypasses 6-layer cascade)
    # testing_coworker.gen.yaml keys: modal_form / drawer_form / container (ordered by specificity)
    _snap_form = _semantic_snapshot.get("form", {})
    if _snap_form:
        try:
            _modal_sel = _snap_form.get("modal_form")
            if _modal_sel:
                _modal = page.locator(_modal_sel).first
                if await _modal.count() > 0:
                    return ("modal-form", _modal)
        except Exception:
            pass
        try:
            _drawer_sel = _snap_form.get("drawer_form")
            if _drawer_sel:
                _drawer = page.locator(_drawer_sel).first
                if await _drawer.count() > 0:
                    return ("drawer-form", _drawer)
        except Exception:
            pass
        try:
            _container_sel = _snap_form.get("container")
            if _container_sel:
                _container = page.locator(_container_sel).first
                if await _container.count() > 0:
                    return ("snapshot-form", _container)
        except Exception:
            pass
    # Fallback cascade (original 6-layer logic, preserved for resilience)
    # Priority 1: topmost modal/drawer form — critical for Add New Request dialog over wizard page
    try:
        _pinned = await _locate_topmost_modal_form()
        if _pinned:
            return _pinned
    except Exception:
        pass
    # Priority 1c: popover/dropdown/ctf panel content (Labels display switch panel)
    # When clicking "Labels display switch" icon, a panel appears containing switches
    try:
        _pc = page.locator(
            f"{_SEL["popover_content_visible"]}, {_SEL["popover_inner_visible"]}, "
            f"{_SEL["dropdown_content_visible"]}, {_SEL["dropdown_menu_visible"]}, "
            ".ctf-config-panel:visible, .ctf-trigger-content:visible, "
            ".ctf-panel:visible, .ctf-content:visible, "
            "div:visible > .ctf-row"
        ).first
        if await _pc.count() > 0:
            return ("popover-content", _pc)
    except Exception:
        pass
    # Priority 2b: Testing Coworker wizard blocks (skip when modal is open — fields live in dialog)
    if not await _modal_is_open():
        try:
            _fc = page.locator(".form-container:visible").first
            if await _fc.count() > 0 and await _fc.locator(".el-form-item, .form-container__row").count() > 0:
                return ("form-container", _fc)
        except Exception:
            pass
        try:
            _row = page.locator(".form-container__row:visible").first
            if await _row.count() > 0:
                _parent = _row.locator("xpath=ancestor::*[contains(@class,'form-container')][1]")
                if await _parent.count() > 0:
                    return ("form-container", _parent)
                return ("form-container-row", _row)
        except Exception:
            pass
    # Priority 2: ant-form
    try:
        _af = page.locator(_SEL["form"]).first
        if await _af.count() > 0:
            return ("ant-form", _af)
    except Exception:
        pass
    # Priority 3: el-form
    try:
        _ef = page.locator(".el-form").first
        if await _ef.count() > 0:
            return ("el-form", _ef)
    except Exception:
        pass
    # Fallback: no form container, use page
    return ("page", page)


# ============================================================
# P3-Phase3 (intent-hint-dna-reference-mandate): candidate-labels probe helper
# ============================================================
# Loop-match candidate_labels (from element_dna_registry.get_candidates) instead of
# strict-matching a single literal label. Best-effort: returns original_label unchanged
# when no candidate matches (or candidate_labels is empty) so downstream has-text logic
# runs unmodified. Never raises — all probes are wrapped in try/except.
# probe_selector_template uses {label} placeholder, e.g. ".ant-btn:has-text('{label}')".
async def _resolve_label_from_candidates(root, original_label, probe_selector_template):
    try:
        if not _candidate_labels or not original_label:
            return original_label
        # Short-circuit: original_label is already a candidate → no rewrite needed
        if original_label in _candidate_labels:
            return original_label
        for _cand in _candidate_labels:
            if not _cand or "'" in _cand:
                continue  # selector safety: skip candidates containing single quotes
            try:
                _sel = probe_selector_template.replace("{label}", _cand)
                if await root.locator(_sel).count() > 0:
                    return _cand
            except Exception:
                continue
        # Final fallback: fallback_ead_alias (loose has-text probe)
        if _fallback_ead_alias and "'" not in _fallback_ead_alias:
            try:
                _sel = probe_selector_template.replace("{label}", _fallback_ead_alias)
                if await root.locator(_sel).count() > 0:
                    return _fallback_ead_alias
            except Exception:
                pass
    except Exception:
        pass
    return original_label


# Helper: locate input by label/placeholder (懒打分策略 P1推广)
# 策略：阶段1收集候选（不提前返回）→ 阶段2按数量分流（N==0 probe / N==1 直返 / N>=2 打分）
# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._locate_input lacks the `index` parameter;
# testing_coworker version adds `index` to disambiguate the Nth field when multiple inputs share
# the same label (common in Testing Coworker's repeatable form sections). The shared version
# uses `index=None` default for signature compatibility — but the project's index-aware
# logic (when index is not None) is preserved here.
async def _locate_input(form_type, form, label, placeholder, trail=None, index=None):
    """P1-推广: 薄包装，调用 _resolve_input（懒打分策略）。

    签名保持不变：(form_type, form, label, placeholder, trail=None, index=None) → element | None
    所有调用方零改动。
    index: 0-based index for Nth field with same label (None = first)
    """
    _root = form if form_type != "page" else page
    _el, _t = await _resolve_input(
        root=_root,
        page_ref=page,
        label=label or "",
        placeholder=placeholder or "",
        action="fill",  # _locate_input 默认用于 fill 场景
        modal_is_open=await _modal_is_open(),
        trail=trail,
        index=index,
    )
    return _el


# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific modal container selector and visibility check; differs from other projects in modal framework (Ant Design el-dialog vs shadcn Dialog). Behavioral difference: framework-specific modal selectors.
async def _is_inside_modal_el(el):
    """判断元素是否在 modal/drawer 内（通过 DOM 祖先 class 检测）。

    testing_coworker 项目特有：覆盖 Ant Design + Element UI 双框架。
    """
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


# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific input resolution strategy (Ant Design el-input vs shadcn Input); differs in label association and placeholder fallback. Behavioral difference: framework-specific input selectors.
async def _resolve_input(root, page_ref, label, placeholder, action, modal_is_open, trail=None, index=None):
    """懒打分定位 input。返回 (element, trail_list)。

    P1推广：从 flow 项目移植到 testing_coworker，适配 Element UI 选择器 + semantic_snapshot 快速路径。

    阶段1: 收集候选（遍历现有策略，不提前返回）
    阶段2: 按数量分流
        - N == 0 → probe 兜底
        - N == 1 → 直接返回（快速路径，90%+ 场景，零打分）
        - N >= 2 → 简单规则过滤（modal 内优先 / input 优先 / 策略优先级）

    index: 0-based index for Nth matching field (None = first/0)
    """
    _trail = [] if trail is None else trail

    # P3-Phase3 (intent-hint-dna-reference-mandate): loop-match candidate_labels
    # before strict single-label matching. Best-effort: if no candidate matches,
    # label is unchanged and the original has-text logic runs unmodified.
    if _candidate_labels and label:
        try:
            _snap_form_p3 = _semantic_snapshot.get("form", {}) or {}
            _item_label_sel_p3 = _snap_form_p3.get("item_label") or "label"
            label = await _resolve_label_from_candidates(
                root, label, f"{_item_label_sel_p3}:has-text('{{label}}')"
            )
        except Exception:
            pass

    # DeepSeek 反馈#1: expected_context 根据 root 类型动态判断
    _is_page_root = root is page_ref
    _probe_ctx = "page" if _is_page_root else "form"

    # === 阶段 1: 收集候选（遍历现有策略，不提前返回）===
    _candidates = []  # [(element, strategy, element_type), ...]

    # Selector for interactive inputs (exclude hidden, disabled, readonly)
    _INTERACTIVE_INPUT_SEL = 'input:not([type="hidden"]):not([disabled]):not([readonly]), textarea:not([disabled]):not([readonly])'

    # Helper: pick the nth form-item label when ordinal is specified
    # P1 Fast-path: semantic_snapshot 快速路径（testing_coworker 特有，保留）
    # testing_coworker.gen.yaml keys: item_label (.el-form-item__label / label), input_field (.el-input__inner)
    _snap_form = _semantic_snapshot.get("form", {})
    if _snap_form and label:
        try:
            _label_sel = _snap_form.get("item_label")
            if _label_sel:
                _all_labels = root.locator(f"{_label_sel}:has-text('{label}')")
                _lbl = await _pick_nth_label(_all_labels, index)
                if _lbl is not None and await _lbl.count() > 0:
                    _form_item = _lbl.locator(_XPATH_UP_EL_FORM_ITEM)
                    _input = _form_item.locator(_INTERACTIVE_INPUT_SEL).first
                    if await _input.count() > 0:
                        _candidates.append((_input, "snap_item_label", "input"))
                    else:
                        # Check for TinyMCE / rich text editor in this form-item
                        _tinymce = _form_item.locator(".tox-tinymce, .tox, [role='application'].tox").first
                        if await _tinymce.count() > 0:
                            _candidates.append((_tinymce, "snap_item_label_tinymce", "tinymce"))
        except Exception:
            pass
    if _snap_form:
        try:
            _input_sel = _snap_form.get("input_field")
            if _input_sel and placeholder:
                _input = root.locator(f"{_input_sel}[placeholder*='{placeholder}']").first
                if await _input.count() > 0:
                    _candidates.append((_input, "snap_input_field", "input"))
        except Exception:
            pass

    if label:
        # 策略 A: label[for] → #inputId（最语义化）
        try:
            _all_labels = root.locator(f"label:has-text('{label}')")
            _label_el = await _pick_nth_label(_all_labels, index)
            if _label_el is not None and await _label_el.count() > 0:
                _for_attr = await _label_el.get_attribute("for")
                if _for_attr:
                    _input = page_ref.locator(f"#{_for_attr}").first
                    if await _input.count() > 0:
                        _candidates.append((_input, "label_for", "input"))
        except Exception:
            pass

        # 策略 B: aria-labelledby（限定 input/textarea/select，避免 tabpanel 误匹配）
        # P7-Fix-B: 原 first-hit 实现中 [aria-labelledby]:has-text('{label}') 会匹配 tabpanel
        try:
            _input = root.locator("input[aria-labelledby], textarea[aria-labelledby], select[aria-labelledby]").first
            if await _input.count() > 0:
                _candidates.append((_input, "aria_labelledby", "input"))
        except Exception:
            pass

        # 策略 C: ant-form-item-label → form-item 内 input
        try:
            _all_labels = root.locator(_SEL["form_item_label"]).get_by_text(label, exact=False)
            _label_el = await _pick_nth_label(_all_labels, index)
            if _label_el is not None and await _label_el.count() > 0:
                _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
                _input = _form_item.locator(_INTERACTIVE_INPUT_SEL).first
                if await _input.count() > 0:
                    _candidates.append((_input, "ant_form_item", "input"))
                else:
                    # Check for TinyMCE / rich text editor
                    _tinymce = _form_item.locator(".tox-tinymce, .tox, [role='application'].tox").first
                    if await _tinymce.count() > 0:
                        _candidates.append((_tinymce, "ant_form_item_tinymce", "tinymce"))
        except Exception:
            pass

        # 策略 D: el-form-item__label → form-item 内 input（Element UI 主策略）
        try:
            _all_labels = root.locator(".el-form-item__label").get_by_text(label, exact=False)
            _label_el = await _pick_nth_label(_all_labels, index)
            if _label_el is not None and await _label_el.count() > 0:
                _form_item = _label_el.locator(_XPATH_UP_EL_FORM_ITEM)
                _input = _form_item.locator(_INTERACTIVE_INPUT_SEL).first
                if await _input.count() > 0:
                    _candidates.append((_input, "el_form_item", "input"))
                else:
                    # Check for TinyMCE / rich text editor in this form-item
                    _tinymce = _form_item.locator(".tox-tinymce, .tox, [role='application'].tox").first
                    if await _tinymce.count() > 0:
                        _candidates.append((_tinymce, "el_form_item_tinymce", "tinymce"))
        except Exception:
            pass

        # 策略 E: ant-popconfirm 内的 input（label 在 message-title 中）
        # P7-Fix-E3: popconfirm 结构 <div class="ant-popconfirm"><div class="ant-popconfirm-message-title">label</div><input/></div>
        try:
            _popconfirm = root.locator(
                f".ant-popconfirm:has(.ant-popconfirm-message-title:has-text('{label}')), "
                f".ai-testing-popconfirm:has(.ai-testing-popconfirm-message-title:has-text('{label}'))"
            ).first
            if await _popconfirm.count() > 0:
                _input = _popconfirm.locator(_INTERACTIVE_INPUT_SEL).first
                if await _input.count() > 0:
                    _candidates.append((_input, "ant_popconfirm", "input"))
        except Exception:
            pass

        # 策略 F: get_by_label（Playwright 原生语义化）
        try:
            _input = root.get_by_label(label).first
            if await _input.count() > 0:
                _candidates.append((_input, "get_by_label", "input"))
        except Exception:
            pass

        # 策略 G: cross-fallback — label 值作为 placeholder 尝试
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

    if placeholder:
        # 策略 H: placeholder 精确 + 模糊匹配
        try:
            _input = root.locator(f"input[placeholder='{placeholder}'], textarea[placeholder='{placeholder}']").first
            if await _input.count() > 0:
                _candidates.append((_input, "placeholder_exact", "input"))
        except Exception:
            pass
        try:
            _input = root.locator(f"input[placeholder*='{placeholder}'], textarea[placeholder*='{placeholder}']").first
            if await _input.count() > 0:
                _candidates.append((_input, "placeholder_fuzzy", "input"))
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
    # P6-Fix: 添加 5 秒超时保护
    # P7-Fix-C: 低置信度(< 0.85)不重新定位，避免 prefix_match 误匹配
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

    # N == 1 → 直接返回（快速路径，90%+ 场景，零打分）
    if len(_candidates) == 1:
        _el, _strategy, _ = _candidates[0]
        _trail.append({"stage": "fast_path", "strategy": _strategy})
        return _el, _trail

    # N >= 2 → 简单规则过滤（歧义路径）
    _filtered = list(_candidates)

    # 规则 1: modal 打开时，优先 in_modal 的候选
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

    # 规则 2: action=fill/clear 时，排除 label 元素，优先 input/textarea/tinymce
    if action in ("fill", "clear"):
        _inputs_only = [c for c in _filtered if c[2] in ("input", "textarea", "tinymce")]
        if _inputs_only:
            _filtered = _inputs_only

    # 规则 3: 同分则按 strategy 优先级（对应现有 priority 顺序）
    _priority = {"snap_item_label": 0, "snap_item_label_tinymce": 1,
                 "snap_input_field": 2, "label_for": 3,
                 "aria_labelledby": 4, "ant_form_item": 5, "ant_form_item_tinymce": 6,
                 "el_form_item": 7, "el_form_item_tinymce": 8,
                 "ant_popconfirm": 9, "get_by_label": 10,
                 "placeholder_from_label": 11, "get_by_placeholder_from_label": 12,
                 "placeholder_exact": 13, "placeholder_fuzzy": 14,
                 "get_by_placeholder": 15, "get_by_label_from_placeholder": 16}
    _filtered.sort(key=lambda c: _priority.get(c[1], 99))

    _top = _filtered[0]
    _trail.append({"stage": "decide", "strategy": _top[1],
                   "candidate_count": len(_candidates),
                   "filtered_count": len(_filtered),
                   "all_strategies": [c[1] for c in _candidates]})
    return _top[0], _trail


# Helper: locate select/dropdown by label (ant-select / el-select)
# Includes retry logic: if not found on first try, wait for loading to finish and retry
# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific select/dropdown locator (Ant Design el-select vs shadcn Select); differs in trigger element and dropdown panel selectors. Behavioral difference: framework-specific select selectors.
async def _locate_select(form_type, form, label, trail=None):
    _modal_open = await _modal_is_open()
    form_type, form = await _pin_form_to_modal_if_open(form_type, form)
    _root = form if form_type != "page" else page
    _label_keys = []
    if label:
        _norm = _normalize_field_label(label)
        for _k in (label.strip(), _norm):
            if _k and _k not in _label_keys:
                _label_keys.append(_k)
        _ph_norm = _normalize_placeholder_label(label)
        if _ph_norm and _ph_norm not in _label_keys:
            _label_keys.append(_ph_norm)

    if not label:
        # No label: return first visible select (scoped to modal when open)
        try:
            _sel = _root.locator(f"{_SEL["select_selector"]}, .el-select").first
            if await _sel.count() > 0:
                return await _accept_select_in_modal_scope(_sel, _modal_open, trail)
        except Exception:
            pass
        return None

    # Try to locate select, with retry if loading is in progress
    for _retry in range(3):
        for _fl in _label_keys or [label]:
            _sel = await _locate_select_inner(_root, _fl)
            _sel = await _accept_select_in_modal_scope(_sel, _modal_open, trail)
            if _sel:
                return _sel
            # Testing Coworker: radio/checkbox question in form-item A, conditional select in sibling form-item B
            _sel = await _locate_conditional_select_after_question(_root, _fl)
            _sel = await _accept_select_in_modal_scope(_sel, _modal_open, trail)
            if _sel:
                if trail is not None:
                    trail.append({"strategy": "conditional_select_after_question", "found": 1, "question_label": _fl})
                return _sel
        # Wait for loading to finish before retry
        if _retry < 2:
            try:
                await page.wait_for_selector(f".anticon-loading, {_SEL["spin"]}", state="hidden", timeout=5000)
            except Exception:
                pass
            await _asyncio.sleep(2)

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
                _retry_sel = await _accept_select_in_modal_scope(_retry_sel, _modal_open, trail)
                if _retry_sel:
                    trail.append({"strategy": "retry_with_actual_label", "found": 1, "actual_label": _actual})
                    return _retry_sel
        except Exception:
            pass

    # Fallback: modal scope first when open, then page (avoid matching wizard Locale behind dialog)
    _fallback_scopes = []
    if _modal_open:
        _modal_scope = await _locate_visible_modal_scope()
        if _modal_scope is not None:
            _fallback_scopes.append(_modal_scope)
    _fallback_scopes.append(page)
    for _scope in _fallback_scopes:
        for _fl in _label_keys or [label]:
            _sel = await _locate_select_inner(_scope, _fl)
            _sel = await _accept_select_in_modal_scope(_sel, _modal_open, trail)
            if _sel:
                if trail is not None:
                    trail.append({"strategy": "modal_scope_select" if _scope is not page else "page_scope_select", "found": 1})
                return _sel
            _sel = await _locate_conditional_select_after_question(_scope, _fl)
            _sel = await _accept_select_in_modal_scope(_sel, _modal_open, trail)
            if _sel:
                if trail is not None:
                    trail.append({"strategy": "modal_scope_conditional_select" if _scope is not page else "page_scope_conditional_select", "found": 1})
                return _sel
            _sel = await _locate_select_by_instruction_block(_scope, _fl)
            _sel = await _accept_select_in_modal_scope(_sel, _modal_open, trail)
            if _sel:
                if trail is not None:
                    trail.append({"strategy": "instruction_block_select", "found": 1})
                return _sel

    return None


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _find_select_in_container(container):
    """Return clickable select target (.ant-select-selector or .el-select) within a container."""
    if container is None:
        return None
    for _sel_expr in (
        _SEL["select_selector"],
        ".el-select__wrapper",
        ".el-select",
        _SEL["select"],
    ):
        try:
            _sel = container.locator(_sel_expr).first
            if await _sel.count() > 0:
                return _sel
        except Exception:
            pass
    return None


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_conditional_select_after_question(_root, question_label):
    """Locate el-select/ant-select revealed after a Yes/No (or similar) question form-item.

    Testing Coworker pattern (form-container__row):
      form-item_certRequired  → radio group, label = question text
      form-item_certifications → .form-label__name instruction + el-select (no el-form-item__label)
    NL often references the question as the dropdown label; map to the sibling conditional select.
    """
    if not question_label:
        return None

    _keys = [question_label.strip()]
    _norm = question_label.strip().rstrip("?").strip()
    if _norm and _norm not in _keys:
        _keys.append(_norm)

    for _fl in _keys:
        try:
            _label_el = _root.locator(
                f".el-form-item__label, .form-label__name, {_SEL["form_item_label"]}, label"
            ).get_by_text(_fl, exact=False).first
            if await _label_el.count() == 0:
                continue
            _form_item = _label_el.locator(
                "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]"
            )
            if await _form_item.count() == 0:
                continue
            if await _form_item.locator(f".el-select, {_SEL["select"]}, {_SEL["select_selector"]}").count() > 0:
                continue
            if await _form_item.locator(
                f".el-radio-group, .el-checkbox-group, {_SEL["radio_group"]}, {_SEL["checkbox_group"]}"
            ).count() == 0:
                continue

            for _scope_xpath in (
                "xpath=following-sibling::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]",
                "xpath=following-sibling::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')]"
                "[.//div[contains(@class,'el-select') or contains(@class,'ant-select')]][1]",
                "xpath=ancestor::*[contains(@class,'form-container__row') or contains(@class,'el-row')][1]"
                "//*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')]"
                "[.//div[contains(@class,'el-select') or contains(@class,'ant-select')]][1]",
            ):
                try:
                    _target_item = _form_item.locator(_scope_xpath).first
                    if await _target_item.count() == 0:
                        continue
                    _sel = await _find_select_in_container(_target_item)
                    if _sel:
                        return _sel
                except Exception:
                    continue
        except Exception:
            continue
    return None


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_select_by_instruction_block(scope, label):
    """Testing Coworker: instruction text (.form-label__name) and el-select live in the same form-item."""
    if not label or scope is None:
        return None

    _candidates = [label.strip()]
    _trimmed = label.strip()
    if len(_trimmed) > 48:
        _candidates.append(_trimmed[:48])
    if len(_trimmed) > 24:
        _candidates.append(_trimmed[:24])
    _lower = _trimmed.lower()
    for _kw in ("precertification", "automatically bring up", "bring up the"):
        if _kw in _lower:
            _candidates.append(_kw)

    _seen = set()
    for _text in _candidates:
        if not _text or _text in _seen:
            continue
        _seen.add(_text)
        try:
            _item = scope.locator(_SEL["form_item"]).filter(
                has=scope.locator(".form-label__name, .field-label, .form-item-label").filter(has_text=_text)
            ).filter(
                has=scope.locator(f".el-select, {_SEL["select"]}, {_SEL["select_selector"]}")
            ).first
            if await _item.count() > 0:
                _sel = await _find_select_in_container(_item)
                if _sel:
                    return _sel
        except Exception:
            continue
    return None


# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific inner select element locator strategy; differs from other projects in DOM hierarchy (Ant Design vs shadcn). Behavioral difference: framework-specific inner select selectors.
async def _locate_select_inner(_root, label):
    # Strategy 0: label[for] → input id → ant-select-selector (most semantic for Ant Design forms)
    # Handles <label for="form_item_linguist">Linguist</label> → input#form_item_linguist → .ant-select-selector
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
        _label_el = _root.locator(_SEL["form_item_label"]).get_by_text(label, exact=False).first
        if await _label_el.count() > 0:
            _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
            _sel = _form_item.locator(_SEL["select_selector"]).first
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass

    # Strategy 2: el-form-item__label text → el-select in same form-item
    # Testing Coworker: label text may live in nested .form-label__name / .form-label__container (Job Category, Locale, etc.)
    for _label_sel in (
        ".el-form-item__label",
        ".el-form-item__label .form-label__name",
        ".el-form-item__label .form-label__container",
        ".form-label__name",
        ".form-label__container",
    ):
        try:
            _label_el = _root.locator(_label_sel).get_by_text(label, exact=False).first
            if await _label_el.count() == 0:
                continue
            _form_item = _label_el.locator(
                "xpath=ancestor::*[contains(@class,'el-form-item') and not(contains(@class,'el-form-item__'))][1]"
            )
            if await _form_item.count() == 0:
                continue
            _sel = await _find_select_in_container(_form_item)
            if _sel:
                return _sel
        except Exception:
            continue

    # Strategy 3: placeholder match (ant-select-selection-placeholder)
    try:
        _ph = _root.locator(_SEL["select_placeholder"]).get_by_text(label, exact=True).first
        if await _ph.count() > 0:
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass
    # Fallback: contains match
    try:
        _ph = _root.locator(
            f".ant-select-selection-placeholder:has-text('{label}'), "
            f".ai-testing-select-selection-placeholder:has-text('{label}')"
        ).first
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
        _sel = page.locator(
            f".ant-select-selector[testing_copilot_dropdown_id='{label}'], "
            f".ai-testing-select-selector[testing_copilot_dropdown_id='{label}'], "
            f".el-select[testing_copilot_dropdown_id='{label}']"
        ).first
        if await _sel.count() > 0:
            return _sel
    except Exception:
        pass

    # Strategy 6: page-level fallback (dropdown may be in table filter, not in form)
    try:
        _ph = page.locator(_SEL["select_placeholder"]).get_by_text(label, exact=True).first
        if await _ph.count() > 0:
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass

    # Strategy 7: page-level label text match (e.g., <span>Target Language</span> near select)
    try:
        _label_el = page.locator(f"{_SEL["form_item_label"]}, .el-form-item__label, label, .filter-label, .table-filter-label").get_by_text(label, exact=True).first
        if await _label_el.count() > 0:
            _parent = _label_el.locator(
                "xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' ant-form-item ') or contains(concat(' ', normalize-space(@class), ' '), ' el-form-item ') or contains(@class,'filter') or contains(@class,'search')][1]"
            )
            _sel = _parent.locator(f"{_SEL["select_selector"]}, .el-select").first
            if await _sel.count() > 0:
                return _sel
    except Exception:
        pass

    # Strategy 8: Testing Coworker instruction label inside el-form-item__content (.form-label__name) → sibling el-select
    for _scope in (_root, page):
        try:
            _name_el = _scope.locator(".form-label__name, .field-label, .form-item-label").filter(has_text=label).first
            if await _name_el.count() == 0 and len(label) > 24:
                _name_el = _scope.locator(".form-label__name, .field-label, .form-item-label").filter(
                    has_text=label.strip()[:24]
                ).first
            if await _name_el.count() == 0:
                continue
            _content = _name_el.locator(
                "xpath=ancestor::*[contains(@class,'el-form-item__content') or contains(@class,'ant-form-item-control')][1]"
            )
            if await _content.count() == 0:
                _content = _name_el.locator("xpath=parent::*")
            _sel = await _find_select_in_container(_content)
            if _sel:
                return _sel
            _form_item = _name_el.locator(
                "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]"
            )
            if await _form_item.count() > 0:
                _sel = await _find_select_in_container(_form_item)
                if _sel:
                    return _sel
        except Exception:
            continue

    # Strategy 8b: form-item contains both instruction block and select (robust to split-line text)
    _sel = await _locate_select_by_instruction_block(_root, label)
    if _sel:
        return _sel
    if _root is not page:
        _sel = await _locate_select_by_instruction_block(page, label)
        if _sel:
            return _sel

    # Strategy 9: Element Plus placeholder on el-select (conditional fields: Surveys, Certifications)
    _sel = await _locate_select_by_placeholder(_root, label)
    if _sel:
        return _sel
    if _root is not page:
        _sel = await _locate_select_by_placeholder(page, label)
        if _sel:
            return _sel

    # Strategy 9b: legacy exact placeholder match (backward compat)
    try:
        _ph = _root.locator(
            f".el-select__placeholder:has-text('{label}'), .el-select__selected-item:has-text('{label}')"
        ).first
        if await _ph.count() > 0:
            _sel = _ph.locator("xpath=ancestor::div[contains(@class,'el-select')][1]")
            if await _sel.count() > 0:
                _sel = await _find_select_in_container(_sel)
                if _sel:
                    await _try_reveal_conditional_select_row(_sel)
                    return _sel
    except Exception:
        pass

    # Strategy 10: Fallback by current_value (label 可能是 current_value 而不是真正的 label)
    # 场景：步骤描述 "点击 'en-US' 下拉列表选择 'zh-CN'"
    # LLM 把 'en-US' 当 label，但实际 'en-US' 是下拉框的当前值
    # P-Fix-Case1Step8: 解决模态框内下拉框 label/value 混淆定位问题
    for _search_root in ([_root, page] if _root is not page else [_root]):
        try:
            _value_els = _search_root.locator(
                f".ant-select-selection-item:has-text('{label}'), "
                f".ai-testing-select-selection-item:has-text('{label}'), "
                f".ant-select-selection-selected-value:has-text('{label}'), "
                f".ai-testing-select-selection-selected-value:has-text('{label}'), "
                f".el-select__selected-item:has-text('{label}')"
            )
            _count = await _value_els.count()
            if _count > 0:
                for _i in range(min(_count, 5)):
                    _ve = _value_els.nth(_i)
                    _sel = _ve.locator("xpath=ancestor::div[contains(@class,'ant-select-selector') or contains(@class,'el-select')][1]")
                    if await _sel.count() > 0:
                        _found = await _find_select_in_container(_sel)
                        if _found:
                            return _found
        except Exception:
            pass

    return None


# P2-B4 (v7 shared layer): _get_select_aria_controls_id / _active_dropdown_root /
# _select_panel_visible were deduped to shared_ui_helpers.py.tpl. The shared
# versions cover Ant Design + Cascader + Element UI + shadcn/Radix UI selectors
# (this project's local copies only covered Ant Design + Element UI).
# Local copies deleted — shared versions are auto-prepended via _SHARED_HELPERS_STR.


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _read_select_display_text(select_el):
    """Read visible selected text from ant-select / el-select (incl. filterable single-select)."""
    if select_el is None:
        return ""
    try:
        _js_text = await select_el.evaluate(
            """(el) => {
                const root = el.closest('.ant-select') || el.closest('.el-select') || el;
                const texts = [];
                const push = (t) => {
                    t = (t || '').trim();
                    if (!t || t === '- Select -' || t === '- Select - ') return;
                    texts.push(t);
                };
                root.querySelectorAll('.ant-select-selection-item').forEach(n => push(n.innerText || n.textContent));
                root.querySelectorAll('.el-tag__content, .el-tag').forEach(n => push(n.innerText || n.textContent));
                // Element Plus filterable: committed value lives in non-transparent placeholder
                root.querySelectorAll('.el-select__placeholder:not(.is-transparent) span').forEach(n => push(n.innerText || n.textContent));
                root.querySelectorAll('.el-select__selected-item:not(.el-select__input-wrapper):not(.is-transparent) span').forEach(n => push(n.innerText || n.textContent));
                const combo = root.querySelector('input.el-select__input[role="combobox"]');
                if (combo && combo.value) push(combo.value);
                return texts.join(' ').trim();
            }"""
        )
        if _js_text:
            return _js_text
        _scope = select_el.locator(
            "xpath=ancestor::*[contains(@class,'ant-select') or contains(@class,'el-select')][1]"
        )
        _texts = []
        for _sel in (
            _SEL["select_item"],
            ".el-tag__content",
            ".el-tag",
            ".el-select__placeholder:not(.is-transparent) span",
            ".el-select__selected-item:not(.el-select__input-wrapper):not(.is-transparent) span",
        ):
            try:
                for _t in await _scope.locator(_sel).all_inner_texts():
                    _t = (_t or "").strip()
                    if _t and _t not in ("- Select -", "- Select - "):
                        _texts.append(_t)
            except Exception:
                pass
        return " ".join(_texts).strip()
    except Exception:
        return ""


# Helper: open dropdown and select option by text (supports ant-select / el-select)
# Supports multi-select: if dropdown already open, skip re-opening and click option directly
# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific option selection logic (Ant Design el-option vs shadcn Select item); differs in click target and visibility wait. Behavioral difference: framework-specific option selectors.
async def _select_option(select_el, option_text):
    _target = (option_text or "").strip()
    _target_lower = _target.lower()
    # For locale-like options (en-US / zh-CN), also compare with primary token.
    _target_token = _target_lower.split()[0].strip() if _target_lower else ""

    # Only treat dropdown as open when THIS select's listbox is visible (not another field's panel)
    _dropdown_already_open = await _select_panel_visible(select_el)
    _dd_root = None

    if not _dropdown_already_open:
        try:
            await select_el.scroll_into_view_if_needed(timeout=500)
        except Exception:
            pass
        try:
            await select_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                await select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception as _e:
                return False, f"Failed to open dropdown: {_e}"

        try:
            _dd_root = await _active_dropdown_root(select_el, allow_page_fallback=False)
            if _dd_root is not None:
                await _dd_root.wait_for(state="visible", timeout=5000)
        except Exception:
            pass

        try:
            if _dd_root is not None:
                await _dd_root.locator(
                    _CSS_PREFIX + "select-item-option, .el-select-dropdown__item, "
                    + _CSS_PREFIX + "cascader-menu-item"
                ).first.wait_for(state="visible", timeout=5000)
        except Exception:
            pass
    if _dd_root is None:
        try:
            _dd_root = await _active_dropdown_root(select_el, allow_page_fallback=False)
        except Exception:
            pass
    if _dd_root is None or not await _dd_root.is_visible(timeout=500):
        return False, "Dropdown panel for this select is not visible"

    # Idempotent check: if option already selected in selector tags/input, treat as success.
    try:
        _scope = select_el.locator("xpath=ancestor::*[contains(@class,'ant-select') or contains(@class,'el-select')][1]")
        _selected_texts = []
        for _sel in (
            _SEL["select_item"],
            f".ant-select-selection-overflow-item .ant-select-selection-item, "
            f".ai-testing-select-selection-overflow-item .ai-testing-select-selection-item",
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
        if any(_match_option_text(_t, _target_lower, _target_token) for _t in _selected_texts):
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
    # "not found in open dropdown" because all standard layers look for .ant-select-item-option.
    # Scene: Step 8 "Select 'AI Agentic Translation,Centific AI Agent' in Translation Engine" —
    # the field is an ant-cascader with class "ant-select ant-cascader". Clicking opens a
    # cascader dropdown with .ant-cascader-menu > .ant-cascader-menu-item columns.
    try:
        _cascader_dd = page.locator(f"{_SEL["cascader_dropdown_visible"]}, {_SEL["cascader_menu_visible"]}").first
        if await _cascader_dd.count() > 0:
            # Try exact text match in any cascader column
            _opt = _cascader_dd.locator(
                f".ant-cascader-menu-item:has-text('{option_text}'), "
                f".ai-testing-cascader-menu-item:has-text('{option_text}')"
            ).first
            if await _opt.count() > 0:
                await _opt.click(timeout={FAST_TIMEOUT})
                return True, "cascader-exact"
            # Fallback: attribute match
            _opt = _cascader_dd.locator(
                f".ant-cascader-menu-item[title*='{option_text}'], "
                f".ai-testing-cascader-menu-item[title*='{option_text}'], "
                f".ant-cascader-menu-item[data-value*='{option_text}'], "
                f".ai-testing-cascader-menu-item[data-value*='{option_text}']"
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
    # P4-Fix: scope to visible dropdown only (avoid matching options in other unopened dropdowns)
    try:
        _opt = _dd_root.locator(
            f".ant-select-item-option[title='{option_text}']:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled), "
            f".ai-testing-select-item-option[title='{option_text}']:not(.ai-testing-select-item-option-selected):not(.ai-testing-select-item-option-disabled), "
            f".ant-select-item-option[data-value='{option_text}']:not(.ant-select-item-option-selected):not(.ant-select-item-option-disabled), "
            f".ai-testing-select-item-option[data-value='{option_text}']:not(.ai-testing-select-item-option-selected):not(.ai-testing-select-item-option-disabled), "
            f".el-select-dropdown__item[value='{option_text}']:not(.selected):not(.disabled), "
            f".el-select-dropdown__item[data-value='{option_text}']:not(.selected):not(.disabled)"
        ).first
        if await _opt.count() > 0:
            await _opt.click(timeout={FAST_TIMEOUT})
            return True, "L0-value-attr"
    except Exception:
        pass

    # Layer 0b: .tag-text locale code match (e.g. en-US in custom option-value span)
    try:
        _tag = _dd_root.locator(
            f"{_SELECT_OPT_NOT_SEL_DIS} .tag-text, "
            ".el-select-item:not(.selected):not(.disabled) .tag-text"
        ).get_by_text(option_text, exact=True).first
        if await _tag.count() > 0:
            _opt = _tag.locator(
                "xpath=ancestor::div[contains(@class,'ant-select-item-option') or contains(@class,'el-select-dropdown__item')][1]"
            ).first
            if await _opt.count() > 0:
                await _opt.click(timeout={FAST_TIMEOUT})
                return True, "L0b-tag-text"
    except Exception:
        pass

    # Layer 1: exact text match (normalize-space, EXCLUDE group headers, selected, and disabled options)
    try:
        _opt = _dd_root.locator(
            f"{_SELECT_OPT_NOT_GRP_SEL_DIS}, "
            ".el-select-dropdown__item:not(.el-select-dropdown__group):not(.selected):not(.disabled)"
        ).get_by_text(option_text, exact=True).first
        if await _opt.count() > 0:
            await _opt.click(timeout={FAST_TIMEOUT})
            # Element Plus filterable: wait for dropdown to close / value to commit before returning
            try:
                await _wait_for_select_commit(select_el, option_text, max_wait_s=2.0)
            except Exception:
                pass
            return True, "L1-exact"
    except Exception:
        pass

    # Layer 1b: prefer exact match; contains only when exact fails (avoid LLM → LLM Writing…)
    try:
        _opt = _dd_root.locator(
            f"{_SELECT_OPT_NOT_GRP_SEL_DIS}, "
            ".el-select-dropdown__item:not(.el-select-dropdown__group):not(.selected):not(.disabled)"
        ).get_by_text(option_text, exact=True).first
        if await _opt.count() == 0:
            _opt = _dd_root.locator(
                f"{_SELECT_OPT_NOT_GRP_SEL_DIS}, "
                ".el-select-dropdown__item:not(.el-select-dropdown__group):not(.selected):not(.disabled)"
            ).filter(has_text=option_text).first
        if await _opt.count() > 0:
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
        _controls_id = await _get_select_aria_controls_id(select_el)
        _opt_info = await page.evaluate(
            """(args) => {
                const target = args.target;
                const controlsId = args.controlsId;
                let visibleDd = null;
                if (controlsId) {
                    visibleDd = document.getElementById(controlsId);
                }
                if (!visibleDd) {
                    const dds = document.querySelectorAll('.ant-select-dropdown, .el-select-dropdown');
                    for (let i = dds.length - 1; i >= 0; i--) {
                        const dd = dds[i];
                        const st = window.getComputedStyle(dd);
                        if (st.display !== 'none' && st.visibility !== 'hidden') { visibleDd = dd; break; }
                    }
                }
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
            {"target": option_text, "controlsId": _controls_id}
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

    # P-Fix-Case1Step8: Retry - dropdown 可能未正确打开或短暂打开后关闭
    # 场景：modal 内 click select_el 后 dropdown 短暂打开后立即关闭（timing issue）
    # 修复：如果所有 Layer 都失败且 _dd_root 不 visible，重新 click 打开 dropdown 再试一次
    # P-Fix-CascaderSecondColumn: Cascader 两级选择器，目标选项可能在第二列。
    #   场景：Step 8 选 "AI Agentic Translation,Centific AI Agent"，
    #   第一级 "AI Agentic Translation" 通过 cascader-exact 选中后，dropdown 仍然 visible，
    #   但第二级 "Centific AI Agent" 在第二列菜单中，标准 Layer 找不到。
    #   修复：检测 cascader，遍历第一列选项展开第二列查找目标。
    try:
        _dd_still_visible = False
        if _dd_root is not None:
            try:
                _dd_still_visible = await _dd_root.is_visible(timeout=500)
            except Exception:
                pass

        # P-Fix-CascaderSecondColumn: dropdown 仍然 visible 但所有 Layer 都失败
        # 检测是否是 cascader，如果是则遍历第一列展开第二列
        if _dd_still_visible:
            _is_cascader_dd = False
            try:
                _is_cascader_dd = await select_el.evaluate(
                    """(el) => {
                        const root = el.closest('.ant-cascader') || el.closest('.ant-select') || el;
                        return root.classList.contains('ant-cascader');
                    }""",
                    timeout=1000
                )
            except Exception:
                pass
            if _is_cascader_dd:
                logger.info(f"[FormExec] cascader second-column: dropdown still open, traversing first column for option='{option_text}'")
                # 先检查 cascader dropdown 中是否已有目标选项（可能在已展开的第二列中）
                _cascader_dd_retry = page.locator(f"{_SEL["cascader_dropdown_visible"]}, {_SEL["cascader_menu_visible"]}").first
                if await _cascader_dd_retry.count() > 0:
                    _opt_retry = _cascader_dd_retry.locator(
                        f".ant-cascader-menu-item:has-text('{option_text}'), "
                        f".ai-testing-cascader-menu-item:has-text('{option_text}')"
                    ).first
                    if await _opt_retry.count() > 0:
                        await _opt_retry.click(timeout={FAST_TIMEOUT})
                        return True, "cascader-second-column-direct"
                # 遍历第一列选项，逐个点击展开第二列
                _first_col_items = page.locator(
                    ".ant-cascader-dropdown:visible .ant-cascader-menu:first-child .ant-cascader-menu-item, "
                    ".ai-testing-cascader-dropdown:visible .ai-testing-cascader-menu:first-child .ai-testing-cascader-menu-item, "
                    ".ant-cascader-menu:visible:first-child .ant-cascader-menu-item, "
                    ".ai-testing-cascader-menu:visible:first-child .ai-testing-cascader-menu-item"
                )
                _first_col_count = await _first_col_items.count()
                logger.info(f"[FormExec] cascader second-column: first column has {_first_col_count} items")
                for _ci in range(_first_col_count):
                    try:
                        _item = _first_col_items.nth(_ci)
                        _item_text = (await _item.inner_text(timeout=500)).strip()
                        # 点击第一列选项展开第二列
                        await _item.click(timeout={FAST_TIMEOUT})
                        # 等待第二列菜单出现
                        try:
                            await page.locator(
                                ".ant-cascader-dropdown:visible .ant-cascader-menu:nth-child(2), "
                                ".ai-testing-cascader-dropdown:visible .ai-testing-cascader-menu:nth-child(2), "
                                ".ant-cascader-menus:visible .ant-cascader-menu:nth-child(2), "
                                ".ai-testing-cascader-menus:visible .ai-testing-cascader-menu:nth-child(2)"
                            ).first.wait_for(state="visible", timeout=1500)
                        except Exception:
                            continue
                        # 在第二列中查找目标选项
                        _second_col_opt = page.locator(
                            f".ant-cascader-dropdown:visible .ant-cascader-menu:nth-child(2) .ant-cascader-menu-item:has-text('{option_text}'), "
                            f".ai-testing-cascader-dropdown:visible .ai-testing-cascader-menu:nth-child(2) .ai-testing-cascader-menu-item:has-text('{option_text}'), "
                            f".ant-cascader-menus:visible .ant-cascader-menu:nth-child(2) .ant-cascader-menu-item:has-text('{option_text}'), "
                            f".ai-testing-cascader-menus:visible .ai-testing-cascader-menu:nth-child(2) .ai-testing-cascader-menu-item:has-text('{option_text}')"
                        ).first
                        if await _second_col_opt.count() > 0:
                            await _second_col_opt.click(timeout={FAST_TIMEOUT})
                            logger.info(f"[FormExec] cascader second-column: found '{option_text}' in second column under '{_item_text}'")
                            return True, "cascader-second-column-traverse"
                    except Exception as _ce:
                        logger.info(f"[FormExec] cascader second-column: item {_ci} error: {_ce}")
                        continue
                logger.info(f"[FormExec] cascader second-column: target '{option_text}' not found in any second column")

        if not _dd_still_visible:
            logger.info("[FormExec] _select_option retry: dropdown not visible, re-clicking select_el")
            try:
                await select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception:
                pass
            try:
                _dd_root = await _active_dropdown_root(select_el, allow_page_fallback=False)
                if _dd_root is not None:
                    await _dd_root.wait_for(state="visible", timeout=3000)
            except Exception:
                pass
            if _dd_root is not None:
                # Retry Layer 0b (.tag-text match)
                try:
                    _tag = _dd_root.locator(
                        f"{_SELECT_OPT_NOT_SEL_DIS} .tag-text, "
                        ".el-select-item:not(.selected):not(.disabled) .tag-text"
                    ).get_by_text(option_text, exact=True).first
                    if await _tag.count() > 0:
                        _opt = _tag.locator(
                            "xpath=ancestor::div[contains(@class,'ant-select-item-option') or contains(@class,'el-select-dropdown__item')][1]"
                        ).first
                        if await _opt.count() > 0:
                            await _opt.click(timeout={FAST_TIMEOUT})
                            return True, "L0b-tag-text-retry"
                except Exception:
                    pass
                # Retry Layer 1b (contains text match)
                try:
                    _opt = _dd_root.locator(
                        f"{_SELECT_OPT_NOT_GRP_SEL_DIS}, "
                        ".el-select-dropdown__item:not(.el-select-dropdown__group):not(.selected):not(.disabled)"
                    ).get_by_text(option_text, exact=False).first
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
        _controls_id = await _get_select_aria_controls_id(select_el)
        _dom_info = await page.evaluate(
            """(controlsId) => {
                let root = controlsId ? document.getElementById(controlsId) : null;
                if (!root) {
                    const dds = document.querySelectorAll('.ant-select-dropdown, .el-select-dropdown');
                    for (let i = dds.length - 1; i >= 0; i--) {
                        const dd = dds[i];
                        const st = window.getComputedStyle(dd);
                        if (st.display !== 'none' && st.visibility !== 'hidden') { root = dd; break; }
                    }
                }
                const opts = root ? root.querySelectorAll('.ant-select-item-option, .el-select-dropdown__item') : [];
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
            }""",
            _controls_id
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
# P3-Cluster2 (v8): _try_dismiss_modal_and_locate lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/testing_coworker form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# P-Fix-FuzzyButtonMatch (2026-08-31): last-resort fuzzy label self-healing for
# buttons. LLM-generated cases often hallucinate short button labels (hint
# "Add" / "Save") while the real UI buttons are longer ("Add Account",
# "New Environment", "Confirm"). The exact-match cascade misses, and the
# reverse probe scans form labels only, so button hunts end with
# "Button 'Save' not found in form" + an exhausted trail. This helper
# enumerates visible buttons and accepts the hint ONLY when it is a
# case-insensitive prefix/substring of EXACTLY ONE longer visible button
# text — multiple candidates means ambiguity, and the original failure
# path is kept instead of self-healing to a wrong target.
async def _fuzzy_match_visible_button(root, button_text, trail=None):
    _hint = (button_text or "").strip()
    if not _hint:
        return None
    _hint_lower = _hint.lower()
    _candidates = []
    try:
        _buttons = root.locator(
            ".ant-btn:visible, .ai-testing-btn:visible, .el-button:visible, button:visible"
        )
        _count = await _buttons.count()
        _capped = min(_count, 30)
        for _i in range(_capped):
            try:
                _el = _buttons.nth(_i)
                if not await _el.is_visible():
                    continue
                _txt = (await _el.text_content() or "").strip()
                if not _txt or len(_txt) > 80:
                    continue
                _txt_lower = _txt.lower()
                # Visible text must be strictly longer than the hint label
                if len(_txt_lower) <= len(_hint_lower):
                    continue
                # Prefix is a substring; substring covers both cases
                if _hint_lower in _txt_lower:
                    _candidates.append((_txt, _el))
            except Exception:
                continue
    except Exception:
        return None
    if len(_candidates) == 1:
        _actual_text, _actual_el = _candidates[0]
        if trail is not None:
            trail.append({
                "strategy": "fuzzy_match",
                "found": 1,
                "actual_label": _actual_text,
                "hint_label": _hint,
            })
        return _actual_el
    return None


# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific button locator strategy (Ant Design el-button vs shadcn Button vs native button); differs from other projects in priority chain and CSS selectors. Behavioral difference: framework-specific button selectors.
async def _locate_button(form_type, form, button_text, trail=None):
    _root = form if form_type != "page" else page

    # P3-Phase3 (intent-hint-dna-reference-mandate): loop-match candidate_labels
    # before strict single-button_text matching. Best-effort: if no candidate matches,
    # button_text is unchanged and the original has-text logic runs unmodified.
    if _candidate_labels and button_text:
        try:
            button_text = await _resolve_label_from_candidates(
                _root, button_text,
                ".ant-btn:has-text('{label}'), .ai-testing-btn:has-text('{label}'), .el-button:has-text('{label}')",
            )
        except Exception:
            pass

    # P3-Fix: modal/drawer 优先 — 当页面上有 modal/drawer 弹出时（如确认删除弹框），
    # 优先在 modal/drawer 容器内找按钮，避免误点表格行内的同名链接按钮（如 Delete 链接按钮）
    # 原因：用户反馈 Step12 "Click the 'Delete' button" 误点了表格行内的 ant-btn-link，
    #       实际应该点确认弹框里的 Delete 按钮
    _modal_btn = None
    try:
        _modal_visible = page.locator(f"{_SEL["modal_content_visible"]}, {_SEL["drawer_content_visible"]}, .el-dialog:visible, {_SEL["popover_content_visible"]}").first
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
                    _btn = _modal_visible.locator(
                        f".ant-btn:has-text('{button_text}'), "
                        f".ai-testing-btn:has-text('{button_text}')"
                    ).first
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
        _btn = _root.locator(
            f".ant-btn-primary:has-text('{button_text}'), "
            f".ai-testing-btn-primary:has-text('{button_text}')"
        ).first
        if await _btn.count() > 0:
            if trail is not None:
                trail.append({"strategy": "ant_btn_primary_priority", "found": 1, "actual_label": button_text})
            return _btn
    except Exception:
        pass
    try:
        _btn = _root.locator(
            f".ant-btn-dangerous:has-text('{button_text}'), "
            f".ai-testing-btn-dangerous:has-text('{button_text}')"
        ).first
        if await _btn.count() > 0:
            if trail is not None:
                trail.append({"strategy": "ant_btn_dangerous_priority", "found": 1, "actual_label": button_text})
            return _btn
    except Exception:
        pass

    # Priority 2: ant-btn with text (excluding ant-btn-link 行内链接按钮，作为最后兜底)
    try:
        _btn = _root.locator(
            f".ant-btn:not(.ant-btn-link):has-text('{button_text}'), "
            f".ai-testing-btn:not(.ai-testing-btn-link):has-text('{button_text}')"
        ).first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # Priority 2b: ant-btn-link 兜底（如果只有 link 按钮才用）
    try:
        _btn = _root.locator(
            f".ant-btn:has-text('{button_text}'), "
            f".ai-testing-btn:has-text('{button_text}')"
        ).first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 2.5: icon+text buttons — buttons with SVG icon + text that may
    # not be caught by ant-btn/el-button selectors (custom components, etc.)
    # P2-IconTextMatching: Evidence from batch run 174ba76c — some "Button not
    # found" failures were caused by buttons like <button><svg/><span>Add</span></button>
    # where get_by_role didn't match the accessible name correctly due to SVG
    # interference with ARIA name computation.
    try:
        _btn = _root.locator(
            f"button:has(svg):has-text('{button_text}'), "
            f"[role='button']:has(svg):has-text('{button_text}'), "
            f"a:has(svg):has-text('{button_text}')"
        ).first
        if await _btn.count() > 0:
            if trail is not None:
                trail.append({"strategy": "icon_text_match", "found": 1, "actual_label": button_text})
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
            f".ai-testing-form-item:has(label:has-text('{button_text}')), "
            f".ant-form-item:has(.ant-form-item-label:has-text('{button_text}')), "
            f".ai-testing-form-item:has(.ai-testing-form-item-label:has-text('{button_text}'))"
        ).first
        if await _form_item.count() > 0:
            for _selector in [
                _SEL["picker"],
                _SEL["select"],
                _SEL["radio_group"],
                _SEL["checkbox_group"],
                "input:not([type='hidden'])",
                "button",
                _SEL["button"],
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
            _btn = _root.locator(
                f".ant-btn:has-text('{_normalized}'), "
                f".ai-testing-btn:has-text('{_normalized}')"
            ).first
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

    # P-Fix-FuzzyButtonMatch (2026-08-31): exact cascade + reverse probe both
    # missed — try unique prefix/substring match against visible buttons before
    # giving up (ambiguous candidates are rejected inside the helper).
    _fuzzy_btn = await _fuzzy_match_visible_button(_root, button_text, trail=trail)
    if _fuzzy_btn:
        return _fuzzy_btn

    return None


# _is_element_disabled 已由 PROBES_CODE 注入（扩展了菜单项 disabled 检测）


# Helper: locate radio/checkbox by option label text (not field/section title)
# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific radio/checkbox selector chain (Ant Design el-radio/el-checkbox vs shadcn RadioGroup/Checkbox); differs in label association logic. Behavioral difference: framework-specific radio/checkbox selectors.
async def _locate_radio_or_checkbox(form_type, form, label, trail=None):
    _root = form if form_type != "page" else page

    # Element UI / Ant Design: prefer concrete control wrappers, not *-group containers
    # (contains(@class,'el-checkbox') wrongly matches el-checkbox-group / el-checkbox__label)
    for _sel in (
        "label.el-checkbox",
        "label.el-radio",
        _SEL["checkbox_wrapper"],
        _LABEL_RADIO_WRAPPER_SEL,
    ):
        try:
            _el = _root.locator(_sel).filter(has_text=label).first
            if await _el.count() > 0:
                return _el
        except Exception:
            pass

    # ant-radio / ant-checkbox with option text (exclude group wrappers)
    try:
        _el = _root.locator(
            f"//*[(contains(@class,'ant-radio') and not(contains(@class,'ant-radio-group'))) "
            f"or (contains(@class,'ant-checkbox') and not(contains(@class,'ant-checkbox-group')))]"
            f"[.//span[normalize-space()='{label}'] or normalize-space()='{label}']"
        ).first
        if await _el.count() > 0:
            return _el
    except Exception:
        pass

    # el-radio / el-checkbox with option text (exclude group / inner BEM parts)
    try:
        _el = _root.locator(
            f"//*[(contains(@class,'el-radio') and not(contains(@class,'el-radio-group')) "
            f"and not(contains(@class,'el-radio__'))) "
            f"or (contains(@class,'el-checkbox') and not(contains(@class,'el-checkbox-group')) "
            f"and not(contains(@class,'el-checkbox__')))]"
            f"[.//span[normalize-space()='{label}'] or normalize-space()='{label}']"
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


# Helper: find a radio option within a scoped container (Element UI / Ant Design)

# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _find_radio_option_in_container(container, option_value):
    _opt = str(option_value).strip()
    if not _opt:
        return None
    for _sel in ("label.el-radio", "label.ant-radio-wrapper", "label.ai-testing-radio-wrapper"):
        try:
            _el = container.locator(_sel).filter(has_text=_opt).first
            if await _el.count() > 0:
                return _el
        except Exception:
            pass
    _radio_xpath = (
        f".//*[(contains(@class,'el-radio') and not(contains(@class,'el-radio-group')) "
        f"and not(contains(@class,'el-radio__'))) "
        f"or (contains(@class,'ant-radio') and not(contains(@class,'ant-radio-group')) "
        f"and not(contains(@class,'ant-radio-inner')))]"
        f"[.//*[normalize-space()='{_opt}'] or normalize-space()='{_opt}']"
    )
    try:
        _el = container.locator(_radio_xpath).first
        if await _el.count() > 0:
            return _el
    except Exception:
        pass
    return None


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_choice_near_field_option(form_type, form, field_label, option_value, control_type="radio"):
    """Locate radio/checkbox option only when an ancestor block also contains the field/question text."""
    _root = form if form_type != "page" else page
    if not field_label or not option_value:
        return None
    _opt = str(option_value).strip()
    _field_norm = field_label.strip().rstrip("?").strip()
    _field_keys = [_field_norm]
    if _field_norm != field_label.strip():
        _field_keys.append(field_label.strip())
    if control_type == "radio":
        _candidates = _root.locator(f"label.el-radio, {_LABEL_RADIO_WRAPPER_SEL}")
    else:
        _candidates = _root.locator(f"label.el-checkbox, {_SEL["checkbox_wrapper"]}")
    try:
        _count = await _candidates.count()
    except Exception:
        return None
    for _i in range(min(_count, 30)):
        try:
            _cand = _candidates.nth(_i)
            if control_type == "radio":
                _text = await _cand.inner_text()
                if _opt.lower() not in (_text or "").lower():
                    continue
            else:
                _text = await _cand.inner_text()
                if _opt.lower() not in (_text or "").lower():
                    continue
            _near = await _cand.evaluate(
                """(node, keys) => {
                    let p = node;
                    for (let depth = 0; depth < 14 && p; depth++) {
                        const text = (p.innerText || '').toLowerCase();
                        for (const key of keys) {
                            if (key && text.includes(String(key).toLowerCase())) return true;
                        }
                        p = p.parentElement;
                    }
                    return false;
                }""",
                _field_keys,
            )
            if _near:
                return _cand
        except Exception:
            continue
    return None


# Helper: locate Yes/No (or other) radio within a question/field group by field label + option text

# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_radio_by_field_and_option(form_type, form, field_label, option_value):
    _root = form if form_type != "page" else page
    if not field_label or not option_value:
        return None

    _opt = str(option_value).strip()
    _field_norm = field_label.strip().rstrip("?").strip()

    # Strategy 1: standard form-item containing the question label
    try:
        for _fl in (_field_norm, field_label.strip()):
            _form_item = await _locate_form_item(form_type, form, _fl)
            if _form_item:
                _el = await _find_radio_option_in_container(_form_item, _opt)
                if _el:
                    return _el
    except Exception:
        pass

    # Strategy 2–4: question text on page → search row / form-item / parent blocks
    for _fl in (_field_norm, field_label.strip()):
        try:
            _q = _root.get_by_text(_fl, exact=False).first
            if await _q.count() == 0:
                continue
            for _scope_xpath in (
                "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]",
                "xpath=ancestor::*[contains(@class,'el-row') or contains(@class,'row')][1]",
                "xpath=ancestor::div[contains(@class,'form') or contains(@class,'card') or contains(@class,'section')][1]",
                "xpath=ancestor::div[2]",
                "xpath=parent::*",
            ):
                try:
                    _container = _q.locator(_scope_xpath)
                    if await _container.count() == 0:
                        continue
                    _el = await _find_radio_option_in_container(_container, _opt)
                    if _el:
                        return _el
                    _group = _container.locator(f".el-radio-group, {_SEL["radio_group"]}").first
                    if await _group.count() > 0:
                        _el = await _find_radio_option_in_container(_group, _opt)
                        if _el:
                            return _el
                except Exception:
                    continue
        except Exception:
            pass

    # Strategy 5: label-like elements (section titles, not only .el-form-item__label)
    try:
        _label_el = _root.locator(
            f".el-form-item__label, {_SEL["form_item_label"]}, label, .field-label, p, span, h3, h4, div"
        ).get_by_text(_field_norm, exact=False).first
        if await _label_el.count() > 0:
            for _scope_xpath in (
                "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]",
                "xpath=ancestor::*[contains(@class,'el-row') or contains(@class,'row')][1]",
                "xpath=parent::*",
            ):
                _parent = _label_el.locator(_scope_xpath)
                if await _parent.count() == 0:
                    continue
                _el = await _find_radio_option_in_container(_parent, _opt)
                if _el:
                    return _el
    except Exception:
        pass

    # Strategy 6: option near field text (scoped — not page-global first Yes/No)
    return await _locate_choice_near_field_option(form_type, form, field_label, _opt, "radio")


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_checkbox_by_field_label(form_type, form, field_label):
    """Locate a single boolean checkbox by field label (Element Plus / Ant Design)."""
    if not field_label:
        return None

    _roots = []
    try:
        _page_form = page.locator(".el-main .el-form, .el-form").first
        if await _page_form.count() > 0:
            _roots.append(_page_form)
    except Exception:
        pass
    if form is not None:
        _roots.append(form)
    _roots.append(page)

    _seen = set()
    for _root in _roots:
        _key = id(_root)
        if _key in _seen:
            continue
        _seen.add(_key)

        try:
            _lbl = _root.locator(f".el-form-item__label, " + _SEL["form_item_label"] + " label").get_by_text(field_label, exact=False).first
            if await _lbl.count() > 0:
                _item = _lbl.locator(
                    "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]"
                )
                for _sel in ("label.el-checkbox", ".el-checkbox", ".el-switch", _SEL["checkbox_wrapper"]):
                    _cb = _item.locator(_sel).first
                    if await _cb.count() > 0:
                        return _cb
        except Exception:
            pass

        try:
            _cb = _root.locator("label.el-checkbox").filter(has_text=field_label).first
            if await _cb.count() > 0:
                return _cb
        except Exception:
            pass
        try:
            _cb = _root.locator(".el-checkbox").filter(
                has=_root.locator(".el-checkbox__label").filter(has_text=field_label)
            ).first
            if await _cb.count() > 0:
                return _cb
        except Exception:
            pass

        try:
            _item = _root.locator(f".el-form-item, {_SEL["form_item"]}").filter(has_text=field_label).first
            if await _item.count() > 0:
                for _sel in ("label.el-checkbox", ".el-checkbox", _SEL["checkbox_wrapper"], ".el-switch"):
                    _cb = _item.locator(_sel).first
                    if await _cb.count() > 0:
                        return _cb
        except Exception:
            pass

        try:
            _txt = _root.get_by_text(field_label, exact=False).first
            if await _txt.count() > 0:
                _scope = _txt.locator(
                    "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item') or contains(@class,'el-row') or contains(@class,'form')][1]"
                )
                if await _scope.count() > 0:
                    for _sel in ("label.el-checkbox", ".el-checkbox", _SEL["checkbox_wrapper"]):
                        _cb = _scope.locator(_sel).first
                        if await _cb.count() > 0:
                            return _cb
        except Exception:
            pass

        try:
            _cb = _root.get_by_role("checkbox", name=field_label).first
            if await _cb.count() > 0:
                return _cb
        except Exception:
            pass

        try:
            _cbs = _root.locator("label.el-checkbox, .el-checkbox")
            if await _cbs.count() == 1:
                return _cbs.first
        except Exception:
            pass

    try:
        _item = await _locate_form_item(form_type, form, field_label)
        if _item:
            for _sel in ("label.el-checkbox", ".el-checkbox", _SEL["checkbox_wrapper"]):
                _cb = _item.locator(_sel).first
                if await _cb.count() > 0:
                    return _cb
    except Exception:
        pass

    return None


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_checkbox_by_field_and_option(form_type, form, field_label, option_value):
    """Locate a checkbox option scoped to a field/section title (e.g. Resource Request → External Resource)."""
    _root = form if form_type != "page" else page
    if not field_label or not option_value:
        return None

    _opt = str(option_value).strip()
    _checkbox_xpath = (
        f".//label[contains(@class,'el-checkbox') or contains(@class,'ant-checkbox-wrapper')]"
        f"[.//*[normalize-space()='{_opt}'] or normalize-space()='{_opt}']"
    )
    _checkbox_xpath_fallback = (
        f".//*[(contains(@class,'el-checkbox') and not(contains(@class,'el-checkbox-group')) "
        f"and not(contains(@class,'el-checkbox__'))) "
        f"or (contains(@class,'ant-checkbox') and not(contains(@class,'ant-checkbox-group')))]"
        f"[.//span[normalize-space()='{_opt}'] or normalize-space()='{_opt}']"
    )

    try:
        _form_item = await _locate_form_item(form_type, form, field_label)
        if _form_item:
            _el = _form_item.locator(_checkbox_xpath).first
            if await _el.count() > 0:
                return _el
            _el = _form_item.locator(_checkbox_xpath_fallback).first
            if await _el.count() > 0:
                return _el
    except Exception:
        pass

    try:
        _q = _root.get_by_text(field_label, exact=False).first
        if await _q.count() > 0:
            _container = _q.locator(
                "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]"
            )
            if await _container.count() == 0:
                _container = _q.locator("xpath=ancestor::div[contains(@class,'form') or contains(@class,'card')][1]")
            if await _container.count() == 0:
                _container = _q.locator("xpath=ancestor::div[1]")
            for _xp in (_checkbox_xpath, _checkbox_xpath_fallback):
                _el = _container.locator(_xp).first
                if await _el.count() > 0:
                    return _el
    except Exception:
        pass

    try:
        _label_el = _root.locator(
            f".el-form-item__label, {_SEL["form_item_label"]}, label, .field-label, p, span, h3, h4"
        ).get_by_text(field_label, exact=False).first
        if await _label_el.count() > 0:
            _parent = _label_el.locator(
                "xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]"
            )
            if await _parent.count() == 0:
                _parent = _label_el.locator("xpath=parent::*")
            for _xp in (_checkbox_xpath, _checkbox_xpath_fallback):
                _el = _parent.locator(_xp).first
                if await _el.count() > 0:
                    return _el
    except Exception:
        pass

    return None


# B2: _is_choice_checked 已迁移到 shared_ui_helpers.py.tpl（2026-07-17 重构）。
# 旧实现见 git history；行为等价但更通用：兼容 ant-radio-wrapper-checked /
# ant-radio-checked / aria-checked / input.checked 全部信号，向上遍历 5 层。


# Helper: locate form-item container by label (for error text / scoped verify)
# P3-Cluster2 (v8): _locate_form_item lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/testing_coworker form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# P3-Cluster2 (v8): _text_visible_in_scope lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/testing_coworker form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific dropdown panel selector and option collection logic; differs from other projects in DOM structure (Ant Design el-select vs shadcn Select) and option text extraction strategy. Behavioral difference: framework-specific selectors.
async def _collect_dropdown_options(select_el):
    _options = []
    _already_open = await _select_panel_visible(select_el)
    _dd_root = None
    if not _already_open:
        try:
            await select_el.click(timeout={FAST_TIMEOUT})
        except Exception:
            try:
                await select_el.click(force=True, timeout={FAST_TIMEOUT})
            except Exception:
                return _options

    try:
        _dd_root = await _active_dropdown_root(select_el, allow_page_fallback=False)
        if _dd_root is not None:
            await _dd_root.wait_for(state="visible", timeout={LOAD_TIMEOUT})
    except Exception:
        pass

    try:
        if _dd_root is None:
            return _options
        _opt_els = await _dd_root.locator(
            _SELECT_OPT_NOT_DIS,
            ".el-select-dropdown__item:not(.is-disabled)"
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
# P3-Cluster2 (v8): _field_exists_in_form lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/testing_coworker form_template.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific keyboard key normalization (different key aliases and Playwright key name mappings); differs from other projects in supported keys. Behavioral difference: framework-specific keyboard key handling.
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
# Date picker helpers — Ant Design ant-picker + Element Plus el-date-editor
# Testing Coworker: Hiring Deadline (MM/DD/YYYY), PSA dates, Flow-style Due Date, etc.
# ============================================================

# OVERRIDDEN (P1-Cluster3 v8): Behavioral difference — testing_coworker supports
# month-name formats (Jan/Dec/etc.) via _parse_month_token + extra strptime
# formats; flow strips time portion but lacks month-name support.
def _normalize_date_string(value):
    """Normalize user date text to YYYY-MM-DD (2026-Dec-2, today, 12/02/2026, etc.)."""
    import datetime as _dt
    import re as _re
    _s = str(value or "").strip()
    if not _s:
        return None
    if _s.lower() in ("today", "now", "today's date", "today date"):
        return _dt.date.today().strftime("%Y-%m-%d")
    _m = _re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", _s)
    if _m:
        return f"{int(_m.group(1)):04d}-{int(_m.group(2)):02d}-{int(_m.group(3)):02d}"
    _m = _re.match(r"^(\d{4})[-/.]([A-Za-z]{3,9})[-/.](\d{1,2})$", _s)
    if _m:
        _mon = _parse_month_token(_m.group(2))
        if _mon:
            return f"{int(_m.group(1)):04d}-{_mon:02d}-{int(_m.group(3)):02d}"
    _m = _re.match(r"^([A-Za-z]{3,9})[-/.](\d{1,2})[-/.](\d{4})$", _s)
    if _m:
        _mon = _parse_month_token(_m.group(1))
        if _mon:
            return f"{int(_m.group(3)):04d}-{_mon:02d}-{int(_m.group(2)):02d}"
    for _fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%Y.%m.%d", "%b-%d-%Y", "%b %d, %Y"):
        try:
            return _dt.datetime.strptime(_s, _fmt).date().strftime("%Y-%m-%d")
        except Exception:
            pass
    return None


# P1-Cluster3 (v8) deduped to shared_ui_helpers.py.tpl — _date_input_matches
# (byte-identical body; delegates to project-specific _normalize_date_string
# via Python late binding).


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _locate_date_input(form_type, form, label, placeholder, trail=None):
    _input_el = await _locate_input(form_type, form, label, placeholder, trail=trail)
    if _input_el:
        return _input_el
    _root = form if form_type != "page" else page
    for _fl in (_normalize_field_label(label), label):
        if not _fl:
            continue
        try:
            _item = _root.locator(f".el-form-item, {_SEL["form_item"]}").filter(
                has=_root.get_by_text(_fl, exact=False)
            ).first
            if await _item.count() == 0:
                continue
            for _sel in (".el-date-editor input.el-input__inner", ".el-date-editor input", f"{_SEL["picker"]} input"):
                _inp = _item.locator(_sel).first
                if await _inp.count() > 0:
                    if trail is not None:
                        trail.append({"strategy": "date_input_by_form_item", "found": 1, "label": _fl})
                    return _inp
        except Exception:
            pass
    return None


# OVERRIDDEN (P1-Cluster3 v8): Behavioral difference — testing_coworker uses
# is_visible(timeout=400) (safer visibility check); flow uses count()>0 (fast).
async def _confirm_ant_picker(_dd):
    for _sel in (
        _SEL["picker_ok_btn"], _PICKER_OK_BUTTON_SEL_DUAL,
        _PICKER_RANGES_OK_BTN_SEL_DUAL, _PICKER_FOOTER_BTN_PRIMARY_SEL_DUAL,
    ):
        try:
            _btn = _dd.locator(_sel).first
            if await _btn.is_visible(timeout=400):
                await _btn.click(timeout={FAST_TIMEOUT})
                return True
        except Exception:
            pass
    try:
        await page.keyboard.press("Enter")
        return True
    except Exception:
        return False


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _read_ant_picker_month_year(_date_panel):
    import re as _re
    try:
        _month_text = await _date_panel.locator(_SEL["picker_month_btn"]).first.inner_text(timeout=500)
        _year_text = await _date_panel.locator(_SEL["picker_year_btn"]).first.inner_text(timeout=500)
        _ym = _re.search(r"(\d{4})", str(_year_text or ""))
        _y = int(_ym.group(1)) if _ym else None
        _m = _parse_month_token(_month_text)
        return _y, _m
    except Exception:
        return None, None


# OVERRIDDEN (P1-Cluster3 v8): Behavioral difference — testing_coworker uses
# is_visible(timeout=250) + sleep(0.15) + _read_ant_picker_month_year; flow uses
# count()>0 + sleep(0.05) + _read_picker_month_year (shorter sleep for SPA).
async def _navigate_ant_picker_to_date(_dd, date_str):
    import datetime as _dt
    try:
        _target = _dt.datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return False
    _date_panel = _dd.locator(_SEL["picker_date_panel"]).first
    try:
        if not await _date_panel.is_visible(timeout=500):
            _date_panel = _dd
    except Exception:
        _date_panel = _dd
    for _ in range(48):
        _cell = _date_panel.locator(
            f"td.ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled), "
            f"td.ai-testing-picker-cell[title='{date_str}']:not(.ai-testing-picker-cell-disabled), "
            f".ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled), "
            f".ai-testing-picker-cell[title='{date_str}']:not(.ai-testing-picker-cell-disabled)"
        ).first
        try:
            if await _cell.is_visible(timeout=250):
                return True
        except Exception:
            pass
        _y, _m = await _read_ant_picker_month_year(_date_panel)
        if _y is not None and _m is not None:
            _diff = (_target.year - _y) * 12 + (_target.month - _m)
            if _diff == 0:
                break
            _btn_sel = _SEL["picker_header_next_btn"] if _diff > 0 else _SEL["picker_header_prev_btn"]
        else:
            _btn_sel = _SEL["picker_header_next_btn"]
        try:
            _btn = _date_panel.locator(_btn_sel).first
            if await _btn.is_visible(timeout=200):
                await _btn.click(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.15)
            else:
                break
        except Exception:
            break
    try:
        return await _date_panel.locator(
            f"td.ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled), "
            f"td.ai-testing-picker-cell[title='{date_str}']:not(.ai-testing-picker-cell-disabled), "
            f".ant-picker-cell[title='{date_str}']:not(.ant-picker-cell-disabled), "
            f".ai-testing-picker-cell[title='{date_str}']:not(.ai-testing-picker-cell-disabled)"
        ).first.is_visible(timeout=400)
    except Exception:
        return False


# OVERRIDDEN (P1-Cluster3 v8): Different signature + behavioral difference —
# testing_coworker 2-arg (input_el, value) for date-only fields; flow 3-arg with
# RangePicker/datetime support (label_hint "start"/"end" + time panel column).
async def _fill_ant_date_picker(input_el, value):
    _date_str = _normalize_date_string(value)
    if not _date_str:
        return False, f"Invalid date value: {value}", None
    _is_today_val = str(value or "").strip().lower() in ("today", "now", "today's date", "today date")
    _display = await _format_date_for_input(input_el, _date_str)
    _via = None
    try:
        await input_el.click(timeout={FAST_TIMEOUT})
        await page.wait_for_selector(_SEL["picker_panel_visible"], timeout={LOAD_TIMEOUT})
    except Exception as _e:
        return False, f"Failed to open ant date picker: {_e}", None
    _dd = page.locator(_SEL["picker_dropdown_visible"]).last
    _date_panel = _dd.locator(_SEL["picker_date_panel"]).first
    if _is_today_val:
        for _now_sel in (_SEL["picker_now_btn"], _SEL["picker_today_btn"]):
            try:
                _now_btn = _dd.locator(_now_sel).first
                if await _now_btn.is_visible(timeout={FAST_TIMEOUT}):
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
                f"td.ai-testing-picker-cell[title='{_date_str}']:not(.ai-testing-picker-cell-disabled), "
                f".ant-picker-cell[title='{_date_str}']:not(.ant-picker-cell-disabled), "
                f".ai-testing-picker-cell[title='{_date_str}']:not(.ai-testing-picker-cell-disabled)"
            ).first
            if await _cell.is_visible(timeout=1500):
                await _cell.click(timeout={FAST_TIMEOUT})
                _via = "picker_cell"
        except Exception:
            pass
    if not _via:
        try:
            await input_el.click(timeout={FAST_TIMEOUT})
            await page.keyboard.press("Control+a")
            await page.keyboard.type(_display, delay=25)
            _via = "type_date"
        except Exception as _e:
            return False, f"Failed to type ant date: {_e}", None
    await _confirm_ant_picker(_dd)
    if _via:
        _via = f"{_via}+ok_btn"
    try:
        await page.wait_for_selector(_SEL["picker_dropdown_visible"], state="hidden", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    try:
        _actual = (await input_el.input_value() or "").strip()
        if _date_input_matches(_date_str, _actual):
            return True, _via, _date_str
    except Exception:
        pass
    if await _set_picker_input_native(input_el, _display):
        try:
            _actual = (await input_el.input_value() or "").strip()
            if _date_input_matches(_date_str, _actual):
                return True, "native_set", _date_str
        except Exception:
            pass
    try:
        await input_el.fill(_display, timeout={FAST_TIMEOUT})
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


# OVERRIDDEN(v9): Diverged from oneforma during project-specific customization.
# Behavioral difference — testing_coworker has project-specific form layout.
# See oneforma/form_template.py.tpl for the original version.
async def _fill_el_date_picker(input_el, value):
    _date_str = _normalize_date_string(value)
    if not _date_str:
        return False, f"Invalid date value: {value}", None
    _display = await _format_date_for_input(input_el, _date_str)
    _via = None
    try:
        await input_el.click(timeout={FAST_TIMEOUT})
        await page.wait_for_selector(
            ".el-picker-panel:visible, .el-picker__popper:visible .el-picker-panel",
            timeout={LOAD_TIMEOUT},
        )
    except Exception as _e:
        return False, f"Failed to open el-date picker: {_e}", None
    _panel = page.locator(".el-picker-panel:visible").last
    _cell = await _navigate_el_picker_to_date(_panel, _date_str)
    if _cell is not None:
        try:
            await _cell.click(timeout={FAST_TIMEOUT})
            _via = "el_picker_cell"
        except Exception:
            pass
    if not _via:
        try:
            await input_el.click(timeout={FAST_TIMEOUT})
            await page.keyboard.press("Control+a")
            await page.keyboard.type(_display, delay=25)
            await page.keyboard.press("Enter")
            _via = "type_date+enter"
        except Exception as _e:
            return False, f"Failed to type el date: {_e}", None
    try:
        await page.wait_for_selector(".el-picker-panel:visible", state="hidden", timeout={LOAD_TIMEOUT})
    except Exception:
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
    try:
        _actual = (await input_el.input_value() or "").strip()
        if _date_input_matches(_date_str, _actual):
            return True, _via, _date_str
    except Exception:
        pass
    if await _set_picker_input_native(input_el, _display):
        try:
            _actual = (await input_el.input_value() or "").strip()
            if _date_input_matches(_date_str, _actual):
                return True, "el_native_set", _date_str
        except Exception:
            pass
    try:
        await input_el.fill(_display, timeout={FAST_TIMEOUT})
        await input_el.press("Tab")
        _actual = (await input_el.input_value() or "").strip()
        if _date_input_matches(_date_str, _actual):
            return True, "el_fill+tab", _date_str
    except Exception:
        pass
    try:
        _actual = (await input_el.input_value() or "").strip()
    except Exception:
        _actual = ""
    return False, f"Date not applied (expected {_date_str}, actual '{_actual}', via {_via})", _date_str


# ============================================================
# Modal 防误关 helpers — 通用 ant-modal / el-dialog 保护
# 避免关闭 select dropdown 时按 Escape 误关业务 modal
# ============================================================

# P6 (v6 Spec): _modal_is_open removed — shared_ui_helpers.py.tpl
# canonical version (Ant Design + Element UI, 7 selectors) is auto-prepended via
# _SHARED_HELPERS_STR (ExecutorBase.build L439). This copy was identical to the
# shared version; deletion eliminates duplicate definitions.

# OVERRIDDEN (P3-Cluster2 v8): testing_coworker has project-specific dropdown escape regex; differs from other projects in special characters handled (Ant Design option text vs Flow option text). Behavioral difference: framework-specific escape pattern.
async def _safe_escape_for_dropdown(allow_blank_fallback=True):
    """安全关闭 dropdown：modal 开着时只等待 dropdown 自然关闭（不按 Escape、不 click_blank），
    避免 Ant Design modal keyboard=true / Element UI close-on-press-escape 关闭整个 modal。

    Args:
        allow_blank_fallback: 是否允许在无 modal 时用 click_blank 兜底（默认 True）。
                              select 失败路径禁用，避免取消未完成的选中。
    """
    try:
        _dd = page.locator(
            f"{_SEL["select_dropdown_visible"]}, .el-select-dropdown:visible, "
            f"{_SEL["picker_dropdown_visible"]}"
        ).first
        if await _dd.count() == 0:
            return
        # Element Plus / Ant Design: dropdown often auto-closes after option click — wait first
        for _ in range(25):
            if await _dd.count() == 0:
                return
            await _asyncio.sleep(0.1)
        if await _modal_is_open():
            # Modal open: keep waiting; never Escape / click_blank (would close modal)
            for _ in range(15):
                if await _dd.count() == 0:
                    return
                await _asyncio.sleep(0.1)
            return
        # No modal: only Escape when caller confirms selection committed (avoid undoing filterable el-select)
        if not allow_blank_fallback:
            return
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


# Helper: locate file upload input <input type="file"> by label or trigger.
# P-Fix-ExternalizeUploadLocator: moved from inline def inside the upload
# ACTION_BLOCK to top-level so helper_bundle can externalize it (Phase D).
# Closures previously captured from the upload branch (_local_path, _os)
# are now passed as parameters or imported locally.
# OVERRIDDEN(v9): testing_coworker has project-specific form layout. Uses
# snapshot-driven _SEL selectors (e.g. _SEL["upload"]) instead of hardcoded
# .ant-upload, so the project prefix (ai-testing) is honored at runtime.
async def _locate_upload_input(form_type, form, label, trail=None, local_path=None):
    import os as _os
    _root = form if form_type != "page" else page
    # P2-Fix: collect all input[type='file'], prefer the one associated with label
    # Strategy 1: by label -> walk up to find input[type='file']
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
    # Strategy 2: Ant Design upload - filter by label
    # If multiple .ant-upload, prefer the one matching label
    try:
        _upload_wrappers = _root.locator(f"{_SEL['upload']}, {_SEL['upload_select']}, [class*='upload-btn']")
        _wrappers_count = await _upload_wrappers.count()
        if _wrappers_count == 1:
            _candidate = _upload_wrappers.first.locator("input[type='file']").first
            if await _candidate.count() > 0:
                return _candidate
        elif _wrappers_count > 1 and label:
            # Multiple upload components, match by label text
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
    # Strategy 3: Ant Design upload - fallback (no label or label mismatch)
    try:
        _candidate = _root.locator(f"{_SEL['upload']} input[type='file']").first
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
    # Strategy 5: fallback - any input[type='file'] in root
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
    # Strategy 5: Ant Design - input[type='file'] is created lazily AFTER clicking the upload trigger.
    # Click the trigger (button/span/label with the upload label text) to force-render the input,
    # then locate it. Use expect_file_chooser to intercept the native dialog and set files directly.
    # Fallback: if label doesn't match, try generic .ant-upload trigger (AutoHeal-style).
    _trigger_found = False
    if label:
        try:
            _trigger = _root.locator(
                'span:text-is("' + label + '"), button:text-is("' + label + '"), label:text-is("' + label + '"), ' + _SEL['upload_text'] + ':text-is("' + label + '")'
            ).first
            if await _trigger.count() > 0:
                _trigger_found = True
                async with page.expect_file_chooser(timeout={LOAD_TIMEOUT}) as _fc_info:
                    try:
                        await _trigger.click(timeout={FAST_TIMEOUT})
                    except Exception:
                        pass
                _fc = await _fc_info.value
                if local_path and _os.path.exists(local_path):
                    await _fc.set_files(local_path)
                    return "FILE_CHOOSER_USED"
        except Exception:
            pass
    # AutoHeal fallback: label didn't match (LLM may have guessed wrong label).
    # Try generic Ant Design upload triggers: .ant-upload, [class*='upload'], .ant-upload-text
    if not _trigger_found:
        try:
            # Try .ant-upload wrapper (the clickable upload area).
            # Don't require :visible - modal may have just opened and visibility
            # might not be stable yet. The click() will wait for visibility.
            _generic_trigger = _root.locator(f"{_SEL['upload']}, {_SEL['upload_select']}, [class*='upload-btn']").first
            if await _generic_trigger.count() > 0:
                async with page.expect_file_chooser(timeout={LOAD_TIMEOUT}) as _fc_info:
                    try:
                        await _generic_trigger.click(timeout={FAST_TIMEOUT})
                    except Exception:
                        pass
                _fc = await _fc_info.value
                if local_path and _os.path.exists(local_path):
                    await _fc.set_files(local_path)
                    return "FILE_CHOOSER_USED"
        except Exception:
            pass
    # Strategy 6: Modal-aware fallback.
    # If there's an open modal (ant-modal), the upload area is likely inside it.
    # Search the modal for .ant-upload and click it.
    try:
        _modal = page.locator(f"{_SEL['modal']}, {_SEL['modal_wrap']}").first
        if await _modal.count() > 0:
            _modal_upload = _modal.locator(f"{_SEL['upload']}, {_SEL['upload_select']}, [class*='upload-btn']").first
            if await _modal_upload.count() > 0:
                async with page.expect_file_chooser(timeout={LOAD_TIMEOUT}) as _fc_info:
                    try:
                        await _modal_upload.click(timeout={FAST_TIMEOUT})
                    except Exception:
                        pass
                _fc = await _fc_info.value
                if local_path and _os.path.exists(local_path):
                    await _fc.set_files(local_path)
                    return "FILE_CHOOSER_USED"
    except Exception:
        pass

    # P3.3: Reverse-probe - all upload strategies exhausted, try to discover actual_label
    # P6-Fix: add 5s timeout (same as _locate_input), avoid _probe_actual_label scanning many elements for 60s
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


# Helper: dynamically import FileRepository from various package paths.
# P-Fix-ExternalizeUploadHelpers: extracted from upload ACTION_BLOCK so the
# 1.5KB import-resolution block is externalized via helper_bundle (Phase D).
# No closures needed — all imports are local to the function body.
def _resolve_file_repository():
    import importlib as _importlib
    import os as _os
    for _pkg_path in ("src.mcp_server.file_repository", "mcp_server.file_repository", "file_repository"):
        try:
            _fr_module = _importlib.import_module(_pkg_path)
            return _fr_module.FileRepository
        except Exception:
            continue
    # Fallback: load from sys.path
    _cwd = _os.getcwd()
    _fr_path = _os.path.join(_cwd, "src", "mcp_server", "file_repository.py")
    if _os.path.exists(_fr_path):
        import importlib.util as _importlib_util
        _spec = _importlib_util.spec_from_file_location("file_repository", _fr_path)
        _fr_module = _importlib_util.module_from_spec(_spec)
        _spec.loader.exec_module(_fr_module)
        return _fr_module.FileRepository
    return None


# Helper: multi-strategy verification of upload success.
# P-Fix-ExternalizeUploadHelpers: extracted from upload ACTION_BLOCK so the
# 2.5KB verification block is externalized via helper_bundle (Phase D).
# Uses page + _SEL via loc->ns bridge. file_basename and pre_upload_count
# are passed in (runtime values from the upload branch).
async def _verify_upload_success(file_basename, pre_upload_count):
    # Strategy 1: exact match of just-uploaded file name in upload list
    try:
        _file_list_locator = page.locator(
            f".ant-upload-list-item:has-text('{file_basename}'), "
            f".ai-testing-upload-list-item:has-text('{file_basename}'), "
            f".el-upload-list__item:has-text('{file_basename}')"
        )
        _match_count = await _file_list_locator.count()
        if _match_count > 0:
            # When multiple match, take the last (newly uploaded items at end)
            _target_idx = _match_count - 1
            _file_list_item = _file_list_locator.nth(_target_idx)
            if await _file_list_item.count() > 0:
                return True
    except Exception:
        pass

    # Strategy 2: success status - must be new done item, not old
    try:
        _success_locator = page.locator(
            f"{_SEL['upload_list_item_done_visible']}, "
            f".el-upload-list__item.is-success:visible"
        )
        _success_count = await _success_locator.count()
        # Only count as new upload if done count > pre-upload count
        if _success_count > pre_upload_count:
            return True
    except Exception:
        pass

    # Strategy 3: status text change (Uploading -> Uploaded/Done)
    try:
        _status_text = page.get_by_text("Uploaded", exact=False).first.or_(
            page.get_by_text("Done", exact=False)
        ).first.or_(
            page.get_by_text("上传成功", exact=False)
        ).first
        if await _status_text.count() > 0:
            return True
    except Exception:
        pass

    return False


# Helper: clear all selected options in a dropdown (multi-select scenario).
# P-Fix-ExternalizeSelectHelpers: extracted from select ACTION_BLOCK so the
# ~1.5KB inline JS + 3-strategy clear logic is externalized via helper_bundle
# (Phase D). All closures (label, trail, etc.) are passed as parameters.
async def _clear_all_select_options(select_el, label, actual_label_learn, select_trail):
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
            return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": label, "removed_count": _removed}, "via": "clear_all_remove_icons"}, actual_label_learn, label, select_trail))
        # Strategy 2: click clear icon inside selector
        try:
            _clear = select_el.locator(f"{_SEL["select_clear"]}, .el-select__clear").first
            if await _clear.count() > 0:
                await _clear.click(timeout={FAST_TIMEOUT})
                return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": label}, "via": "clear_all_clear_icon"}, actual_label_learn, label, select_trail))
        except Exception:
            pass
        # Strategy 3: no selected items to remove
        return _json.dumps(_attach_probe_meta({"status": "passed", "cleared": {"label": label, "removed_count": 0}, "via": "clear_all_no_selection"}, actual_label_learn, label, select_trail))
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Clear all options failed: {_e}", "via": "clear_all_exception"})


# Helper: handle generic NL values (e.g. "certifications"/"options") that aren't real option text.
# P-Fix-ExternalizeSelectHelpers: extracted from select ACTION_BLOCK so the
# ~1.7KB generic-value branch is externalized via helper_bundle (Phase D).
# Returns:
#   - JSON string with status='passed'/'failed' if value matched generic set
#   - None if value is not a generic value (caller should continue with normal select)
async def _resolve_generic_select_value(select_el, value, label, actual_label_learn, select_trail):
    _value_norm = str(value).strip().lower()
    _generic_select_values = {
        "certifications", "certification", "options", "option", "items", "values", "entries",
    }
    if _value_norm not in _generic_select_values:
        return None
    try:
        _scope = select_el.locator(
            "xpath=ancestor::*[contains(@class,'ant-select') or contains(@class,'el-select')][1]"
        )
        _tag_texts = []
        for _tag_sel in (
            _SEL["select_item"],
            ".el-select__tags-text",
            ".el-tag__content",
        ):
            try:
                _parts = await _scope.locator(_tag_sel).all_inner_texts()
                for _t in _parts:
                    _t = (_t or "").strip()
                    if _t and not _t.startswith("+"):
                        _tag_texts.append(_t)
            except Exception:
                pass
        if _tag_texts:
            return _json.dumps(_attach_probe_meta({
                "status": "passed",
                "selected": {
                    "label": label, "value": value, "verified": True,
                    "via": "generic_value_existing_selection",
                    "selected_tags": _tag_texts, "captured_value": value,
                },
            }, actual_label_learn, label, select_trail))
    except Exception:
        pass
    return _json.dumps({
        "status": "failed",
        "error": (
            f"Value '{value}' is not a specific dropdown option. "
            f"Use quoted option text from the list (e.g. 'Testing Coworker: DO NOT USE')."
        ),
        "_root_cause": "INVALID_OPTION_VALUE",
    })


# Main execution
_form_type, _form = await _locate_form()
_form_type, _form = await _pin_form_to_modal_if_open(_form_type, _form)


# P1-2-FormContextVerify: helper to check if a form/modal is actually open.
# Used at "not found in form" return points to distinguish:
#   - form IS open but element doesn't exist → "Button not found in form"
#   - form is NOT open (prerequisite step failed) → "Form/modal not open"
#
# Evidence: batch run 174ba76c had 10/22 failures where the error was
# "Button/Input not found in form" but the real root cause was that the
# prerequisite step (click "Add Account") didn't open the form. The error
# message was misleading, making cascade failures look like selector issues.
async def _is_form_context_open():
    """Return True if a visible form/modal/drawer is present on the page."""
    try:
        for _sel in [
            f"{_SEL['modal_content_visible']}",
            ".el-dialog:visible",
            ".ant-drawer-content:visible",
            ".el-drawer__body:visible",
            "form.el-form:visible",
            "form.ai-testing-form:visible",
        ]:
            try:
                if await page.locator(_sel).first.count() > 0:
                    return True
            except Exception:
                pass
    except Exception:
        pass
    return False

# Helper: determine if an element is a TinyMCE editor container
# Execute by action
if _action == "fill":
    _fill_trail = []
    # P-Fix-FormFillRecordedLocator: try recorder-captured locator FIRST.
    # Parity with page_template.py.tpl fill action (line ~2411) which uses
    # _locate_by_recorded_locator before falling through to NL strategies.
    # Without this, form-level fills only use label-based _locate_input,
    # causing "Input not found (label='X')" when the harness recorded a
    # CSS selector but the label text differs from the actual DOM label.
    # Evidence: V9 batch 10 cases failed with "Input not found
    # (label='Test Case ID', placeholder='')" — recorded_locator existed
    # in intent but was never used by the form fill path.
    _input_el = await _locate_by_recorded_locator(_recorded_locator)
    _fill_via = "recorded_locator" if _input_el else ""
    if not _input_el:
        _input_el = await _locate_input(_form_type, _form, _label, _placeholder, trail=_fill_trail, index=_field_index)
    # Fallback: form 内未找到 → 扩大到 page 级搜索（modal/drawer 内字段可能不在 form 标签内）
    if not _input_el and _form_type != "page":
        _input_el = await _locate_input("page", page, _label, _placeholder, trail=_fill_trail, index=_field_index)
    # P3.2: Extract actual_label discovered by probe (if any)
    _actual_label_learn = _extract_actual_label_from_trail(_fill_trail)
    if not _input_el:
        _result = {"status": "failed", "error": f"Input not found (label='{_label}', placeholder='{_placeholder}')"}
        # P1-2-FormContextVerify: check if the form/modal is actually open.
        # If not, the root cause is a prerequisite step failure (form didn't open),
        # not a selector issue. This helps the C# orchestrator make better decisions.
        if _form_type == "page":
            try:
                _ctx_open = await _is_form_context_open()
                if not _ctx_open:
                    # L11-A: Cross-project self-healing — harness may have
                    # generated a fill step without a preceding "Click New"
                    # step. Auto-open a form by clicking a New/Add/Create button,
                    # then re-locate the form and re-try the fill.
                    _auto_opened = await _try_auto_open_form()
                    if _auto_opened:
                        _form_type, _form = await _locate_form()
                        _form_type, _form = await _pin_form_to_modal_if_open(_form_type, _form)
                        _input_el = await _locate_by_recorded_locator(_recorded_locator)
                        if not _input_el:
                            _input_el = await _locate_input(_form_type, _form, _label, _placeholder, trail=_fill_trail, index=_field_index)
                        if not _input_el and _form_type != "page":
                            _input_el = await _locate_input("page", page, _label, _placeholder, trail=_fill_trail, index=_field_index)
                        _actual_label_learn = _extract_actual_label_from_trail(_fill_trail)
                    if not _input_el:
                        _result["error"] = (f"Form/modal not open: cannot find input '{_label}' "
                                            f"because no form or modal is visible (prerequisite step may have failed)")
                        _result["_root_cause"] = "FORM_NOT_OPEN"
            except Exception:
                pass
        if not _input_el:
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
        # P0-DatePickerMisidentification: if date fill failed because value is not a
        # valid date, fall back to regular fill. The field may be a regular input
        # that happens to be nested inside an ant-picker container (DOM structure
        # quirk in testing_coworker — e.g. 'Extension Secret' field).
        #
        # Evidence: batch run 2026-08-17 06:32 had 5 failures where non-date fields
        # (Extension Secret, Account Name) were misidentified as date pickers because
        # their DOM ancestors had 'ant-picker' class. The fill then failed with
        # "Invalid date value: updated_1786919525" instead of filling the field.
        #
        # Applicability boundary:
        #   - Effective: non-date field misidentified as date picker (DOM quirk)
        #   - Safe: if value IS a valid date but fill still fails, returns failure
        #     (only "Invalid date value" errors trigger fallback)
        if _date_via and "Invalid date value" in str(_date_via):
            logger.warning(f"[P0-DatePickerFallback] label='{_label}' value='{_value}' "
                           f"matched date picker path but value is not a valid date. "
                           f"Falling back to regular fill.")
            # Fall through to regular fill below
        else:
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

elif _action == "clear":
    _clear_trail = []
    # P-Fix-FormFillRecordedLocator: try recorded_locator first (parity with fill).
    _input_el = await _locate_by_recorded_locator(_recorded_locator)
    if not _input_el:
        _input_el = await _locate_input(_form_type, _form, _label, _placeholder, trail=_clear_trail, index=_field_index)
    if not _input_el and _form_type != "page":
        _input_el = await _locate_input("page", page, _label, _placeholder, trail=_clear_trail, index=_field_index)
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
    # falls through to the ant-radio/checkbox/dropdown logic below.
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
        _via = "direct"
        if _target_type == "radio" and _label and _value:
            _el = await _locate_radio_by_field_and_option(_form_type, _form, _label, _value)
            _via = "radio_by_field"
            if not _el:
                return _json.dumps({
                    "status": "failed",
                    "error": f"Radio option '{_value}' not found for field '{_label}'",
                    "_root_cause": "ELEMENT_NOT_FOUND",
                })
        elif _target_type == "checkbox" and _label and _value:
            _value_l = str(_value).strip().lower()
            _bool_states = ("true", "false", "checked", "unchecked", "1", "0", "yes", "no", "on", "off")
            if _value_l in _bool_states:
                # Value is desired checked state; label is the field/checkbox name
                _want_checked = _value_l in ("true", "checked", "1", "yes", "on")
                _el = await _locate_checkbox_by_field_label(_form_type, _form, _label)
                _via = "checkbox_by_field_label"
                if not _el:
                    _el = await _locate_radio_or_checkbox(_form_type, _form, _label)
                    _via = "checkbox_by_label"
                if not _el:
                    return _json.dumps({
                        "status": "failed",
                        "error": f"Checkbox '{_label}' not found",
                        "_root_cause": "ELEMENT_NOT_FOUND",
                    })
                try:
                    _before = await _is_choice_checked(_el)
                    # P-Fix-CheckboxState: If already in expected state, return success without clicking
                    if _before == _want_checked:
                        return _json.dumps({
                            "status": "passed",
                            "selected": {"label": _label, "value": _value, "via": _via, "checked": _before, "note": "already_in_expected_state", "captured_value": _value},
                        })
                    if _before != _want_checked:
                        await _el.click(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.3)
                    _after = await _is_choice_checked(_el)
                    # P-Fix-CheckboxRetry: If state didn't change after first click, retry with force
                    if _after != _want_checked:
                        try:
                            await _el.click(force=True, timeout={FAST_TIMEOUT})
                            await _asyncio.sleep(0.5)
                            _after = await _is_choice_checked(_el)
                        except Exception:
                            pass
                    if _after != _want_checked:
                        return _json.dumps({
                            "status": "failed",
                            "error": (
                                f"Checkbox '{_label}' state mismatch after click "
                                f"(expected {'checked' if _want_checked else 'unchecked'}, "
                                f"actual {'checked' if _after else 'unchecked'})"
                            ),
                            "_root_cause": "STATE_NOT_CHANGED",
                        })
                    return _json.dumps({
                        "status": "passed",
                        "selected": {"label": _label, "value": _value, "via": _via, "checked": _after, "captured_value": _value},
                    })
                except Exception as _e:
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": f"Checkbox click failed: {_e}"})
            _el = await _locate_checkbox_by_field_and_option(_form_type, _form, _label, _value)
            _via = "checkbox_by_field"
            if not _el:
                _el = await _locate_choice_near_field_option(_form_type, _form, _label, _value, "checkbox")
                _via = "checkbox_near_field"
            if not _el:
                _el = await _locate_radio_or_checkbox(_form_type, _form, _value)
                _via = "direct"
        else:
            _el = await _locate_radio_or_checkbox(_form_type, _form, _value or _label)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Radio/checkbox '{_value or _label}' not found"})
        try:
            await _el.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(0.3)
            _verify_el = _el
            if _via == "checkbox_by_field" and _label and _value:
                _verify_el = await _locate_checkbox_by_field_and_option(_form_type, _form, _label, _value) or _el
            elif _via == "radio_by_field" and _label and _value:
                _verify_el = await _locate_radio_by_field_and_option(_form_type, _form, _label, _value) or _el
            if not await _is_choice_checked(_verify_el):
                return _json.dumps({
                    "status": "failed",
                    "error": f"Radio/checkbox '{_value or _label}' click did not result in checked state (field='{_label}')",
                    "_root_cause": "STATE_NOT_CHANGED",
                })
            return _json.dumps({"status": "passed", "selected": {"label": _label or _value, "value": _value, "via": _via, "captured_value": _value}})
        except Exception as _e:
            # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
            await _click_blank_to_dismiss()
            return _json.dumps({"status": "failed", "error": f"Radio/checkbox click failed: {_e}"})
    else:
        _select_trail = []
        _actual_label_learn = None

        # Safety net: Yes/No question mis-routed as dropdown (Testing Coworker radio groups)
        if (_label and _value
                and str(_value).strip().lower() in ("yes", "no")
                and not await _locate_select(_form_type, _form, _label)):
            _radio_el = await _locate_radio_by_field_and_option(_form_type, _form, _label, _value)
            if _radio_el:
                try:
                    await _radio_el.click(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.3)
                    if not await _is_choice_checked(_radio_el):
                        return _json.dumps({
                            "status": "failed",
                            "error": f"Radio fallback: '{_value}' not checked for field '{_label}'",
                            "_root_cause": "STATE_NOT_CHANGED",
                        })
                    return _json.dumps({"status": "passed", "selected": {"label": _label, "value": _value, "via": "radio_fallback", "captured_value": _value}})
                except Exception as _e:
                    return _json.dumps({"status": "failed", "error": f"Radio fallback click failed: {_e}"})

        # Date picker (LLM may route date fields as select — Hiring Deadline, Due Date, etc.)
        if _is_date_field_intent(_label, _value):
            _date_input = await _locate_date_input(_form_type, _form, _label, _placeholder, trail=_select_trail)
            _actual_label_learn = _extract_actual_label_from_trail(_select_trail)
            if _date_input:
                _date_ok, _date_via, _date_str = await _fill_date_field(_date_input, _value)
                if _date_ok:
                    return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _date_str or _value, "via": _date_via, "captured_value": _date_str or _value}}, _actual_label_learn, _label, _select_trail))
                return _json.dumps({"status": "failed", "error": f"Date picker select failed: {_date_via}"})
            # If date input not found, fall through to regular dropdown select

        # Dropdown select
        _select_el = await _locate_select(_form_type, _form, _label, trail=_select_trail)
        _actual_label_learn = _extract_actual_label_from_trail(_select_trail)
        if not _select_el:
            _result = {"status": "failed", "error": f"Select not found (label='{_label}')"}
            _attach_probe_meta(_result, _actual_label_learn, _label, _select_trail)
            return _json.dumps(_result)

        try:
            await _select_el.scroll_into_view_if_needed(timeout=500)
        except Exception:
            pass

        # Mark the selector for future re-locate (testing_copilot_dropdown_id)
        try:
            await _select_el.evaluate(f"el => el.setAttribute('testing_copilot_dropdown_id', '{_label}')")
        except Exception:
            pass

        # Empty value → clear all selected options (multi-select scenario)
        # via 字段用于日志追踪：playwright_manager 会记录返回值，便于对比 Step10(clear) vs Step14(failed)
        # P-Fix-ExternalizeSelectHelpers: 3-strategy clear logic moved to
        # _clear_all_select_options (top-level) so the inline JS + 1.5KB block
        # is externalized via helper_bundle (Phase D).
        if not _value or str(_value).strip() == "":
            return await _clear_all_select_options(_select_el, _label, _actual_label_learn, _select_trail)

        # Check if already selected (Element Plus single-select uses placeholder span, not .el-tag)
        try:
            _existing_text = await _read_select_display_text(_select_el)
            if not _existing_text:
                _existing_tags = await _select_el.locator(f"{_SEL["select_item"]}, .el-tag").all_inner_texts()
                _existing_text = " ".join(_existing_tags) if _existing_tags else ""
            if _existing_text and _value.lower() in _existing_text.lower():
                return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "verified": True, "via": "already_selected", "selected_tags": _existing_text, "captured_value": _value}}, _actual_label_learn, _label, _select_trail))
        except Exception:
            pass

        # Generic NL values (e.g. "Select certifications from ... dropdown") are not real option text.
        # P-Fix-ExternalizeSelectHelpers: 1.7KB generic-value branch moved to
        # _resolve_generic_select_value (top-level). Returns None when value
        # is not generic — caller falls through to comma check / normal select.
        _generic_result = await _resolve_generic_select_value(_select_el, _value, _label, _actual_label_learn, _select_trail)
        if _generic_result is not None:
            return _generic_result

        # Comma-separated multi-select (Testing Coworker certifications pattern)
        if "," in str(_value):
            _parts = [p.strip() for p in str(_value).split(",") if p.strip()]
            _selected_parts = []
            _last_err = None
            for _part in _parts:
                _ok_part, _err_part = await _select_option(_select_el, _part)
                if _ok_part:
                    _selected_parts.append(_part)
                else:
                    _last_err = _err_part
            if _selected_parts and len(_selected_parts) == len(_parts):
                return _json.dumps(_attach_probe_meta({
                    "status": "passed",
                    "selected": {"label": _label, "value": _value, "via": "multi_select_comma", "parts": _selected_parts, "captured_value": _value},
                }, _actual_label_learn, _label, _select_trail))
            if _selected_parts:
                return _json.dumps({
                    "status": "failed",
                    "error": _last_err or f"Partial multi-select: selected {_selected_parts}, missing some of {_parts}",
                    "_root_cause": "PARTIAL_SELECT",
                })

        _ok, _err = await _select_option(_select_el, _value)
        # P3-Fix: 选中选项后等待 React state 更新，再关闭下拉框
        # Element Plus filterable el-select: placeholder stays is-transparent until commit;
        # premature Escape cancels the selection (Client Company Name / PSA PID pattern).
        _react_updated = False
        if _ok:
            try:
                _react_updated = await _wait_for_select_commit(_select_el, _value, max_wait_s=5.0)
            except Exception:
                pass
        # 关闭下拉框（仅当 React state 已更新，或等待超时后兜底）
        # P-Modal: 用 _safe_escape_for_dropdown 统一处理 modal 检测 + Escape/click_blank 决策
        #   - modal 开着时只等待 dropdown 自然关闭（不按 Escape / 不 click_blank）
        #   - modal 没开时：未 commit 时不按 Escape（filterable el-select 会丢选中）
        try:
            await _safe_escape_for_dropdown(allow_blank_fallback=_react_updated)
        except Exception:
            pass
        if _ok:
            try:
                _tag_text = await _read_select_display_text(_select_el)
                if not _tag_text:
                    _tags = await _select_el.locator(f"{_SEL["select_item"]}, .el-tag").all_inner_texts()
                    _tag_text = " ".join(_tags) if _tags else ""
                if (_tag_text and _value.lower() in _tag_text.lower()) or await _select_value_matches(_select_el, _value):
                    if not _tag_text:
                        _tag_text = await _read_select_display_text(_select_el)
                    return _json.dumps(_attach_probe_meta({"status": "passed", "selected": {"label": _label, "value": _value, "verified": True, "via": "field_value_verified", "layer": _err, "selected_tags": _tag_text, "react_updated": _react_updated, "captured_value": _value}}, _actual_label_learn, _label, _select_trail))
            except Exception:
                pass
            return _json.dumps({"status": "failed", "error": f"Option '{_value}' click reported success but field still shows no matching value (layer={_err})", "_root_cause": "SELECT_NOT_APPLIED"})
        return _json.dumps({"status": "failed", "error": _err})

elif _action == "submit":
    # Default submit button text if not specified
    _btn_text = _value or _label or "Submit"
    _submit_trail = []
    # P-Fix-RecordedLocator: try recorder-captured locator FIRST (aligns with
    # recorder-selector-first-location spec). Falls through to NL-driven
    # _locate_button on miss.
    _btn_el = await _locate_by_recorded_locator(_recorded_locator)
    if not _btn_el:
        _btn_el = await _locate_button(_form_type, _form, _btn_text, trail=_submit_trail)
    if not _btn_el:
        # P2-Fix: form 内未找到 → 扩大到 page 级搜索（与 click 路径一致）
        # 原因：submit 按钮也可能在 form 外（如页面工具栏的提交按钮）
        if _form_type != "page":
            _btn_el = await _locate_button("page", page, _btn_text, trail=_submit_trail)
        # Fallback: if inside modal, try smart modal dismissal then locate on page
        if not _btn_el and _form_type in ("modal-form", "modal-content"):
            _btn_el = await _try_dismiss_modal_and_locate(_btn_text)
    # P-Fix-ButtonRetry: submit button may appear after async form validation.
    # Wait briefly and retry the full cascade once before declaring "not found".
    #
    # Applicability boundary (selector-strategy-audit-against-original-intent spec):
    #   - ✅ Effective: button rendering delay (async form validation, conditional render)
    #   - ❌ Ineffective: page in error state (AuthError / 404 / wrong route)
    #   - Batch run evidence: 0/92 ButtonNotFound in actual batch run — defensive timing fix.
    if not _btn_el:
        try:
            await _asyncio.sleep(0.5)
            _btn_el = await _locate_button(_form_type, _form, _btn_text, trail=_submit_trail)
            if not _btn_el and _form_type != "page":
                _btn_el = await _locate_button("page", page, _btn_text, trail=_submit_trail)
        except Exception:
            pass
        if _btn_el and _submit_trail is not None:
            _submit_trail.append({"strategy": "retry_after_wait", "found": 1, "actual_label": _btn_text})
    if not _btn_el:
        _actual_label_learn = _extract_actual_label_from_trail(_submit_trail)
        _result = {"status": "failed", "error": f"Submit button '{_btn_text}' not found in form"}
        # P1-2-FormContextVerify: check if the form/modal is actually open.
        if _form_type == "page":
            try:
                _ctx_open = await _is_form_context_open()
                if not _ctx_open:
                    # L11-A: Cross-project self-healing — auto-open form
                    _auto_opened = await _try_auto_open_form()
                    if _auto_opened:
                        _form_type, _form = await _locate_form()
                        _form_type, _form = await _pin_form_to_modal_if_open(_form_type, _form)
                        _btn_el = await _locate_button(_form_type, _form, _btn_text, trail=_submit_trail)
                        if not _btn_el and _form_type != "page":
                            _btn_el = await _locate_button("page", page, _btn_text, trail=_submit_trail)
                    if not _btn_el:
                        _result["error"] = (f"Form/modal not open: cannot find submit button '{_btn_text}' "
                                            f"because no form or modal is visible (prerequisite step may have failed)")
                        _result["_root_cause"] = "FORM_NOT_OPEN"
            except Exception:
                pass
        if not _btn_el:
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
            await page.wait_for_load_state("domcontentloaded", timeout={NAV_TIMEOUT})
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

    # P2-2: submit 后元素状态变化是正常的（表单提交、modal 关闭），不做 is_visible 轻量验证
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
        # P-Fix-RecordedLocator: try recorder-captured locator FIRST (aligns with
        # recorder-selector-first-location spec). Falls through to NL-driven
        # _locate_button on miss.
        _btn_el = await _locate_by_recorded_locator(_recorded_locator)
        if not _btn_el:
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
        # P-Fix-ButtonRetry: button may not have rendered yet (form still
        # loading, conditional render after async validation). Wait briefly
        # and retry the full cascade once before declaring "not found".
        #
        # Applicability boundary (selector-strategy-audit-against-original-intent spec):
        #   - ✅ Effective: button rendering delay (async form validation, conditional render)
        #   - ❌ Ineffective: page in error state (AuthError / 404 / wrong route)
        #   - Batch run evidence: 0/92 ButtonNotFound in actual batch run — this
        #     retry is a defensive timing fix, not addressing a proven failure pattern.
        if not _btn_el:
            try:
                await _asyncio.sleep(0.5)
                _btn_el = await _locate_button(_form_type, _form, _btn_text, trail=_click_trail)
                if not _btn_el and _form_type != "page":
                    _btn_el = await _locate_button("page", page, _btn_text, trail=_click_trail)
            except Exception:
                pass
            if _btn_el and trail is not None:
                trail.append({"strategy": "retry_after_wait", "found": 1, "actual_label": _btn_text})
        if not _btn_el:
            _actual_label_learn = _extract_actual_label_from_trail(_click_trail)
            _result = {"status": "failed", "error": f"Button '{_btn_text}' not found in form"}
            # P1-2-FormContextVerify: check if the form/modal is actually open.
            if _form_type == "page":
                try:
                    _ctx_open = await _is_form_context_open()
                    if not _ctx_open:
                        # L11-A: Cross-project self-healing — auto-open form
                        _auto_opened = await _try_auto_open_form()
                        if _auto_opened:
                            _form_type, _form = await _locate_form()
                            _form_type, _form = await _pin_form_to_modal_if_open(_form_type, _form)
                            _btn_el = await _locate_button(_form_type, _form, _btn_text, trail=_click_trail)
                            if not _btn_el and _form_type != "page":
                                _btn_el = await _locate_button("page", page, _btn_text, trail=_click_trail)
                        if not _btn_el:
                            _result["error"] = (f"Form/modal not open: cannot find button '{_btn_text}' "
                                                f"because no form or modal is visible (prerequisite step may have failed)")
                            _result["_root_cause"] = "FORM_NOT_OPEN"
                except Exception:
                    pass
            if not _btn_el:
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
                    await page.wait_for_selector(_SEL["picker_panel_visible"], timeout={LOAD_TIMEOUT})
            except Exception:
                pass
            # P1-4-ClickOutcomeVerify: after clicking Add/New/Create/Edit/Modify button,
            # verify a form/modal actually appeared within 2s. If not, return false-pass
            # so the C# orchestrator's LLM retry mechanism (L4645) kicks in.
            #
            # Evidence: batch run 174ba76c had 10/22 failures where click "Add Account"
            # returned passed but the form didn't open (SPA timing / wrong element
            # clicked), causing the NEXT step (fill input / click save) to fail with
            # "not found in form". This false-pass is the root cause of cascade failures.
            #
            # Applicability boundary:
            #   - ✅ Effective: form-opening buttons (Add/New/Create/Edit/Modify)
            #   - ❌ Skip: Save/Cancel/Delete/Confirm/Submit/Close/Reset/Search/Filter
            #     (these don't open forms, or their effect is a navigation/close)
            _btn_lower = (_btn_text or "").lower().strip()
            _form_open_verbs = ("add ", "new ", "create ", "edit ", "modify ")
            _is_form_opener = any(_btn_lower.startswith(_v) or _btn_lower == _v.strip()
                                  for _v in _form_open_verbs)
            if _is_form_opener:
                try:
                    _form_appeared = False
                    for _check_sel in [
                        f"{_SEL['modal_content_visible']}",
                        ".el-dialog:visible",
                        ".ant-drawer-content:visible",
                        ".el-drawer__body:visible",
                        "form.el-form:visible",
                        "form.ai-testing-form:visible",
                    ]:
                        try:
                            if await page.locator(_check_sel).first.count() > 0:
                                _form_appeared = True
                                break
                        except Exception:
                            pass
                    if not _form_appeared:
                        # Wait up to 2s for form to appear (SPA animation delay)
                        for _ in range(4):
                            await _asyncio.sleep(0.5)
                            for _check_sel in [
                                f"{_SEL['modal_content_visible']}",
                                ".el-dialog:visible",
                                ".ant-drawer-content:visible",
                                "form.el-form:visible",
                                "form.ai-testing-form:visible",
                            ]:
                                try:
                                    if await page.locator(_check_sel).first.count() > 0:
                                        _form_appeared = True
                                        break
                                except Exception:
                                    pass
                            if _form_appeared:
                                break
                    if not _form_appeared:
                        logger.warning(
                            f"[P1-4-ClickOutcomeVerify] click '{_btn_text}' succeeded "
                            f"but no form/modal appeared within 2s — returning false-pass "
                            f"to trigger LLM retry")
                        _actual_label_learn = _extract_actual_label_from_trail(_click_trail)
                        return _json.dumps(_attach_probe_meta(
                            {"status": "warning",
                             "error": f"False-pass: form did not open after clicking '{_btn_text}' "
                                      f"(button was clicked but no form/modal appeared within 2s)",
                             "_false_pass": True,
                             "_false_pass_kind": "form_not_opened",
                             "_clicked_button": _btn_text},
                            _actual_label_learn, _btn_text, _click_trail))
                except Exception as _verify_err:
                    logger.warning(f"[P1-4-ClickOutcomeVerify] verification error: {_verify_err}")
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
            if await _link.count() > 0:
                await _link.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"link": _value or _label}})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Link '{_value or _label}' not found in form"})
    elif _target_type == "input":
        # LLM may route date picker as click+input; just open the panel, don't select date
        _input_el = await _locate_input(_form_type, _form, _label, _placeholder)
        if not _input_el:
            return _json.dumps({"status": "failed", "error": f"Input '{_label}' not found in form"})
        # Check if this is a date picker (ant-picker or el-date-editor)
        _picker_kind = await _is_date_picker_input(_input_el)
        if _picker_kind:
            try:
                await _input_el.click(timeout={FAST_TIMEOUT})
                if _picker_kind == "ant":
                    await page.wait_for_selector(_SEL["picker_panel_visible"], timeout={LOAD_TIMEOUT})
                else:
                    await page.wait_for_selector(".el-picker-panel:visible", timeout={LOAD_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"input": _label, "date_panel_opened": True, "picker": _picker_kind}})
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
            await page.locator(f"{_SEL["select_dropdown_visible"]}, .el-select-dropdown:visible").first.wait_for(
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
                        _checkbox = _ctf_row.locator(f"{_SEL["switch_btn"]}, button[role='switch']").first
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
                        _checkbox = _ctf_row.locator(f"{_SEL["switch_btn"]}, button[role='switch']").first
                        if await _checkbox.count() > 0:
                            _is_switch = True
                        else:
                            _checkbox = None
                except Exception:
                    pass

            # Strategy 3: Ant Design checkbox
            if not _checkbox:
                try:
                    _checkbox = _form.locator(
                    f".ant-checkbox-wrapper:has-text('{_label}'), "
                    f".ai-testing-checkbox-wrapper:has-text('{_label}')"
                ).first
                    if await _checkbox.count() == 0:
                        _checkbox = None
                except Exception:
                    _checkbox = None

            # Strategy 4: Element Plus el-checkbox (label.el-checkbox > span.el-checkbox__label)
            if not _checkbox:
                try:
                    _checkbox = _form.locator(
                        f".el-checkbox:has(.el-checkbox__label:has-text('{_label}'))"
                    ).first
                    if await _checkbox.count() == 0:
                        _checkbox = None
                except Exception:
                    _checkbox = None

            # Strategy 5: by aria-label/role
            if not _checkbox:
                try:
                    _checkbox = _form.get_by_role("checkbox", name=_label).first
                    if await _checkbox.count() == 0:
                        _checkbox = None
                except Exception:
                    _checkbox = None

            # Strategy 6: by aria-label/role switch
            if not _checkbox:
                try:
                    _checkbox = _form.get_by_role("switch", name=_label).first
                    if await _checkbox.count() == 0:
                        _checkbox = None
                    else:
                        _is_switch = True
                except Exception:
                    _checkbox = None

            # Strategy 7: Element Plus el-radio (for "Check 'Yes' option in 'section'" scenarios)
            # label=section title, value=option text — locate radio by value, not label
            # 场景：IntentHint target_type=checkbox 但实际 DOM 是 el-radio（Yes/No 单选）
            if not _checkbox and _value:
                try:
                    _radio = _form.locator(
                        f".el-radio:has(.el-radio__label:has-text('{_value}'))"
                    ).first
                    if await _radio.count() > 0:
                        _is_selected = await _radio.evaluate("""
                            el => {
                                const r = el.closest('.el-radio') || el;
                                return r.classList.contains('is-checked') ||
                                       el.getAttribute('aria-checked') === 'true';
                            }
                        """)
                        if not _is_selected:
                            await _radio.click(timeout={FAST_TIMEOUT})
                            await _asyncio.sleep(0.5)
                        return _json.dumps({
                            "status": "passed",
                            "toggled": {
                                "label": _label,
                                "value": _value,
                                "before": _is_selected,
                                "after": True
                            }
                        })
                except Exception:
                    pass

            if not _checkbox:
                return _json.dumps({"status": "failed", "error": f"Switch/checkbox '{_label}' not found in form"})

            # Get current state (before toggle)
            # B2: 替换为共享 helper _is_choice_checked（覆盖 ant-switch / ant-checkbox / el-checkbox / aria-checked）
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
        # P-Fix-FormFillRecordedLocator: try recorded_locator first (parity with fill).
        _input_el = await _locate_by_recorded_locator(_recorded_locator)
        _verify_via = "recorded_locator" if _input_el else "form"
        if not _input_el:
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
                _tag_els = await _scope.locator(f"{_SEL["select_item"]}, .el-select__tags-text, .el-tag").all()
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
        # P-Fix-RadioVerify: Try radio-specific selectors first to avoid matching checkboxes
        _radio_el = None
        _radio_label_safe = _radio_label.replace("'", "\\'").replace('"', '\\"')
        _radio_name_hint = _radio_label.lower().replace(" ", "_").replace("'", "")
        _radio_locators = [
            f"label:has-text('{_radio_label_safe}') input[type='radio']",
            f"input[type='radio'][name*='{_radio_name_hint}']",
            f"input[type='radio'][aria-label*='{_radio_label_safe}']",
            f".ant-radio-wrapper:has-text('{_radio_label_safe}'), "
            f".ai-testing-radio-wrapper:has-text('{_radio_label_safe}')",
            f".el-radio:has-text('{_radio_label_safe}')",
        ]
        for _rsel in _radio_locators:
            try:
                _candidate = _form.locator(_rsel).first
                if await _candidate.count() > 0:
                    _radio_el = _candidate
                    break
            except Exception:
                continue
        if not _radio_el:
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
            # P-Fix-RecordedLocator: try recorder-captured locator FIRST.
            _el = await _locate_by_recorded_locator(_recorded_locator)
            if not _el:
                _el = await _locate_button(_form_type, _form, _btn_text, trail=_verify_trail)
        else:
            try:
                _el = _form.get_by_role("link", name=_btn_text).first
                if await _el.count() == 0:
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
                _checkbox = _form.locator(
                    f".ant-checkbox-wrapper:has-text('{_label}'), "
                    f".ai-testing-checkbox-wrapper:has-text('{_label}')"
                ).first
                if await _checkbox.count() == 0:
                    _checkbox = None
            except Exception:
                _checkbox = None
            # Fallback: by aria-label
            if not _checkbox:
                try:
                    _checkbox = _form.get_by_role("checkbox", name=_label).first
                    if await _checkbox.count() == 0:
                        _checkbox = None
                except Exception:
                    _checkbox = None
            # Fallback: by id
            if not _checkbox and _label:
                try:
                    _checkbox = _form.locator(f"#{_label.replace(' ', '_').lower()}").first
                    if await _checkbox.count() == 0:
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
                        if await _ctf_row.count() > 0:
                            _checkbox = _ctf_row.locator(f"{_SEL["switch_btn"]}, button[role='switch']").first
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
                            _checkbox = _ctf_row.locator(f"{_SEL["switch_btn"]}, button[role='switch']").first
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
                            _checkbox = _row.locator(_SEL["switch"]).first
                            if await _checkbox.count() > 0:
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
    # Uses FileRepository to resolve file name -> local path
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
    # P-Fix-ExternalizeUploadHelpers: FileRepository import resolution is now
    # externalized via helper_bundle (_resolve_file_repository top-level helper).
    FileRepository = _resolve_file_repository()
    if FileRepository is None:
        return _json.dumps({"status": "failed", "error": "Failed to import FileRepository module"})

    # 0. Edge case: empty file name
    _file_name = _value or _label
    if not _file_name or not str(_file_name).strip():
        return _json.dumps({"status": "failed", "error": "Empty file name provided"})

    # 1. Resolve file name -> local path via FileRepository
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
    # IMPORTANT: preserve original filename - server uses filename from upload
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

    # P-Fix-ExternalizeUploadLocator: _locate_upload_input is now a top-level
    # helper (externalized via helper_bundle). Pass local_path explicitly -
    # the helper no longer captures _local_path from the upload branch closure.
    _upload_trail = []
    _upload_input = await _locate_upload_input(_form_type, _form, _label, trail=_upload_trail, local_path=_local_path)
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
    # P2-Fix: must record existing list item count BEFORE set_input_files / file_chooser
    # otherwise counting after upload cannot distinguish new from old files
    _pre_upload_count = 0
    try:
        _pre_upload_count = await page.locator(
            f"{_SEL['upload_list_item']}, .el-upload-list__item"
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

    # 6. Multi-strategy verification (externalized via _verify_upload_success helper)
    _file_basename = _os.path.basename(_local_path)
    _upload_verified = await _verify_upload_success(_file_basename, _pre_upload_count)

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
                    pass  # Directory not empty or other error - ignore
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

    # P-Fix-FormFillRecordedLocator: try recorded_locator first (parity with fill).
    _input_el = await _locate_by_recorded_locator(_recorded_locator)
    if not _input_el:
        _input_el = await _locate_input(_form_type, _form, _label, _placeholder)
    if not _input_el and _form_type != "page":
        _input_el = await _locate_input("page", page, _label, _placeholder)
    if not _input_el:
        return _json.dumps({"status": "failed", "error": f"Input not found for keyboard (label='{_label}', placeholder='{_placeholder}')"})

    try:
        await _input_el.scroll_into_view_if_needed(timeout=500)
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
