import json as _json
import asyncio as _asyncio
import re as _re
from loguru import logger as _logger
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
# P1 Fast-path: semantic snapshot (from testing_coworker.yaml/.gen.yaml, injected by Testing CoworkerModalExecutor)
# Keys (per testing_coworker.gen.yaml): modal.container (if defined) — falls back to 5-selector cascade
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "button")
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "modal")
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_title = _semantic.get("title", "")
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
# P-Fix-DiagGlobalSync: share the per-step _diag dict with externalized helpers
# (same injection pattern as P-Fix-CandidateLabelsScope above). Externalized
# helpers (_locate_modal etc.) have __globals__ = helper-bundle ns, which has
# no _diag. Without sync, their _diag writes land in a throwaway dict and the
# action blocks below KeyError on _diag["modal_type"] (click/submit read it).
# With sync, helper diagnostics flow back into the returned JSON diag.
# NOTE: same accepted tradeoff as _candidate_labels — ns is shared per-project;
# concurrent same-project cases may interleave diagnostics (non-functional).
try:
    for _fn_name_fix, _fn_val_fix in list(globals().items()):
        if _fn_name_fix.startswith("_") and callable(_fn_val_fix) and hasattr(_fn_val_fix, "__globals__"):
            _fn_val_fix.__globals__["_diag"] = _diag
except Exception:
    pass

# P-Fix-PrefixCls (v2): derive Ant Design CSS prefix from semantic_snapshot.
# snapshot_builder scans antdConfig.ts prefixCls at harness time and writes
# table.container (e.g., ".ai-testing-table"). This is a STATIC fact — no
# runtime DOM probe (see harness-architecture.md §11 anti-pattern catalog).
_CSS_PREFIX = _css_prefix_from_snapshot(_semantic_snapshot)
logger.info(f"[CSS-Prefix] From snapshot: {_CSS_PREFIX}")

# P3-PhaseC1: Read all selectors from semantic_snapshot (harness pre-computed).
_SEL = _resolve_selectors(_semantic_snapshot)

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
        if original_label in _candidate_labels:
            return original_label
        for _cand in _candidate_labels:
            if not _cand or "'" in _cand:
                continue
            try:
                _sel = probe_selector_template.replace("{label}", _cand)
                if await root.locator(_sel).count() > 0:
                    return _cand
            except Exception:
                continue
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


# ============================================================
# Helper: 等待内容就绪
# ============================================================
# OVERRIDDEN (P3-Cluster6 v8): testing_coworker modal uses shorter skeleton-wait (no collapse polling) for Ant Design modal; differs from shared canonical (domcontentloaded + skeleton + collapse polling) and centrifuge_pricing (networkidle for React API-driven render)
async def _wait_for_content_ready(target_text=None):
    # P-Speed: use domcontentloaded (fast) instead of networkidle (10s空等)
    try:
        await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
    except Exception:
        pass
    for _skel_sel in [".el-skeleton", _SEL["skeleton"], ".skeleton-box", "[class*='skeleton']"]:
        try:
            _skel = page.locator(_skel_sel)
            if await _skel.first.count() > 0:
                await _skel.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
    if target_text:
        try:
            await page.get_by_text(target_text, exact=False).first.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            pass


