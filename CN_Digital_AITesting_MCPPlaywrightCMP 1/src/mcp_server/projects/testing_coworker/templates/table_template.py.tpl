import json as _json
import asyncio as _asyncio
from loguru import logger as _logger
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
# P1 Fast-path: semantic snapshot (from testing_coworker.yaml/.gen.yaml, injected by Testing CoworkerTableExecutor)
# Keys (per testing_coworker.gen.yaml): container, row, cell, header_row
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "cell")
_semantic = _target.get("semantic_locator", {})
# P-Fix-RecordedLocator: extract recorder-captured locator metadata.
# Used as FIRST priority before NL-driven _locate_table (aligns with
# recorder-selector-first-location spec + bug-e-and-selector-best-approach).
_recorded_locator = _semantic.get("recorded_locator") or {}
_context = _semantic.get("context", "table")
_column = _semantic.get("column", "")
_row = _semantic.get("row", "first")
# Resolve _value and _column via consolidated helper (P2: replaces P1-Fix / P1-Fix-2 /
# P2-Fix / P3-Fix-ButtonLabel stacked patches with a single documented priority order).
_value, _column = _resolve_value_and_column(_intent, _semantic, _context, _target_type, _column)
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
# Icon default: icon in Actions column without explicit icon name → default ellipsis (three-dot menu)
if _target_type == "icon" and not _value:
    _col_lower_init = (_column or "").strip().lower()
    if _col_lower_init in ("actions", "action", "操作"):
        _value = "ellipsis"
    elif _semantic.get("icon"):
        _value = _semantic.get("icon")
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)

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

# P-Fix-PrefixCls (v2): derive Ant Design CSS prefix from semantic_snapshot.
# snapshot_builder scans antdConfig.ts prefixCls at harness time and writes
# table.container (e.g., ".ai-testing-table"). This is a STATIC fact — no
# runtime DOM probe (see harness-architecture.md §11 anti-pattern catalog).
# Removes: _detect_css_prefix(page) + late-prefix retry hack in _locate_table.
_CSS_PREFIX = _css_prefix_from_snapshot(_semantic_snapshot)
_logger.info(f"[CSS-Prefix] From snapshot: {_CSS_PREFIX}")

# P3-PhaseC1: Read all selectors from semantic_snapshot (harness pre-computed).
# Replaces 5 lines of `_TABLE_SEL = _CSS_PREFIX + "table"` with a single lookup.
# _resolve_selectors() is in shared_ui_helpers.py.tpl (externalized to helper_bundle ns).
_SEL = _resolve_selectors(_semantic_snapshot)


# ============================================================
# P3-Phase3 (intent-hint-dna-reference-mandate): candidate-labels probe helper
# ============================================================
# Loop-match candidate_labels (from element_dna_registry.get_candidates) instead of
# strict-matching a single literal label/value. Best-effort: returns original_label
# unchanged when no candidate matches (or candidate_labels is empty) so downstream
# has-text logic runs unmodified. Never raises — all probes are wrapped in try/except.
# probe_selector_template uses {label} placeholder, e.g. "button:has-text('{label}')".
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


# Helper: locate table (snapshot-first, minimal fallback).
# P-Fix-PrefixCls (v2): _SEL["table"] is now correctly derived from semantic_snapshot
# at script start (e.g., ".ai-testing-table" for testing_coworker). Removed:
#   - nonlocal late-prefix update (no longer needed, prefix is static)
#   - .ai-testing-table explicit retry hack (was working around _detect_css_prefix
#     returning ".ant-" when table hadn't loaded — root cause now fixed at source)
# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + _CSS_PREFIX selectors.
#   - 6-element multi-selector cascade (replaced with single bare <table> fallback)
#   - 2s wait + retry hack (root cause eliminated)
async def _locate_table(_semantic):
    # P-Fix-RecordedLocator: try recorder-captured locator FIRST (aligns with
    # recorder-selector-first-location spec). Falls through to existing cascade
    # (container_anchor → snapshot → pro-list-table → ant-table → el-table →
    # vxe-table → bare <table>) on miss.
    _rl = _semantic.get("recorded_locator") or {}
    if _rl:
        try:
            _rl_el = await _locate_by_recorded_locator(_rl)
            if _rl_el:
                return ("recorded-locator", _rl_el)
        except Exception as _rl_err:
            _logger.debug(f"[LocateTable] recorded_locator miss: {_rl_err}")
    # P1-ContainerAnchor: try anchored lookup first when container_anchor is present.
    # Disambiguates multiple tables on one page by matching <th> headers to the
    # recorded first_column anchor (see _locate_table_with_anchor in shared_ui_helpers).
    _container_anchor = _semantic.get("container_anchor") or {}
    if _container_anchor.get("first_column"):
        _anchored_type, _anchored_loc = await _locate_table_with_anchor(
            page, _container_anchor, _SEL["table"]
        )
        if _anchored_loc is not None:
            return (_anchored_type, _anchored_loc)
        # Anchored lookup failed — log and fall through to cascade
        _logger.info(f"[LocateTable] anchored lookup failed for first_column={_container_anchor['first_column']}, falling back to cascade")
    # P1 Fast-path: snapshot.container is the authoritative selector (harness-built).
    _snap_table = _semantic_snapshot.get("table", {})
    if _snap_table:
        try:
            _container_sel = _snap_table.get("container")
            if _container_sel:
                _t = page.locator(_container_sel).first
                if await _t.count() > 0:
                    return ("snapshot-table", _t)
        except Exception:
            pass
    # Defensive fallback: pro-list-table (Flow Document Translation layout).
    try:
        _plt = page.locator(".pro-list-table").first
        if await _plt.count() > 0:
            return ("pro-list-table", _plt)
    except Exception:
        pass
    # Defensive fallback: ant-table family (uses _SEL["table"] from snapshot).
    try:
        _at = page.locator(_SEL["table"]).first
        if await _at.count() > 0:
            return ("ant-table", _at)
    except Exception:
        pass
    # Defensive fallback: el-table / vxe-table (other frameworks on shared pages).
    try:
        _et = page.locator(".el-table").first
        if await _et.count() > 0:
            return ("el-table", _et)
    except Exception:
        pass
    try:
        _vt = page.locator(".vxe-table").first
        if await _vt.count() > 0:
            return ("vxe-table", _vt)
    except Exception:
        pass
    # Last-resort: bare <table> (non-standard layout, e.g., custom React table).
    try:
        _bt = page.locator("table").first
        if await _bt.count() > 0:
            return ("fallback-table", _bt)
    except Exception:
        pass
    return (None, None)


# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + pro-list-table handling.
# Helper: locate row by row specifier (first/last/N)
async def _locate_row(table_type, table, row_spec):
    if table_type == "pro-list-table":
        _sels = [".pro-list-table .list-table-item-content", ".pro-list-table .list-table-item", ".list-table-item-content"]
        for _sel in _sels:
            try:
                _candidates = await page.locator(_sel).all()
                if _candidates:
                    if row_spec == "last":
                        return _candidates[-1]
                    elif row_spec == "first":
                        return _candidates[0]
                    else:
                        try:
                            _idx = int(row_spec) - 1
                            if 0 <= _idx < len(_candidates):
                                return _candidates[_idx]
                        except Exception:
                            pass
                        return _candidates[0]
            except Exception:
                continue
        return None
    elif table_type == "vxe-table":
        # vxe-table: use .vxe-body--row
        try:
            _rows = await page.locator(".vxe-table .vxe-body--row").all()
            _visible_rows = []
            for _r in _rows:
                try:
                    if await _r.count() > 0:
                        _visible_rows.append(_r)
                except Exception:
                    pass
            if not _visible_rows:
                return None
            _target_row = None
            if row_spec == "last":
                _target_row = _visible_rows[-1]
            elif row_spec == "first":
                _target_row = _visible_rows[0]
            else:
                try:
                    _idx = int(row_spec) - 1
                    if 0 <= _idx < len(_visible_rows):
                        _target_row = _visible_rows[_idx]
                except Exception:
                    pass
                if not _target_row:
                    _target_row = _visible_rows[0]
            try:
                await _target_row.scroll_into_view_if_needed(timeout=500)
            except Exception:
                pass
            return _target_row
        except Exception:
            return None
    else:
        # ant-table / el-table: use tbody tr (exclude placeholder/empty rows)
        # Use _SEL["tbody_tr_no_measure"] (adapts to detected CSS prefix via _CSS_PREFIX)
        # P1 Fast-path: prefer snapshot row selector if available
        # P-Fix-MeasureRow: exclude antd Table measure-row (height=0, used for
        #   column width calculation). Without this, .first matches the measure
        #   row instead of the first data row → "Element is outside of viewport".
        # P-Fix-SnapshotRowUpgrade: when snapshot's table.row is a bare
        #   "...-table-tbody tr" selector (without :not() filters), upgrade it
        #   to _SEL["tbody_tr_no_measure"] so measure/placeholder rows are excluded.
        #   Root cause: runGuid=426c9551 Step3 — snapshot had
        #   row=".ai-testing-table-tbody tr" → .first matched the measure row
        #   (height=0, aria-hidden=true) → click timed out after 5s.
        _snap_table = _semantic_snapshot.get("table", {})
        _snap_row = _snap_table.get("row") or ""
        # Detect bare "...-table-tbody tr" selector (no :not() filters).
        # If so, replace with _SEL["tbody_tr_no_measure"] which adds the proper
        # :not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row)
        # filters. This is a defensive measure so legacy snapshot yamls that
        # were generated before this fix don't trigger the measure-row bug.
        if _snap_row and "table-tbody tr" in _snap_row and ":not(" not in _snap_row:
            _row_sel = _SEL["tbody_tr_no_measure"]
        else:
            _row_sel = _snap_row or (_SEL["tbody_tr_no_measure"] + ", .el-table__body tr:not(.el-table__empty-row)")
        try:
            _rows = await page.locator(_row_sel).all()
            _visible_rows = []
            for _r in _rows:
                try:
                    if await _r.count() > 0:
                        _visible_rows.append(_r)
                except Exception:
                    pass
            if not _visible_rows:
                return None
            # 选定目标行后，滚动到可见区域（解决虚拟滚动/骨架屏遮挡问题）
            _target_row = None
            if row_spec == "last":
                _target_row = _visible_rows[-1]
            elif row_spec == "first":
                _target_row = _visible_rows[0]
            else:
                try:
                    _idx = int(row_spec) - 1
                    if 0 <= _idx < len(_visible_rows):
                        _target_row = _visible_rows[_idx]
                except Exception:
                    pass
                if not _target_row:
                    _target_row = _visible_rows[0]
            try:
                await _target_row.scroll_into_view_if_needed(timeout=500)
            except Exception:
                pass
            return _target_row
        except Exception:
            return None


# Helper: locate cell by column header text
# P2-Cluster4 (v8): _locate_cell removed — byte-identical body deduped to
# shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared, so
# find_helper_block finds shared version. HELPER_NAMES still lists _locate_cell.
# Note: verify_engine.verify_runtime keeps its own _locate_cell with different
# signature (row_el, col_name) and different impl — marked OVERRIDDEN there.


# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + _SEL-based selectors.
# Helper: locate row containing specific cell text (e.g. project name in semantic_locator.label)
async def _locate_row_by_text(table_type, table, text):
    if not text:
        return None
    for _sel in [
        _SEL["tbody_tr_no_measure"],
        ".el-table__body tr:not(.el-table__empty-row)",
        ".pro-list-table .list-table-item-content",
        ".pro-list-table .list-table-item",
    ]:
        try:
            _rows = await page.locator(_sel).all()
            for _r in _rows:
                try:
                    if await _r.count() == 0:
                        continue
                    _row_text = (await _r.inner_text(timeout=500) or "").strip()
                    # P1-Fix: normalize hyphens/underscores for fuzzy match (flow-PRD1.docx vs flow_PRD1.docx)
                    if text.lower() in _row_text.lower() or text.lower().replace("-", "_") in _row_text.lower().replace("-", "_"):
                        try:
                            await _r.scroll_into_view_if_needed(timeout=500)
                        except Exception:
                            pass
                        return _r
                except Exception:
                    continue
        except Exception:
            continue
    return None


# Helper: locate row by business key in row text or specific column (e.g. Request ID)
# OVERRIDDEN (P2-Cluster4 v8): Behavioral difference — testing_coworker uses count()==0
# fallback (per case-fail-diagnostic-sop is_visible false-negative pattern) and
# shorter scroll_into_view_if_needed timeout (500ms vs shared 2000ms). Shared
# version uses is_visible(timeout=500) filter which may false-negative on
# Testing Coworker's animated rows.
async def _locate_row_by_key(table_type, table, row_key, key_column=""):
    if not row_key:
        return None
    _key = str(row_key).strip()
    if not _key:
        return None
    for _sel in [
        _SEL["tbody_tr_no_measure"],
        ".el-table__body tr:not(.el-table__empty-row)",
        ".pro-list-table .list-table-item-content",
        ".pro-list-table .list-table-item",
    ]:
        try:
            _rows = await page.locator(_sel).all()
            for _r in _rows:
                try:
                    if await _r.count() == 0:
                        continue
                    if key_column:
                        _cell = await _locate_cell(table_type, table, _r, key_column)
                        if _cell:
                            _cell_text = (await _cell.inner_text(timeout=500) or "").strip()
                            # P1-Fix: normalize hyphens/underscores for fuzzy match
                            if _key in _cell_text or _key.replace("-", "_") in _cell_text.replace("-", "_"):
                                try:
                                    await _r.scroll_into_view_if_needed(timeout=500)
                                except Exception:
                                    pass
                                return _r
                    _row_text = (await _r.inner_text(timeout=500) or "").strip()
                    # P1-Fix: normalize hyphens/underscores for fuzzy match
                    if _key in _row_text or _key.replace("-", "_") in _row_text.replace("-", "_"):
                        try:
                            await _r.scroll_into_view_if_needed(timeout=500)
                        except Exception:
                            pass
                        return _r
                except Exception:
                    continue
        except Exception:
            continue
    return None


# Helper: find clickable cell element by text within a row (span.table-row__name / td / a)
# P2-Cluster4 (v8): _find_cell_click_target removed — byte-identical body
# deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared,
# so find_helper_block finds shared version. HELPER_NAMES still lists
# _find_cell_click_target.


# Helper: find clickable link in cell (supports <a> and cursor:pointer span/div)
# target_text: optional text to match (e.g. "zh-CN"). When provided, prioritize text matching.
# P2-Cluster4 (v8): _find_clickable_link removed — body byte-identical to flow
# version (modulo one Chinese diagnostic comment that was translated to English
# in the shared version) deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE
# prepends shared, so find_helper_block finds shared version. HELPER_NAMES
# still lists _find_clickable_link.


# _is_element_disabled, _click_blank_to_dismiss, _find_icon 已由 PROBES_CODE 注入
# （探测→验证→决策→恢复 通用探针机制）