# ============================================================
# Helper: 定位 modal 容器
# ============================================================
# OVERRIDDEN (P1-Cluster5 v8): Behavioral difference — testing_coworker adds semantic_snapshot
# fast-path (modal.container from testing_coworker.gen.yaml) before falling back to the
# 5-selector cascade. Shared version has only the cascade.
async def _locate_modal(modal_title=None):
    """定位当前可见的 modal 容器。

    Ant Design / Element UI / Antd-Modal 三类覆盖：
    - .ant-modal:visible (Ant Design v4+)
    - .el-dialog:visible (Element UI)
    - .ant-modal-confirm:visible (Ant Design Confirm)
    - [role='dialog']:visible (WAI-ARIA)

    参数：
        modal_title: 可选，按标题筛选 modal

    返回：
        locator 或 None
    """
    # P-Fix-DiagGlobal (project override): safe-access _diag — the script defines
    # _diag in its exec namespace (loc), but this helper's __globals__ is the
    # helper-bundle namespace (ns) which does NOT carry _diag. The bare
    # _diag[...] writes below raised NameError, swallowed by the selector
    # loop's `except Exception: continue` → the modal WAS matched (e.g.
    # .ai-testing-modal:visible, count=1) but the locator was never returned
    # → "No visible modal found for fill".
    # Evidence: A3 case 1013725493859586048 Step5 (run 2026-08-31 10:24):
    # audit-dom 700ms later showed ai-testing-modal-body/content/footer with
    # Cancel/Save buttons — modal open, locator discarded.
    # Mirrors the shared_ui_helpers.py.tpl P-Fix-DiagGlobal fix.
    _diag = globals().get("_diag", {})
    # P1 Fast-path: use semantic_snapshot's modal.container if defined
    # (testing_coworker.gen.yaml currently has no modal.container — fast-path skipped, falls through to cascade)
    _snap_modal = (_semantic_snapshot.get("modal") or {}).get("container")
    if _snap_modal:
        try:
            _m = page.locator(_snap_modal).first
            if await _m.count() > 0:
                if modal_title:
                    _t = _m.locator(f":has-text('{modal_title}')").first
                    if await _t.count() > 0:
                        return _m
                return _m
        except Exception:
            pass
    # P-Fix-LocateModalCssPrefix (project override): this project uses
    # prefixCls='ai-testing', so the static _SEL["modal_wrap"] (.ant-modal-wrap)
    # matched 0 elements even when the modal WAS open → "No visible modal
    # found for fill". Build selectors from _CSS_PREFIX (injected by
    # helper_bundle; also set at template top via _css_prefix_from_snapshot)
    # and fall back to .ant-. Mirrors the shared_ui_helpers.py.tpl fix.
    # Evidence: A3 case TestCaseId=1013725493859586048 Step5 "Fill 'Intent Name'".
    _pfx = globals().get("_CSS_PREFIX", ".ant-")
    if not _pfx.endswith("-"):
        _pfx = "." + _pfx + "-" if _pfx else ".ant-"
    _selectors = [
        _pfx + "modal-wrap:visible",
        _pfx + "modal:visible",
        ".el-dialog:visible",
        _pfx + "modal-confirm:visible",
        "[role='dialog']:visible",
        ".el-message-box:visible",
    ]
    _selector_names = [
        "modal-wrap",
        "modal",
        "el-dialog",
        "modal-confirm",
        "role-dialog",
        "el-message-box",
    ]
    for _idx, _sel in enumerate(_selectors):
        try:
            _modal = page.locator(_sel)
            _count = await _modal.count()
            if _count == 0:
                continue
            # 优先选标题匹配的 modal
            if modal_title:
                _modal_with_title = _modal.filter(has_text=modal_title)
                if await _modal_with_title.count() > 0:
                    _diag["modal_found"] = True
                    _diag["modal_selector"] = _sel
                    _diag["modal_type"] = _selector_names[_idx]
                    return _modal_with_title.first
            # 无标题要求 → 取第一个
            _diag["modal_found"] = True
            _diag["modal_selector"] = _sel
            _diag["modal_type"] = _selector_names[_idx]
            return _modal.first
        except Exception:
            continue
    return None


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
        await el.scroll_into_view_if_needed(timeout=500)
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
        return json.dumps({
            "status": "failed",
            "error": f"No visible modal found for click (target_text='{_target_text}')",
            "diag": _diag,
            "exploration_trail": [{"strategy": "locate_modal", "found": 0, "actual_label": None}]
        })

    # 记录 before tags
    _diag["before_action_tags"] = await _collect_modal_tags(_modal)

    # P3-Phase3 (intent-hint-dna-reference-mandate): loop-match candidate_labels
    # before strict single-button_text matching. Best-effort no-op on miss.
    if _candidate_labels and _target_text:
        try:
            _target_text = await _resolve_label_from_candidates(
                _modal, _target_text,
                ".ant-btn:has-text('{label}'), .ai-testing-btn:has-text('{label}'), .el-button:has-text('{label}')",
            )
        except Exception:
            pass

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
    # P3-Phase3: loop-match candidate_labels before strict matching (best-effort).
    if _candidate_labels and _target_text:
        try:
            _target_text = await _resolve_label_from_candidates(
                _modal, _target_text,
                ".ant-btn:has-text('{label}'), .ai-testing-btn:has-text('{label}'), .el-button:has-text('{label}')",
            )
        except Exception:
            pass
    _btn = await _locate_modal_button(_modal, _target_text or "Confirm" or "OK" or "Submit")
    if _btn is None:
        # 尝试 primary class
        try:
            _primary = _modal.locator(f"{_SEL["button_primary"]}, .el-button--primary").first
            if await _primary.count() > 0:
                _btn = _primary
                _diag["button_found"] = True
                _diag["button_selector"] = _SEL["button_primary"] + " / .el-button--primary"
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
        _item = _modal.locator(_SEL["form_item"], has_text=_target_text).first
        if await _item.count() == 0:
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
    for _close_sel in [_SEL["modal_close"], ".el-dialog__close", _SEL["modal_close_icon"], "button[aria-label='Close']"]:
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
        for _sel in [_SEL["modal_wrap"], _SEL["modal_confirm"]]:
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
# Fallback: unsupported action
# ============================================================
else:
    return json.dumps({
        "status": "failed",
        "error": f"Unsupported action '{_action}' in modal context. Supported: click, submit, verify, fill, close, wait.",
        "diag": _diag
    })