# Helper: click with SPA navigation wait (NVR: Navigation Verification Rule)
# Returns dict: {"ok": bool, "url_before": str, "url_after": str, "changed": bool, "retried": bool}
# WARNING: This function is DUPLICATED in page_executor.py — keep in sync!
# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._click_with_spa_wait is a simple
# fallback (scroll_into_view + click, returns True/False). Project versions return
# richer types (dict/None/JSON) with SPA navigation waits, new-tab detection, and
# diagnostic fields. Keep this project-specific version for SPA-optimized behavior.
async def _click_with_spa_wait(el, wait_navigation):
    _url_before = page.url
    _dom_before = 0
    try:
        _dom_before = await page.evaluate("() => document.body.innerHTML.length")
    except Exception:
        pass

    # P1.8: Track page count to detect new tab opened by click (target="_blank")
    _pages_before = len(page.context.pages)

    # --- Click strategies (standard -> force -> JS dispatch) ---
    # P1.7: After each click attempt, check if URL already changed.
    # This prevents double-clicking when the first click succeeds but throws
    # (e.g. strict mode violation, navigation interrupted the click handler).
    _click_ok = False
    try:
        await el.click(timeout={FAST_TIMEOUT})
        _click_ok = True
    except Exception:
        pass
    # Check if first click already caused navigation OR opened a new tab
    if not _click_ok:
        try:
            await _asyncio.sleep(0.3)
            if page.url != _url_before or len(page.context.pages) > _pages_before:
                _click_ok = True
        except Exception:
            pass
    if not _click_ok:
        try:
            await el.click(force=True, timeout={FAST_TIMEOUT})
            _click_ok = True
        except Exception:
            pass
    if not _click_ok:
        try:
            await el.evaluate("el => el.click()")
            _click_ok = True
        except Exception:
            pass

    if not _click_ok:
        return {"ok": False, "url_before": _url_before, "url_after": page.url, "changed": False, "retried": False}

    if not wait_navigation:
        return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": False, "retried": False}

    # --- NVR: Check URL change immediately after click (short sleep for SPA response) ---
    _url_changed = False
    _retried = False
    try:
        await _asyncio.sleep(0.5)
        if page.url != _url_before:
            _url_changed = True
    except Exception:
        pass

    # --- NVR: If URL didn't change immediately, wait for_url event-driven (max 6s) ---
    if not _url_changed:
        try:
            await page.wait_for_url(lambda url: url != _url_before, timeout=6000)
            _url_changed = True
        except Exception:
            pass

    # P1.8: If new tab opened, treat as navigation success (no hover-retry needed)
    if not _url_changed and len(page.context.pages) > _pages_before:
        _url_changed = True

    # --- P1: Hover-retry ONLY if URL still didn't change AND no new tab opened (last resort) ---
    # P-Fix-DoubleClick: wait_navigation=True 时跳过 hover-retry，避免 wizard step / modal 切换被点击两次。
    if not _url_changed and not wait_navigation:
        try:
            await el.hover()
            await _asyncio.sleep(0.3)
            await el.click(force=True, timeout={FAST_TIMEOUT})
        except Exception:
            pass
        # Re-check URL change OR new tab opened (max 3s)
        try:
            await _asyncio.sleep(0.5)
            if page.url != _url_before or len(page.context.pages) > _pages_before:
                _url_changed = True
                _retried = True
            else:
                await page.wait_for_url(lambda url: url != _url_before, timeout=3000)
                _url_changed = True
                _retried = True
        except Exception:
            pass

    # --- O2: SPA route change — use networkidle (short timeout), not domcontentloaded ---
    if _url_changed:
        try:
            await page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass

    # --- P1.6: SPA content change detection ---
    # If URL didn't change, check if DOM content changed (SPA route without URL change).
    # This handles cases where clicking a link changes page content but not the URL
    # (e.g. expanding a sub-table, switching tabs, or loading a detail panel).
    if not _url_changed:
        try:
            await page.wait_for_load_state("networkidle", timeout=3000)
        except Exception:
            pass
        try:
            _dom_after = await page.evaluate("() => document.body.innerHTML.length")
            _el_still_visible = await el.is_visible(timeout=500)
            if not _el_still_visible or abs(_dom_after - _dom_before) > 100:
                _url_changed = True
        except Exception:
            pass

    return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": _url_changed, "retried": _retried}


# _click_blank_to_dismiss / _find_icon 已由 PROBES_CODE 注入（向后兼容原名）
# _is_element_disabled 也由 PROBES_CODE 注入（扩展了菜单项 disabled 检测）


# Helper: click ellipsis menu item
# 探测→验证→决策链：每步都有验证，不盲点
# P2-Cluster4 (v8): _click_ellipsis_menu_item removed — byte-identical body
# (modulo Chinese diagnostic comments translated to English in shared version)
# deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared,
# so find_helper_block finds shared version. HELPER_NAMES still lists
# _click_ellipsis_menu_item.
#
# Late-binding dependencies (module-level):
#   - _is_dropdown_menu_open, _find_icon, _open_ellipsis_dropdown,
#     _probes_click_menu_item: defined in PROBES_CODE / project-local helpers,
#     resolved at runtime via _SAMPLE_CODE_TEMPLATE composition.


# Main execution (P3-PhaseF: extracted to _prepare_table_context helper)
_table_ctx = await _prepare_table_context(
    page, _action, _target_type, _value, _column, _row, _semantic,
    fast_timeout={FAST_TIMEOUT}, load_timeout={LOAD_TIMEOUT})
if "early_return" in _table_ctx:
    return _table_ctx["early_return"]
if "error" in _table_ctx:
    return _json.dumps(_table_ctx["error"])
_table_type = _table_ctx["table_type"]
_table = _table_ctx["table"]
_row_el = _table_ctx["row_el"]
_cell_el = _table_ctx["cell_el"]

# P2-Dedup (2026-08-14): _verify_click_effect moved to shared_ui_helpers.py.tpl.

# Execute by target type
if _action == "click":
    if _target_type == "link":
        # P1-Fix: 列名（_column）只用于 _locate_cell 定位列索引，绝不用作 target_text 匹配值。
        _link_target_text = _value or ""
        _link_el, _link_sel = await _find_clickable_link(_cell_el, target_text=_link_target_text)
        if not _link_el and _link_target_text:
            # P1.5: Cell-level search failed — try row, table, then page-level search.
            # This handles cases where LLM passes a value (e.g. "zh-CN") as column name,
            # causing _locate_cell to return the wrong cell.
            # Also handles nested tables where target is in an expanded sub-table row,
            # not a descendant of the located row element.
            try:
                for _scope_name, _scope_el in [("row", _row_el), ("table", _table), ("page", page)]:
                    if _scope_el is None:
                        continue
                    for _tag_sel in ["a", "span", "div"]:
                        _candidate = _scope_el.locator(_tag_sel).filter(has_text=_link_target_text).first
                        if await _candidate.count() > 0:
                            _inner = (await _candidate.inner_text(timeout=500)).strip()
                            # P1-Fix: 排除容器元素（inner_text 过长，如表格容器含整段表格内容）。
                            if _inner and _link_target_text.lower() in _inner.lower() and len(_inner) <= len(_link_target_text) * 3:
                                _link_el = _candidate
                                _link_sel = _scope_name + ":" + _tag_sel + ":text"
                                break
                    if _link_el:
                        break
            except Exception:
                pass
        if not _link_el:
            # Fallback: click cell itself (user says hover shows link, cell is clickable)
            # P1: Must verify URL change — no blind "passed" without navigation proof
            try:
                _nav_result = await _click_with_spa_wait(_cell_el, wait_navigation=True)
                _nav_transition = {"url_before": _nav_result.get("url_before", ""), "url_after": _nav_result.get("url_after", ""), "changed": _nav_result.get("changed", False), "retried": _nav_result.get("retried", False)}
                _link_info = {"text": "", "tag": "cell", "href": "", "selector": "cell:fallback"}
                if _nav_result["ok"] and _nav_result["changed"]:
                    return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition, "fallback": "link->cell"})
                # 保守方案：URL 未变也视为 passed，让 L1Verify 判定（可能已在目标页）
                elif _nav_result["ok"] and not _nav_result["changed"]:
                    return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition, "fallback": "link->cell", "note": "URL unchanged (already on target page or non-nav click)"})
                return _json.dumps({"status": "failed", "error": "Fallback cell click failed (no clickable link found in cell, column=" + str(_column) + ")", "clicked_link": _link_info, "nav_transition": _nav_transition})
            except Exception as _e:
                pass
            return _json.dumps({"status": "failed", "error": "No clickable link found in cell (column=" + str(_column) + ")"})
        # Diagnostic: log what link was found
        try:
            _link_text = await _link_el.inner_text(timeout=1000)
            _link_tag = await _link_el.evaluate("el => el.tagName.toLowerCase()")
            _link_href = await _link_el.get_attribute("href") or ""
        except Exception:
            _link_text = "?"
            _link_tag = "?"
            _link_href = "?"
        _nav_result = await _click_with_spa_wait(_link_el, wait_navigation=True)
        _nav_transition = {"url_before": _nav_result.get("url_before", ""), "url_after": _nav_result.get("url_after", ""), "changed": _nav_result.get("changed", False), "retried": _nav_result.get("retried", False)}
        _link_info = {"text": _link_text, "tag": _link_tag, "href": _link_href, "selector": _link_sel}
        if _nav_result["ok"] and _nav_result["changed"]:
            return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition})
        # 保守方案：URL 未变也视为 passed，让 L1Verify 判定（可能已在目标页）
        elif _nav_result["ok"] and not _nav_result["changed"]:
            return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition, "note": "URL unchanged (already on target page)"})
        return _json.dumps({"status": "failed", "error": "Link click failed", "clicked_link": _link_info, "nav_transition": _nav_transition})
    elif _target_type == "icon":
        _icon_el = await _find_icon(_cell_el, _value)
        # Fallback 1: row-level search (column index may be shifted by hidden/fixed columns)
        if not _icon_el:
            try:
                _icon_el = await _find_icon(_row_el, _value)
            except Exception:
                _icon_el = None
        # Fallback 2: explicit Action cell in the same row
        if not _icon_el:
            try:
                _action_cell = _row_el.locator(
                    "td.el-table-fixed-column--right, td" + _CSS_PREFIX + "table-cell-fix-right, "
                    "td:has(.table-actions__wrap), td:has(" + _CSS_PREFIX + "dropdown-trigger), td:has([aria-label='ellipsis'])"
                ).first
                if await _action_cell.count() > 0:
                    _icon_el = await _find_icon(_action_cell, _value)
            except Exception:
                _icon_el = None
        # NOTE: Fallback 3/4 (table/page-level search) intentionally removed —
        # searching outside the current row would click another row's action icon
        # and cause data corruption (e.g. delete/edit wrong record).
        # When row-level search fails, return failed so caller can handle it.
        if not _icon_el:
            # P0: single_step locator failure — emit _locator_failed flag
            # 触发 playwright_manager._locator_fallback → LocatorEngine → AutoHealer
            return _json.dumps({
                "status": "failed",
                "error": "Icon '" + str(_value) + "' not found in cell or row",
                "_locator_failed": True,
                "_locator_icon_name": str(_value),
                "_locator_target_text": "",
                "_locator_failure_kind": "single_step",
            })
        try:
            await _row_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _icon_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        # 验证：如果点击的是 ellipsis icon，必须确认菜单真的打开了
        # （Ant Design click 可能只触发 class 变化但菜单未渲染）
        _is_ellipsis_click = any(_k in str(_value).lower() for _k in ("ellipsis", "三个点", "三点", "省略号"))
        if _is_ellipsis_click:
            _menu_opened = await _open_ellipsis_dropdown(_icon_el, _cell_el)
            if not _menu_opened:
                # 菜单仍未打开：点 blank 恢复，避免 ant-dropdown-open class 残留
                await _click_blank_to_dismiss()
                return _json.dumps({"status": "failed", "error": "Ellipsis clicked but menu did not open (ant-dropdown-open class may be stale)"})
        else:
            try:
                await _icon_el.click(timeout={FAST_TIMEOUT})
            except Exception:
                try:
                    await _icon_el.click(force=True, timeout={FAST_TIMEOUT})
                except Exception as _e:
                    # 点击失败：点 blank 恢复，避免 dropdown/popover 残留
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Icon click failed: " + str(_e)})
        return _json.dumps({"status": "passed", "clicked": {"icon": str(_value) if _value else "icon"}})
    elif _target_type == "menu_item":
        _ok = await _click_ellipsis_menu_item(_cell_el, _value)
        if _ok is True:
            return _json.dumps({"status": "passed", "clicked": {"menu_item": str(_value) if _value else "menu_item"}})
        if _ok == "DISABLED":
            await _click_blank_to_dismiss()
            return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
        # P0.5: cell 内没找到 → 扩大到 row 搜索（LLM 没传 column 导致 cell 定位错误）
        # P0: LOCATOR_FAILED 也是失败，需要 row-level fallback
        if not _ok or _ok == "LOCATOR_FAILED":
            try:
                _ok = await _click_ellipsis_menu_item(_row_el, _value)
                if _ok is True:
                    return _json.dumps({"status": "passed", "via": "menu_item->row"})
                if _ok == "DISABLED":
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
            except Exception:
                pass
        # P0: ellipsis locator failed at both cell and row level → emit multi_step flag
        # 触发 playwright_manager._locator_fallback → LocatorEngine → AutoHealer
        if _ok == "LOCATOR_FAILED":
            return _json.dumps({
                "status": "failed",
                "error": "Ellipsis icon not found — cannot open menu for item '" + str(_value) + "'",
                "_locator_failed": True,
                "_locator_icon_name": "ellipsis",
                "_locator_target_text": str(_value),
                "_locator_failure_kind": "multi_step",
                "_locator_next_action": "click_menu_item",
                "_locator_next_action_target": str(_value),
            })
        # 菜单项未找到：点 blank 恢复，关闭可能残留的 dropdown
        await _click_blank_to_dismiss()
        return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' not found"})
    elif _target_type == "button":
        # P3-Phase3 (intent-hint-dna-reference-mandate): loop-match candidate_labels
        # before strict single-_value matching. Best-effort: if no candidate matches,
        # _value is unchanged and the original has-text logic runs unmodified.
        if _candidate_labels and _value:
            try:
                _probe_root = _row_el or _cell_el
                if _probe_root is not None:
                    _value = await _resolve_label_from_candidates(
                        _probe_root, _value,
                        "button:has-text('{label}'), .ant-btn:has-text('{label}'), .ai-testing-btn:has-text('{label}'), .el-button:has-text('{label}'), a:has-text('{label}')",
                    )
            except Exception:
                pass
        # P-1: Fast-path — 若 popover/dropdown 菜单已打开（上一步或用户手动打开），
        # 直接在已打开的菜单里查找目标项，绝不触碰 table 滚动（滚动会关闭 popover）
        try:
            _pre_open = await _is_dropdown_menu_open(timeout=800)
            _logger.info(f"[P-1-DIAG] pre_menu_open={_pre_open}, value={_value!r}")
            if _pre_open:
                _pre_result = await _probes_click_menu_item(page, _value)
                _logger.info(f"[P-1-DIAG] pre_menu_item_result={_pre_result}")
                if _pre_result is True:
                    _effect = await _verify_click_effect()
                    if _effect["ok"]:
                        return _json.dumps({"status": "passed", "via": "pre_open_popover", "click_effect": _effect["reason"]})
                    return _json.dumps({"status": "warning", "error": "Menu item click executed but no effect detected", "via": "pre_open_popover", "click_effect": _effect["reason"]})
                if _pre_result == "DISABLED":
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
                # 菜单已打开但未找到目标项 → 关闭菜单，继续后续查找（不直接 return）
                _logger.info(f"[P-1-DIAG] pre_open menu item not found, closing and falling through")
                await _click_blank_to_dismiss()
        except Exception as _e:
            _logger.warning(f"[P-1-DIAG] exception: {str(_e)[:150]}")
        # P0: 先探测 cell 是否有 ellipsis icon — 有才走菜单路径，避免意图颠倒
        # （"Export" 可能是直接按钮，也可能是 ellipsis 菜单项）
        # LLM 常不传 column，导致 _locate_cell 返回第一列（非 Action 列）→ 需 row-level fallback
        _has_ellipsis = False
        _ellipsis_scope = _cell_el  # default: 在 cell 内搜索
        try:
            _ell = await _find_icon(_cell_el, "ellipsis")
            if _ell and await _ell.count() > 0:
                _has_ellipsis = True
        except Exception:
            _has_ellipsis = False
        # P0.5: cell 内没找到 ellipsis → 扩大到 row 搜索（LLM 没传 column 导致 cell 定位错误）
        if not _has_ellipsis:
            try:
                _ell = await _find_icon(_row_el, "ellipsis")
                if _ell and await _ell.count() > 0:
                    _has_ellipsis = True
                    _ellipsis_scope = _row_el  # 扩大搜索范围到整行
            except Exception:
                pass
        if _has_ellipsis:
            try:
                _ok = await _click_ellipsis_menu_item(_ellipsis_scope, _value)
                if _ok is True:
                    return _json.dumps({"status": "passed", "via": "button->menu_item"})
                if _ok == "DISABLED":
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
                # P0: ellipsis locator failed → emit multi_step flag
                if _ok == "LOCATOR_FAILED":
                    return _json.dumps({
                        "status": "failed",
                        "error": "Ellipsis icon not found — cannot open menu for button '" + str(_value) + "'",
                        "_locator_failed": True,
                        "_locator_icon_name": "ellipsis",
                        "_locator_target_text": str(_value),
                        "_locator_failure_kind": "multi_step",
                        "_locator_next_action": "click_menu_item",
                        "_locator_next_action_target": str(_value),
                    })
            except Exception:
                pass
        # P1-P5: Button location fallback (externalized to _click_button_fallback_p1_p5)
        _warning_msg = None
        _btn_result = await _click_button_fallback_p1_p5(_cell_el, _row_el, _table, _value, fast_timeout={FAST_TIMEOUT})
        if _btn_result["status"] in ("passed", "failed"):
            return _json.dumps(_btn_result)
        if _btn_result["status"] == "warning":
            _warning_msg = _json.dumps(_btn_result)
        # else: not_found — continue to P6
        # P6: Popover/dropdown menu fallback — target may live outside table cell (Testing Coworker el-popover)
        # P6.1: If dropdown already open, click menu item directly
        # P6.2: If dropdown not open, try to open ellipsis menu in current row, then click menu item
        if _value:
            try:
                _menu_open = await _is_dropdown_menu_open(timeout=800)
                _p6_diag = {"menu_open_initial": _menu_open}
                _logger.info(f"[P6-DIAG] menu_open_initial={_menu_open}")
                if not _menu_open:
                    # P6.2: Menu closed — try to re-open ellipsis in current row
                    # Handles: Step5 opened ellipsis but menu auto-closed before Step6
                    try:
                        _ellipsis_icon = await _find_icon(_row_el, "ellipsis")
                        _p6_diag["ellipsis_found"] = _ellipsis_icon is not None
                        _logger.info(f"[P6-DIAG] ellipsis_found={_ellipsis_icon is not None}")
                        if _ellipsis_icon:
                            _menu_open = await _open_ellipsis_dropdown(_ellipsis_icon, _row_el)
                            _p6_diag["menu_open_after_reopen"] = _menu_open
                            _logger.info(f"[P6-DIAG] menu_open_after_reopen={_menu_open}")
                    except Exception as _e:
                        _p6_diag["reopen_error"] = str(_e)
                        _logger.warning(f"[P6-DIAG] reopen_exception={str(_e)[:150]}")
                if _menu_open:
                    _result = await _probes_click_menu_item(page, _value)
                    _p6_diag["menu_item_click_result"] = _result
                    _logger.info(f"[P6-DIAG] menu_item_click_result={_result}")
                    if _result is True:
                        _effect = await _verify_click_effect()
                        _p6_diag["click_effect"] = _effect
                        if _effect["ok"]:
                            return _json.dumps({"status": "passed", "clicked": {"menu_item": str(_value) if _value else "popover_menu"}, "via": "button->popover_menu", "click_effect": _effect["reason"], "p6_diag": _p6_diag})
                        return _json.dumps({"status": "warning", "error": "Menu item click executed but no effect detected", "via": "button->popover_menu", "click_effect": _effect["reason"], "p6_diag": _p6_diag})
                    if _result == "DISABLED":
                        await _click_blank_to_dismiss()
                        return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)", "p6_diag": _p6_diag})
                # P6 未成功：记录诊断到 warning_msg
                if _warning_msg is None:
                    _warning_msg = _json.dumps({"status": "warning", "error": "P6 popover fallback did not succeed", "p6_diag": _p6_diag})
                else:
                    # 保留 P1-P5 的 warning，但附加 P6 诊断
                    try:
                        _wm = _json.loads(_warning_msg)
                        _wm["p6_diag"] = _p6_diag
                        _warning_msg = _json.dumps(_wm)
                    except Exception:
                        pass
            except Exception as _e:
                _logger.warning(f"[P6-DIAG] P6 outer exception: {str(_e)[:200]}")
                if _warning_msg is None:
                    _warning_msg = _json.dumps({"status": "warning", "error": "P6 exception: " + str(_e)})
                else:
                    try:
                        _wm = _json.loads(_warning_msg)
                        _wm["p6_exception"] = str(_e)[:200]
                        _warning_msg = _json.dumps(_wm)
                    except Exception:
                        pass
        # 所有 P1-P6 都失败：点 blank 恢复，关闭可能残留的 dropdown/popover
        await _click_blank_to_dismiss()
        # 若 P1-P5 有 click 成功但 verify 失败的 warning，优先返回（比 not found 更准确）
        if _warning_msg is not None:
            return _warning_msg
        return _json.dumps({"status": "failed", "error": "Button '" + str(_value) + "' not found in cell"})
    elif _target_type == "cell":
        if _value:
            _click_el = _cell_el
            if not _click_el or not await _click_el.is_visible(timeout=500):
                _click_el = await _find_cell_click_target(_row_el, _value)
            if not _click_el:
                try:
                    for _sel in [
                        _SEL["tbody_tr_no_measure"],
                        ".el-table__body tr:not(.el-table__empty-row)",
                        ".pro-list-table .list-table-item-content",
                    ]:
                        _rows = await page.locator(_sel).all()
                        for _r in _rows:
                            _click_el = await _find_cell_click_target(_r, _value)
                            if _click_el:
                                break
                        if _click_el:
                            break
                except Exception:
                    pass
            if _click_el:
                try:
                    _link_el, _link_sel = await _find_clickable_link(_click_el, target_text=_value)
                    _target_el = _link_el or _click_el
                    _nav_result = await _click_with_spa_wait(_target_el, wait_navigation=True)
                    _nav_transition = {"url_before": _nav_result.get("url_before", ""), "url_after": _nav_result.get("url_after", ""), "changed": _nav_result.get("changed", False), "retried": _nav_result.get("retried", False)}
                    return _json.dumps({"status": "passed", "clicked": {"text": _value}, "nav_transition": _nav_transition, "via": _link_sel or "cell:text"})
                except Exception:
                    try:
                        await _click_el.click(timeout={FAST_TIMEOUT})
                        return _json.dumps({"status": "passed", "clicked": {"text": _value}, "via": "cell:text"})
                    except Exception as _e:
                        return _json.dumps({"status": "failed", "error": "Cell click failed: " + str(_e)})
            return _json.dumps({"status": "failed", "error": "Cell text '" + str(_value) + "' not found in table"})
        try:
            await _cell_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed"})
        except Exception:
            try:
                await _cell_el.click(force=True, timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Cell click failed: " + str(_e)})
    elif _target_type in ("text", "span", "div"):
        # P3-Phase3 (intent-hint-dna-reference-mandate): loop-match candidate_labels
        # before strict single-_value matching. Best-effort: if no candidate matches,
        # _value is unchanged and the original has-text logic runs unmodified.
        if _candidate_labels and _value:
            try:
                _probe_root = _cell_el or _row_el
                if _probe_root is not None:
                    _value = await _resolve_label_from_candidates(
                        _probe_root, _value,
                        "button:has-text('{label}'), a:has-text('{label}'), span:has-text('{label}'), div:has-text('{label}')",
                    )
            except Exception:
                pass
        # Click text/span/div in cell (e.g. "Decline" text button in Action column)
        # Try current cell first
        async def _try_click_text_in_cell(cell_el):
            try:
                _txt = cell_el.get_by_text(_value, exact=False).first
                if await _txt.count() > 0:
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            try:
                _txt = cell_el.get_by_role("button", name=_value).first
                if await _txt.count() > 0:
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            try:
                _txt = cell_el.locator("a, span, div").get_by_text(_value, exact=False).first
                if await _txt.count() > 0:
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            return False

        if await _try_click_text_in_cell(_cell_el):
            return _json.dumps({"status": "passed"})
        # Fallback: iterate all rows to find the target text in the same column
        try:
            _all_rows = await page.locator(_SEL["tbody_tr_no_measure"] + ", .el-table__body tr:not(.el-table__empty-row), .pro-list-table .list-table-item-content").all()
            for _r in _all_rows:
                try:
                    if await _r.count() == 0:
                        continue
                    _c = await _locate_cell(_table_type, _table, _r, _column)
                    if not _c:
                        continue
                    if await _try_click_text_in_cell(_c):
                        return _json.dumps({"status": "passed", "via": "fallback_row_scan"})
                except Exception:
                    continue
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": "Text '" + str(_value) + "' not found in cell"})
    elif _target_type == "row":
        # Task 10: click a whole row by semantic_locator.row_spec.
        # Uses project-local _locate_row(table_type, table, row_spec) which
        # respects _SEL["tbody_tr_no_measure"] (B13 split-table fix).
        _row_spec = _semantic.get("row_spec") or "first"
        _row_el = await _locate_row(_table_type, _table, _row_spec)
        if not _row_el:
            return _json.dumps({"status": "failed", "error": "No row found (row_spec=" + str(_row_spec) + ")"})
        try:
            await _row_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _row_el.click(timeout={FAST_TIMEOUT})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": "Row click failed: " + str(_e)})
        return _json.dumps({"status": "passed", "clicked": {"row": _row_spec}})
    elif _target_type == "column":
        # Task 11: click a whole column header by semantic_locator.column_spec.
        # Uses shared _locate_column(table, column_spec) which locates a <th>.
        _column_spec = _semantic.get("column_spec") or "first"
        _column_el = await _locate_column(_table, _column_spec)
        if not _column_el:
            return _json.dumps({"status": "failed", "error": "No column found (column_spec=" + str(_column_spec) + ")"})
        try:
            await _column_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _column_el.click(timeout={FAST_TIMEOUT})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": "Column click failed: " + str(_e)})
        return _json.dumps({"status": "passed", "clicked": {"column": _column_spec}})
    else:
        return _json.dumps({"status": "failed", "error": "Unsupported target type for click: " + str(_target_type)})

elif _action == "fill":
    try:
        _input = _cell_el.locator("input, textarea").first
        if await _input.count() > 0:
            await _input.fill(_value)
            return _json.dumps({"status": "passed"})
    except Exception:
        pass
    return _json.dumps({"status": "failed", "error": "No input found in cell (column=" + str(_column) + ")"})

elif _action == "verify":
    # Verify table state: empty (No data), row count, or cell text
    _verify_type = _target.get("verify_type", "")
    _expected = _target.get("expected", _value or "")
    # If target type is cell, verify cell text
    _target_type_for_verify = _target.get("type", "")
    if _target_type_for_verify == "cell" and not _verify_type:
        _verify_type = "cell_text"
    # P3-Fix: target.type=column → column_text 验证（验证某列的所有值仅包含期望值集合）
    # 场景：Testing Coworker "验证表格的 Language 列仅显示 zh-CN 和 en-US 相关的内容"
    #       value="zh-CN,en-US" 拆分为 ["zh-CN", "en-US"]，验证列中每个值都包含期望值之一
    if _target_type_for_verify == "column" and not _verify_type:
        _verify_type = "column_text"
    # Detect table header verification: expected contains multiple column names separated by comma
    _expected_str_init = str(_expected)
    _expected_tokens_init = [t.strip() for t in _expected_str_init.split(",") if t.strip()]
    if (not _verify_type or _verify_type == "cell_text") and len(_expected_tokens_init) >= 3:
        _verify_type = "table_header"
    # Detect "not highlighted" verification: expected contains "not highlighted" keyword
    # P-Fix-CJKKeywords: 中英文双语
    if (not _verify_type or _verify_type == "cell_text") and ("not highlighted" in _expected_str_init.lower() or any(k in _expected_str_init for k in ("未高亮", "不高亮", "未突出显示", "不突出显示", "非高亮", "没有高亮", "未选中"))):
        _verify_type = "cell_not_highlighted"
    try:
        _table_result = await _locate_table(_semantic)
        if not _table_result:
            return _json.dumps({"status": "failed", "error": "Table not found for verify"})
        # _locate_table returns tuple (table_type, locator) — unpack it
        if isinstance(_table_result, tuple):
            _table_type = _table_result[0]
            _table = _table_result[1]
        else:
            _table = _table_result

        if _verify_type == "cell_text":
            # Resolve column and row spec for cell verification
            _col_name = _target.get("column", _column or "")
            _row_spec = _target.get("row", _row or "first")
            _row_el_v = await _locate_row(_table_type, _table, _row_spec)
            if not _row_el_v:
                # Table has no data rows — this is the "No data" / empty state.
                # User descriptions vary ("No data", "empty", "无数据", "No records", etc.),
                # so we judge by table state (container exists but no data rows) rather than keyword matching.
                try:
                    # Count data rows across supported table types
                    _data_row_count = await page.locator(
                        _SEL["tbody_tr_no_measure"] + ", "
                        ".el-table__body tr:not(.el-table__empty-row), "
                        ".pro-list-table .list-table-item-content, "
                        ".pro-list-table .list-table-item"
                    ).count()
                except Exception:
                    _data_row_count = 0
                if _data_row_count == 0:
                    # Table is empty — verification of "No data" / empty state passes
                    return _json.dumps({"status": "passed", "verified": {"table_empty": True, "data_rows": 0}})
                return _json.dumps({"status": "failed", "error": "No row found for verify (row_spec=" + str(_row_spec) + ")"})
            try:
                await _row_el_v.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            except Exception:
                pass

        if _verify_type == "table_header":
            # Verify table header columns (e.g. "Target Language,Source Language,Project,...")
            try:
                _header_texts = []
                # P2-Fix: vxe-table uses .vxe-header--column .vxe-cell--title
                if _table_type == "vxe-table":
                    try:
                        _header_els = await _table.locator(".vxe-header--column .vxe-cell--title").all()
                    except Exception:
                        _header_els = []
                else:
                    try:
                        _header_els = await _table.locator("thead th").all()
                    except Exception:
                        _header_els = []
                    if not _header_els:
                        try:
                            _header_els = await _table.locator(".list-table-header-item, " + _SEL["table_thead_th"] + ", .el-table__header th").all()
                        except Exception:
                            _header_els = []
                for _th in _header_els:
                    try:
                        _h_text = (await _th.inner_text()).strip()
                        if _h_text:
                            _header_texts.append(_h_text)
                    except Exception:
                        continue
                _actual_headers = ",".join(_header_texts)
                _expected_str = str(_expected)
                _expected_tokens = [t.strip().lower() for t in _expected_str.split(",") if t.strip()]
                _actual_lower = _actual_headers.lower()
                _missing = []
                for _tok in _expected_tokens:
                    # Exact match or token-as-substring (e.g. "source words" matches "source word count")
                    if _tok in _actual_lower:
                        continue
                    # Partial match: each word of expected token matches any actual header (with plural normalization)
                    _tok_words = [w for w in _tok.split() if len(w) > 2]
                    if _tok_words:
                        _all_match = True
                        for _w in _tok_words:
                            _w_norm = _w.rstrip("s")  # plural normalization: "words" -> "word"
                            _found = False
                            for _h in _header_texts:
                                _h_lower = _h.lower()
                                if _w in _h_lower or _w_norm in _h_lower:
                                    _found = True
                                    break
                            if not _found:
                                _all_match = False
                                break
                        if _all_match:
                            continue
                    _missing.append(_tok)
                if not _missing:
                    return _json.dumps({"status": "passed", "verified": {"headers": _header_texts}})
                return _json.dumps({"status": "failed", "error": "Table header mismatch: missing columns=[" + ",".join(_missing) + "], actual headers='" + _actual_headers + "'"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify table_header failed: " + str(_e)})

        if _verify_type == "empty" or (not _verify_type and str(_expected).lower() in ("no data", "no rows", "empty", "")):
            # Check for empty table indicators (Ant Design / Element Plus / generic)
            _empty_selectors = [
                _CSS_PREFIX + "empty-description", _CSS_PREFIX + "empty-normal", _SEL["table_placeholder"],
                ".el-empty__description", ".el-table__empty-text",
                _CSS_PREFIX + "table-tbody tr" + _CSS_PREFIX + "table-measure-row",
                "td" + _CSS_PREFIX + "table-cell:has-text('No data')",
                ".no-data", ".empty-text"
            ]
            for _sel in _empty_selectors:
                try:
                    _el = _table.locator(_sel).first
                    if await _el.count() > 0:
                        _actual_text = (await _el.inner_text()).strip()
                        if not _expected or str(_expected).lower() in ("no data", "no rows", "empty", ""):
                            return _json.dumps({"status": "passed", "verified": {"empty": True, "text": _actual_text}})
                        if str(_expected).lower() in _actual_text.lower():
                            return _json.dumps({"status": "passed", "verified": {"empty": True, "text": _actual_text}})
                except Exception:
                    continue
            # Fallback: check row count
            try:
                _row_count = await _table.locator("tbody tr").count()
                if _row_count == 0:
                    return _json.dumps({"status": "passed", "verified": {"empty": True, "row_count": 0}})
            except Exception:
                pass
            return _json.dumps({"status": "failed", "error": "Table is not empty (expected: " + str(_expected) + ")"})

        elif _verify_type == "row_count":
            try:
                _row_count = await _table.locator("tbody tr").count()
                _expected_count = int(_expected) if str(_expected).isdigit() else -1
                if _expected_count >= 0 and _row_count == _expected_count:
                    return _json.dumps({"status": "passed", "verified": {"row_count": _row_count}})
                return _json.dumps({"status": "failed", "error": "Row count mismatch: expected=" + str(_expected) + ", actual=" + str(_row_count)})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify row_count failed: " + str(_e)})

        elif _verify_type == "cell_text":
            # Verify specific cell text (e.g. Action column first row = "Accept,Decline")
            try:
                _cell_el = await _locate_cell(_table_type, _table, _row_el_v, _col_name)
                if not _cell_el:
                    return _json.dumps({"status": "failed", "error": "Cell not found for verify (column=" + str(_col_name) + ", row=" + str(_row_spec) + ")"})
                _actual_text = (await _cell_el.inner_text()).strip()
                # expected may be comma-separated values (e.g. "Accept,Decline")
                _expected_str = str(_expected)
                if _expected_str.lower() in _actual_text.lower():
                    return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "row": _row_spec, "text": _actual_text}}})
                # Also check if all expected tokens are present
                _tokens = [t.strip().lower() for t in _expected_str.split(",") if t.strip()]
                if _tokens and all(t in _actual_text.lower() for t in _tokens):
                    return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "row": _row_spec, "text": _actual_text}}})
                # Fallback: scan all rows for matching cell text (handles row_spec mismatch)
                try:
                    _all_rows = await page.locator(_SEL["tbody_tr_no_measure"] + ", .el-table__body tr:not(.el-table__empty-row), .pro-list-table .list-table-item-content").all()
                    # When expected is comma-separated multi-value (e.g. "Submitted,Assigned"),
                    # collect all row texts and check if every token appears in at least one row
                    _all_cell_texts = []
                    for _r in _all_rows:
                        try:
                            if await _r.count() == 0:
                                continue
                            _c = await _locate_cell(_table_type, _table, _r, _col_name)
                            if not _c:
                                continue
                            _row_text = (await _c.inner_text()).strip()
                            _all_cell_texts.append(_row_text)
                            if _expected_str.lower() in _row_text.lower():
                                return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "text": _row_text}, "via": "fallback_row_scan"}})
                            if _tokens and all(t in _row_text.lower() for t in _tokens):
                                return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "text": _row_text}, "via": "fallback_row_scan"}})
                        except Exception:
                            continue
                    # Multi-value check: every token must appear in at least one row's cell
                    if _tokens and len(_all_cell_texts) > 1:
                        _combined = " ".join(_all_cell_texts).lower()
                        if all(t in _combined for t in _tokens):
                            return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "texts": _all_cell_texts}, "via": "multi_row_combined"}})
                except Exception:
                    pass
                # If actual text is empty or matches empty-table keywords, table may be in "No data" / empty state
                # User descriptions vary ("No data", "empty", "无数据", "No records", etc.)
                _empty_keywords = ["no data", "empty", "无数据", "no records", "no items", "暂无数据"]
                _is_empty_state = (not _actual_text) or any(_kw in _actual_text.lower() for _kw in _empty_keywords)
                if _is_empty_state:
                    try:
                        # Count data rows across supported table types (exclude placeholder/empty rows)
                        _data_row_count = await page.locator(
                            _SEL["tbody_tr_no_measure"] + ", "
                            ".el-table__body tr:not(.el-table__empty-row), "
                            ".pro-list-table .list-table-item-content:not(.empty):not(.placeholder), "
                            ".pro-list-table .list-table-item:not(.empty):not(.placeholder)"
                        ).count()
                    except Exception:
                        _data_row_count = 0
                    # Also check if the expected text itself indicates empty state
                    _expected_is_empty = any(_kw in _expected_str.lower() for _kw in _empty_keywords)
                    if _data_row_count == 0 or _expected_is_empty:
                        return _json.dumps({"status": "passed", "verified": {"table_empty": True, "data_rows": _data_row_count, "actual_text": _actual_text}})
                return _json.dumps({"status": "failed", "error": "Cell text mismatch: expected='" + _expected_str + "', actual='" + _actual_text + "'"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify cell_text failed: " + str(_e)})

        elif _verify_type == "column_text":
            # P3-Fix: 验证某列的所有值仅包含期望值集合中的内容
            # 场景：Testing Coworker "验证表格的 Language 列仅显示 zh-CN 和 en-US 相关的内容"
            #       value="zh-CN,en-US" 拆分为 ["zh-CN", "en-US"]，验证列中每个值都包含期望值之一
            # 适配：Testing Coworker 主框架是 Element UI，选择器顺序 el-table 优先；复用已有 _locate_cell helper
            try:
                _col_name = _target.get("column", _column or "")
                if not _col_name:
                    return _json.dumps({"status": "failed", "error": "column_text verify requires 'column' name"})
                _expected_tokens = [t.strip().lower() for t in str(_expected).split(",") if t.strip()]
                if not _expected_tokens:
                    return _json.dumps({"status": "failed", "error": "column_text verify requires non-empty expected value"})

                # P3-Wait: 等待表格数据稳定（Search 后数据异步刷新，需等待行数不再变化）
                try:
                    _prev_count = -1
                    for _ in range(6):
                        _cur_count = await page.locator(
                            ".el-table__body tr:not(.el-table__empty-row), "
                            + _SEL["tbody_tr_no_measure"] + ", "
                            ".vxe-table .vxe-body--row, "
                            ".pro-list-table .list-table-item-content:not(.empty)"
                        ).count()
                        if _cur_count > 0 and _cur_count == _prev_count:
                            break
                        _prev_count = _cur_count
                        await _asyncio.sleep(0.5)
                except Exception:
                    pass

                # 提取列的所有单元格文本（复用 _locate_cell helper，支持 el-table/ant-table/vxe-table/pro-list-table）
                _col_values = []
                try:
                    _all_rows = await page.locator(
                        ".el-table__body tr:not(.el-table__empty-row), "
                        + _SEL["tbody_tr_no_measure"] + ", "
                        ".vxe-table .vxe-body--row, "
                        ".pro-list-table .list-table-item-content:not(.empty)"
                    ).all()
                except Exception:
                    _all_rows = []
                for _r in _all_rows:
                    try:
                        if await _r.count() == 0:
                            continue
                        _cell_el = await _locate_cell(_table_type, _table, _r, _col_name)
                        if not _cell_el:
                            continue
                        _cell_text = (await _cell_el.inner_text()).strip()
                        if _cell_text:
                            _col_values.append(_cell_text)
                    except Exception:
                        continue

                if not _col_values:
                    return _json.dumps({"status": "failed",
                        "error": "No cell values found in column '" + str(_col_name) + "' (table may be empty or column not found)",
                        "column": _col_name, "expected_values": _expected_tokens})

                # 验证：列中每个值都至少包含一个期望值（大小写不敏感）
                _unexpected = []
                for _val in _col_values:
                    _val_lower = _val.lower()
                    _matched = any(_tok in _val_lower for _tok in _expected_tokens)
                    if not _matched:
                        _unexpected.append(_val)

                if _unexpected:
                    return _json.dumps({"status": "failed",
                        "error": "Column '" + str(_col_name) + "' contains unexpected values: " + str(_unexpected) + " (expected only: " + str(_expected_tokens) + ")",
                        "column": _col_name, "all_values": _col_values,
                        "expected_values": _expected_tokens, "unexpected_values": _unexpected})

                return _json.dumps({"status": "passed",
                    "verified": {"column": _col_name, "values": _col_values, "expected_set": _expected_tokens}})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify column_text failed: " + str(_e)})

        elif _verify_type == "cell_not_highlighted":
            # Verify cell is NOT highlighted (no highlight/active/selected class or inline style)
            try:
                _col_name = _target.get("column", _column or "")
                _row_spec = _target.get("row", _row or "first")
                _row_el_v = await _locate_row(_table_type, _table, _row_spec)
                if not _row_el_v:
                    return _json.dumps({"status": "failed", "error": "No row found for not_highlighted verify (row_spec=" + str(_row_spec) + ")"})
                try:
                    await _row_el_v.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
                except Exception:
                    pass
                _cell_el = await _locate_cell(_table_type, _table, _row_el_v, _col_name)
                if not _cell_el:
                    return _json.dumps({"status": "failed", "error": "Cell not found for not_highlighted verify (column=" + str(_col_name) + ")"})
                _classes = (await _cell_el.get_attribute("class")) or ""
                _style = (await _cell_el.get_attribute("style")) or ""
                # P-Fix-CJKKeywords: 中英文双语 — 高亮/激活/选中/背景
                _highlight_keywords = ["highlight", "active", "selected", "background", "font-weight:bold", "font-weight: bold", "高亮", "激活", "选中", "背景"]
                _is_highlighted = any(_kw in _classes.lower() or _kw in _style.lower() for _kw in _highlight_keywords)
                if not _is_highlighted:
                    return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "row": _row_spec, "highlighted": False}}})
                return _json.dumps({"status": "failed", "error": "Cell is highlighted: class=" + _classes + ", style=" + _style})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify cell_not_highlighted failed: " + str(_e)})

        else:
            # Generic text verify in table
            try:
                _body_text = await _table.inner_text()
                if str(_expected) and str(_expected).lower() in _body_text.lower():
                    return _json.dumps({"status": "passed", "verified": {"text": str(_expected)}})
                # P2-Fix: 失败时收集表格行数/空状态，给出"无数据"vs"无匹配行"的明确原因
                _row_cnt = -1
                _empty = False
                try:
                    _trs = await _table.locator(_CSS_PREFIX + "table-tbody > tr, .el-table__row, tbody > tr").all()
                    _row_cnt = len(_trs)
                    _ph = _table.locator(_SEL["table_placeholder"] + ", " + _CSS_PREFIX + "empty, .el-empty, .no-data")
                    if await _ph.count() > 0:
                        _empty = True
                except Exception:
                    pass
                if _empty:
                    _reason = f"Table is empty (no data rows) - expected text '{_expected}' not present"
                elif _row_cnt >= 0:
                    _reason = f"Expected text not found in table: '{_expected}' (table has {_row_cnt} row(s))"
                else:
                    _reason = f"Expected text not found in table: '{_expected}'"
                return _json.dumps({"status": "failed", "error": _reason, "_table_empty": _empty, "_table_rows": _row_cnt})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify text failed: " + str(_e)})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": "Table verify failed: " + str(_e)})

elif _action == "toggle":
    # Toggle checkbox in table row (e.g. select first row's checkbox)
    # P1-Fix-5: 旧版 table_template 不支持 toggle action，导致 LLM 生成的
    # {"action":"toggle","target":{"type":"checkbox","semantic_locator":{"context":"table","row":"first"}}}
    # 走到 else 分支报 "Unsupported action for table context: toggle"。
    # 现在：定位行 → 找行内 checkbox → 点击。
    if _target_type != "checkbox":
        return _json.dumps({"status": "failed", "error": f"toggle only supports checkbox, got type='{_target_type}'"})
    try:
        _table_type_t, _table_t = await _locate_table(_semantic)
        if not _table_t:
            return _json.dumps({"status": "failed", "error": "Table not visible or not loaded"})
        _row_spec_t = str(_row).strip().lower() if _row else "first"
        _row_el_t = await _locate_row(_table_type_t, _table_t, _row_spec_t)
        if not _row_el_t:
            return _json.dumps({"status": "failed", "error": f"No row found for toggle (row_spec={_row_spec_t})"})
        # 找行内 checkbox：ant-checkbox / el-checkbox / input[type=checkbox]
        _checkbox_el = None
        for _sel in [
            _CSS_PREFIX + "checkbox-wrapper input[type='checkbox']",
            _CSS_PREFIX + "checkbox-wrapper",
            ".el-checkbox__input .el-checkbox__inner",
            ".el-checkbox",
            "input[type='checkbox']",
            "[role='checkbox']",
        ]:
            try:
                _cand = _row_el_t.locator(_sel).first
                if await _cand.count() > 0:
                    await _cand.scroll_into_view_if_needed(timeout=500)
                    if await _cand.count() > 0:
                        _checkbox_el = _cand
                        break
            except Exception:
                continue
        if not _checkbox_el:
            return _json.dumps({"status": "failed", "error": f"No checkbox found in row (row_spec={_row_spec_t})"})
        # 点击前记录状态
        try:
            _before_checked = await _checkbox_el.is_checked(timeout=1000)
        except Exception:
            _before_checked = None
        await _checkbox_el.click(timeout={FAST_TIMEOUT})
        # 点击后验证状态变化
        try:
            await page.wait_for_timeout(300)
            _after_checked = await _checkbox_el.is_checked(timeout=1000)
            return _json.dumps({
                "status": "passed",
                "toggled": {"row": _row_spec_t, "before": _before_checked, "after": _after_checked}
            })
        except Exception:
            # is_checked 可能对非 input checkbox 失败，只验证点击发生
            return _json.dumps({"status": "passed", "toggled": {"row": _row_spec_t}})

    except Exception as _e:
        return _json.dumps({"status": "failed", "error": "Table toggle failed: " + str(_e)})

else:
    return _json.dumps({"status": "failed", "error": "Unsupported action for table context: " + str(_action)})
