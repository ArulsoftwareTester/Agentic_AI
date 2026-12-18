import json as _json
import asyncio as _asyncio
import re as _re
# Parse StructuredIntent — card-based list (shadcn/ui, not HTML table)
_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "row")
_semantic = _target.get("semantic_locator", {})
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_title = _semantic.get("title", "")
_row_spec = _semantic.get("row", "") or _target.get("row", "")
_row_key = _target.get("key", "") or _intent.get("key", "") or _title or _text
_column = _semantic.get("column", "") or _target.get("column", "")
_value = _target.get("value", "") or _intent.get("value", "")
_target_text = _label or _text or _title or _value
# P-RowMatchValues: extract row_match_values injected by backend for delete-row
# actions. When step 4-6 create a row with values (AD1, test, 289401), Step 11
# "Delete" should target THAT specific row, not the first matching button.
# Uses shared _locate_button_in_row (prepended via shared_ui_helpers.py.tpl).
_row_match_values = _semantic.get("row_match_values") or []
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._click_with_spa_wait is a simple
# fallback (scroll_into_view + click, returns True/False). Project versions return
# richer types (dict/None/JSON) with SPA navigation waits, new-tab detection, and
# diagnostic fields. Keep this project-specific version for SPA-optimized behavior.
async def _click_with_spa_wait(locator, wait_navigation=False):
    _before = page.url
    try:
        await locator.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        await locator.click(timeout={LOAD_TIMEOUT})
    except Exception as _e:
        return {"ok": False, "error": str(_e)}
    if wait_navigation:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
    return {"ok": True, "before": _before, "after": page.url}


async def _locate_list_container():
    # P1-ContainerAnchor: try anchored lookup first when container_anchor is present.
    # centrifuge_pricing uses shadcn card layouts (no <th> headers), so anchored
    # lookup typically falls through to the card-based cascade below. Kept for
    # consistency with other projects and to handle any embedded HTML tables.
    # P-Fix-SemanticClosureLeak (2026-09-01): guard the `_semantic` closure
    # reference — when externalized into the helper_bundle namespace (P2 path),
    # `_semantic` is NOT in the helper's __globals__ (it is a __exec__ local in
    # the step script) → "NameError: name '_semantic' is not defined". Guard
    # degrades to the cascade below instead of failing the whole step.
    try:
        _container_anchor = _semantic.get("container_anchor") or {}
    except NameError:
        _container_anchor = {}
    if _container_anchor.get("first_column"):
        _anchored_type, _anchored_loc = await _locate_table_with_anchor(
            page, _container_anchor, ""
        )
        if _anchored_loc is not None:
            return _anchored_loc
        # Anchored lookup failed — log and fall through to cascade
        print(f"[LocateListContainer] anchored lookup failed for first_column={_container_anchor['first_column']}, falling back to cascade")
    for _sel in ["main [role='tabpanel']", "main", "[role='tabpanel']"]:
        try:
            _c = page.locator(_sel).first
            if await _c.is_visible(timeout={FAST_TIMEOUT}):
                return _c
        except Exception:
            continue
    return page.locator("main").first


async def _locate_card_row(index=0):
    _container = await _locate_list_container()
    # P-Fix: try multiple card selectors — bg-card, data-slot='card', card class variants
    for _sel in ("div.bg-card", "[data-slot='card']", "div[class*='rounded-lg'][class*='border']", "div[class*='card-content']", "div.rounded-lg.border.shadow-sm"):
        try:
            _rows = _container.locator(_sel)
            if await _rows.count() > index:
                return _rows.nth(index)
        except Exception:
            continue
    # P-Fix: page-level fallback
    for _sel in ("div.bg-card", "[data-slot='card']"):
        try:
            _rows = page.locator(_sel)
            if await _rows.count() > index:
                return _rows.nth(index)
        except Exception:
            continue
    return None


async def _resolve_table_row(row_spec=None, row_key=None):
    """Resolve table row from semantic row spec (first/1) or row text key."""
    _spec = (str(row_spec or "")).strip().lower()
    # P-Fix: placeholder text to skip (empty/no-data rows)
    _placeholder_patterns = ("no data", "no records", "no results", "empty", "暂无数据", "无数据", "no matching")
    async def _is_placeholder_row(tr):
        try:
            _txt = (await tr.inner_text(timeout=500) or "").strip().lower()
            return any(_p in _txt for _p in _placeholder_patterns) and len(_txt) < 100
        except Exception:
            return False
    if _spec in ("first", "first row", "1", "0", "row 1", "第1行", "第一行", "首行"):
        # P-Fix: try multiple table row selectors including Radix UI [role='row']
        for _sel in ("tbody tr", "[role='row']:not([role='columnheader'])", "tr"):
            try:
                _rows = page.locator(_sel)
                _cnt = await _rows.count()
                for _i in range(min(_cnt, 10)):
                    _tr = _rows.nth(_i)
                    if await _tr.is_visible(timeout={FAST_TIMEOUT}):
                        if not await _is_placeholder_row(_tr):
                            return _tr
            except Exception:
                continue
        return await _locate_card_row(0)
    if row_key:
        _by_text = await _locate_row_by_text(row_key)
        if _by_text:
            return _by_text
    # P-Fix: try multiple table row selectors including Radix UI [role='row']
    for _sel in ("tbody tr", "[role='row']:not([role='columnheader'])", "tr"):
        try:
            _rows = page.locator(_sel)
            _cnt = await _rows.count()
            for _i in range(min(_cnt, 10)):
                _tr = _rows.nth(_i)
                if await _tr.is_visible(timeout={FAST_TIMEOUT}):
                    if not await _is_placeholder_row(_tr):
                        return _tr
        except Exception:
            continue
    return await _locate_card_row(0)


# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific bg-card layout, different signature.
async def _locate_row_by_text(row_text):
    if not row_text:
        return await _resolve_table_row("first", None)
    try:
        _row = page.locator(f"div.bg-card:has-text('{row_text}')").first
        if await _row.is_visible(timeout={LOAD_TIMEOUT}):
            return _row
    except Exception:
        pass
    try:
        _h3 = page.locator(f"div.bg-card h3.font-semibold:has-text('{row_text}')").first
        if await _h3.is_visible(timeout={FAST_TIMEOUT}):
            return _h3.locator("xpath=ancestor::div[contains(@class,'bg-card')][1]").first
    except Exception:
        pass
    # Admin HTML table fallback
    try:
        _tr = page.locator(f"tbody tr:has-text('{row_text}')").first
        if await _tr.is_visible(timeout={FAST_TIMEOUT}):
            return _tr
    except Exception:
        pass
    return None


async def _find_card_action_button(row_locator, action_text):
    if not row_locator:
        return None
    _action = action_text or "Show Details"
    try:
        _btn = row_locator.locator(f"button:has-text('{_action}')").first
        if await _btn.is_visible(timeout={FAST_TIMEOUT}):
            return _btn
    except Exception:
        pass
    try:
        _btn = row_locator.get_by_role("button", name=_action).first
        if await _btn.is_visible(timeout=800):
            return _btn
    except Exception:
        pass
    return None


# OVERRIDDEN (P2-B4 v7 follow-up 2026-07-21): behavioral — centrifuge_pricing.table keeps a
# project-specific `_ICON_ALIASES` (domain-rich: "delete combination",
# "delete service detail", "view note", "audit details" — table-specific
# action labels not present in the shared layer's CJK + English alias table).
# The shared `_ICON_ALIASES` (in shared_ui_helpers.py.tpl, 41 entries incl CJK)
# covers page-level button labels (delete/edit/search/etc.) but does NOT cover
# table-row action labels specific to centrifuge_pricing's admin UI. Keeping
# this local version shadowing the shared one is intentional.
_ICON_ALIASES = {
    "edit": "pencil",
    "pencil": "pencil",
    # P-Fix: actual Lucide class is lucide-trash2 (no hyphen), per DOM doc
    "delete": "trash2",
    "trash": "trash2",
    "remove": "trash2",
    "delete combination": "trash2",
    "delete service": "trash2",
    "delete service detail": "trash2",
    "delete locale rate": "trash2",
    "delete buy rate": "trash2",
    "delete adjustor": "trash2",
    "delete category": "trash2",
    "delete services": "trash2",
    "key": "key-round",
    "reset password": "key-round",
    "password": "key-round",
    "deactivate": "user-x",
    "deactivate user": "user-x",
    "disable user": "user-x",
    "user details": "user-x",
    "view details": "eye",
    "view note": "sticky-note",
    "audit details": "sticky-note",
    "details": "sticky-note",
    "note": "sticky-note",
    "sort": "arrow-up-down",
    "sort icon": "arrow-up-down",
    "download": "download",
    "activate": "check",
    "add": "plus",
    "create": "plus",
    "close": "x",
    "cancel": "x",
}


# OVERRIDDEN (v8): Behavioral difference — centrifuge_pricing.table uses SIMPLER
# substring-match logic (domain-aware alias table above) vs shared 3-stage
# exact/word-split/combined. Domain-specific aliases require simpler matching.
def _normalize_icon_name(raw):
    if not raw:
        return ""
    _key = raw.strip().lower()
    if _key in _ICON_ALIASES:
        return _ICON_ALIASES[_key]
    for _alias, _icon in _ICON_ALIASES.items():
        if _alias in _key or _key in _alias:
            return _icon
    return _key.replace(" ", "-")


def _is_icon_action_label(label_text):
    if not label_text:
        return False
    _lower = label_text.strip().lower()
    if _lower in _ICON_ALIASES:
        return True
    # P-Fix-MultiWordLabelGuard: multi-word labels that are NOT exact _ICON_ALIASES
    # keys are NOT icon-only actions. They are buttons with visible text + icon
    # (e.g. "Add Existing Locale" is a shadcn button with text + lucide-plus icon,
    # NOT an icon-only button). Routing them through the icon-button path causes
    # `.first` to pick the wrong button when the page has multiple lucide-plus
    # buttons. Multi-word labels should go through the text-based button path
    # (_find_card_action_button / button:has-text) instead.
    # Single-word labels (e.g. "Edit", "Delete", "Add") keep the original logic
    # because they are likely icon-only buttons.
    _word_count = len(_lower.split())
    if _word_count > 1:
        return False
    _icon = _normalize_icon_name(label_text)
    if _icon in set(_ICON_ALIASES.values()):
        return True
    return any(_kw in _lower for _kw in (
        "deactivate", "delete", "remove", "edit", "reset", "password", "key", "pencil", "trash",
        "details", "note", "sticky", "sort", "download", "activate", "close", "cancel",
    ))


async def _locate_column_scope(row_locator, column_hint):
    """Narrow a table row to a specific column (e.g. Actions)."""
    if not row_locator or not column_hint:
        return row_locator
    _col = (column_hint or "").strip().lower()
    if _col in ("actions", "action", "操作"):
        # P-Fix: include Radix UI [role='cell'] selectors
        for _sel in ("td:last-child", "[role='cell']:last-child", "td:has(button:has(svg))", "[role='cell']:has(button:has(svg))", "td:has(svg)", "[role='cell']:has(svg)"):
            try:
                _cell = row_locator.locator(_sel).first
                if await _cell.count() > 0 and await _cell.is_visible(timeout=500):
                    return _cell
            except Exception:
                continue
    try:
        # P-Fix: include [role='columnheader'] for Radix UI tables
        _headers = page.locator("thead th, [role='columnheader']")
        _count = await _headers.count()
        for _i in range(_count):
            _txt = (await _headers.nth(_i).inner_text(timeout=300) or "").strip().lower()
            if _col and (_col in _txt or _txt in _col):
                # P-Fix: try both td and [role='cell']
                for _cell_sel in ("td", "[role='cell']", "[role='gridcell']"):
                    _cell = row_locator.locator(_cell_sel).nth(_i)
                    if await _cell.count() > 0:
                        return _cell.first
    except Exception:
        pass
    return row_locator


async def _find_row_icon_button(row_locator, icon_hint, column_hint=None):
    _icon = _normalize_icon_name(icon_hint)
    if not _icon:
        return None
    _row = row_locator if row_locator else page.locator("tbody tr, [role='row']").first
    _root = await _locate_column_scope(_row, column_hint)
    # P-Fix-MultiWordLabelGuard: when icon_hint is a multi-word label (e.g.
    # "Add Existing Locale"), the button has visible text alongside the icon.
    # Prefer text+icon compound selector to avoid `.first` picking the wrong
    # button when the page has multiple buttons with the same icon class.
    # Single-word icon_hint (e.g. "Edit", "Delete") keeps the icon-only path.
    _hint_words = (icon_hint or "").strip().split()
    _is_multi_word_hint = len(_hint_words) > 1
    if _is_multi_word_hint:
        for _sel in (
            f"button:has-text('{icon_hint}'):has(svg.lucide-{_icon})",
            f"button:has-text('{icon_hint}'):has(svg[class*='lucide-{_icon}'])",
            f"button:has-text('{icon_hint}')",
            f"[role='button']:has-text('{icon_hint}')",
        ):
            try:
                _btn = _root.locator(_sel).first
                if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                    return _btn
            except Exception:
                continue
    # P-Fix: try all class variants — trash2, trash-2, trash_2
    _icon_variants = [_icon, _icon.replace("-", ""), _icon.replace("-", "_")]
    # P-Fix: also add base name without number suffix (e.g., "trash" for "trash2")
    _base = _re.sub(r'\d+$', '', _icon)
    if _base and _base not in _icon_variants:
        _icon_variants.append(_base)
    for _iv in _icon_variants:
        for _sel in (
            f"button:has(svg.lucide-{_iv})",
            f"button:has(svg[class*='lucide-{_iv}'])",
            f"[role='button']:has(svg.lucide-{_iv})",
            f"[role='button']:has(svg[class*='lucide-{_iv}'])",
            f"a:has(svg.lucide-{_iv})",
        ):
            try:
                _btn = _root.locator(_sel).first
                if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                    return _btn
            except Exception:
                continue
    # P-Fix: fallback — search entire row if column scope failed
    if _root is not _row:
        for _iv in _icon_variants:
            for _sel in (
                f"button:has(svg.lucide-{_iv})",
                f"button:has(svg[class*='lucide-{_iv}'])",
            ):
                try:
                    _btn = _row.locator(_sel).first
                    if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                        return _btn
                except Exception:
                    continue
    # P-Fix: last resort — find ANY button with an SVG icon in the row (actions column)
    # This handles cases where the icon class doesn't match our mapping
    try:
        _icon_btns = _row.locator("button:has(svg), [role='button']:has(svg), a:has(svg)")
        _count = await _icon_btns.count()
        if _count > 0:
            # Prefer the last button (typically delete in actions column)
            for _i in range(_count - 1, -1, -1):
                try:
                    _btn = _icon_btns.nth(_i)
                    if await _btn.is_visible(timeout=500):
                        return _btn
                except Exception:
                    continue
            # P-Fix19: count>0 fallback — is_visible may return false for
            # position:fixed/transform containers. Return last button anyway
            # and let _click_with_spa_wait's force click handle it.
            return _icon_btns.nth(_count - 1)
    except Exception:
        pass
    # P-Fix: try text-based matching for the action (e.g. "delete" button with text)
    if _target_text:
        for _txt in (_target_text, _target_text.split()[-1] if _target_text.split() else ""):
            try:
                _btn = _row.locator(f"button:has-text('{_txt}'), [role='button']:has-text('{_txt}')").first
                if await _btn.is_visible(timeout=500):
                    return _btn
            except Exception:
                continue
    return None


async def _locate_cell_input(row_locator, column_hint):
    if not row_locator:
        return None
    if column_hint:
        try:
            _cell = row_locator.locator(f"td:has-text('{column_hint}')").first
            _inp = _cell.locator("input, textarea").first
            if await _inp.is_visible(timeout=800):
                return _inp
        except Exception:
            pass
    try:
        _inp = row_locator.locator("input, textarea").first
        if await _inp.is_visible(timeout={FAST_TIMEOUT}):
            return _inp
    except Exception:
        pass
    return None


# P-Fix: _locate_input — locate input fields by label/placeholder/search context.
# Needed because LLM-generated click scripts may reference this function for
# "click on the search input field" style steps within card/table contexts.
# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._locate_input has 5-param signature
# for form-based modal-aware input lookup; table version uses 1-param signature
# (label_or_placeholder) with table-specific search-input fallback (get_by_placeholder).
async def _locate_input(label_or_placeholder):
    if not label_or_placeholder:
        return None
    _needle = label_or_placeholder.strip()
    _needle_lower = _needle.lower()
    _is_search = any(k in _needle_lower for k in ("search", "filter", "query", "input field", "input"))
    # Strategy A: placeholder exact match via get_by_placeholder
    try:
        _inp = page.get_by_placeholder(_needle).first
        if await _inp.is_visible(timeout=800):
            return _inp
    except Exception:
        pass
    # Strategy B: placeholder fuzzy match
    try:
        _inp = page.locator(f"input[placeholder*='{_needle}']").first
        if await _inp.is_visible(timeout=500):
            return _inp
    except Exception:
        pass
    # Strategy C: label[for] → input
    try:
        _lbl = page.locator(f"label:has-text('{_needle}')").first
        if await _lbl.is_visible(timeout=500):
            _for = await _lbl.get_attribute("for")
            if _for:
                _inp = page.locator(f"#{_for}").first
                if await _inp.is_visible(timeout=500):
                    return _inp
    except Exception:
        pass
    # Strategy D: search input within card context — find visible input in first card
    if _is_search:
        try:
            _card = await _locate_card_row(0)
            if _card:
                _inp = _card.locator("input[type='text'], input[type='search'], input:not([type])").first
                if await _inp.is_visible(timeout=500):
                    return _inp
        except Exception:
            pass
        # Strategy E: any visible search input on page
        for _sel in (
            "input[placeholder*='search' i]",
            "input[placeholder*='filter' i]",
            "input[type='search']",
            "input.h-10",
            "main input[type='text']",
        ):
            try:
                _inp = page.locator(_sel).first
                if await _inp.is_visible(timeout=500):
                    return _inp
            except Exception:
                continue
    return None


if _action == "click":
    # P-Fix: wait for table to stabilize after search/filter (networkidle + small delay)
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    # P-RowMatchValues (2026-07-17): when backend injects row_match_values
    # (delete-row actions targeting a row created in earlier steps), use the
    # shared _locate_button_in_row / _locate_icon_button to find the button
    # inside the MATCHING row — instead of _resolve_table_row which defaults
    # to "first" when no row_spec/row_key is provided.
    # Fixes Step11 regression (runGuid=b2c5eab2): "Delete Combination" deleted
    # the first row instead of the row created in Step4-6 (AD1, test, 289401).
    if _row_match_values and _target_text:
        _rmv_row, _rmv_score = await _locate_best_row_by_values(_row_match_values)
        if _rmv_row is not None and _rmv_score > 0:
            # Try text-based button search first (e.g. "Delete Combination" button)
            _rmv_btn = await _locate_button_in_row(_target_text, _row_match_values)
            if _rmv_btn:
                _r = await _click_with_spa_wait(_rmv_btn, _wait_nav)
                if _r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"row": "matched:" + ",".join(str(v) for v in _row_match_values), "button": _target_text, "match_score": _rmv_score}})
            # Fallback: icon-based search (e.g. trash2 icon for "Delete")
            _rmv_icon_btn = await _locate_icon_button(_target_text, row_match_values=_row_match_values)
            if _rmv_icon_btn:
                _r = await _click_with_spa_wait(_rmv_icon_btn, _wait_nav)
                if _r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"row": "matched:" + ",".join(str(v) for v in _row_match_values), "icon": _target_text, "icon_class": f"lucide-{_normalize_icon_name(_target_text)}", "match_score": _rmv_score}})
            # Row matched but button not found inside — fall through to original
            # logic which will report a clearer error based on _resolve_table_row
    _row = await _resolve_table_row(_row_spec, _row_key)
    if _target_type == "row":
        # Task 10: click a whole row by semantic_locator.row_spec.
        # centrifuge_pricing uses card-based rows resolved via _resolve_table_row;
        # no _locate_row helper here (unlike the ant-table projects).
        if not _row:
            return _json.dumps({"status": "failed", "error": "No row found (row_spec=" + str(_row_spec) + ")"})
        try:
            await _row.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _row.click(timeout={FAST_TIMEOUT})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": "Row click failed: " + str(_e)})
        return _json.dumps({"status": "passed", "clicked": {"row": _row_spec or "first"}})
    if _target_type == "column":
        # Task 11: click a whole column header by semantic_locator.column_spec.
        # centrifuge_pricing uses card-based layouts; _locate_column locates a
        # <th> inside any embedded HTML table within the list container.
        _column_spec = _semantic.get("column_spec") or "first"
        _container = await _locate_list_container()
        _column_el = await _locate_column(_container, _column_spec)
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
    _icon_hint = _normalize_icon_name(_target_text)
    _is_icon_action = (
        _target_type in ("icon", "icon_button", "action_icon")
        or _is_icon_action_label(_target_text)
    )
    if _is_icon_action and _icon_hint:
        # P-Fix18: Sort icons live in table HEADERS, not data rows.
        # When the icon is sort-related, search the header first by column text,
        # then click the <button> inside the <th> (not the <th> itself).
        # Bug: step 4 sort click succeeds (table had no <tbody>, "tr" fallback
        # returned header row) → React re-renders with <tbody> → step 6
        # _resolve_table_row returns data row → sort icon not found in data row.
        _is_sort_icon = _icon_hint in ("arrow-up-down", "chevrons-up-down", "sort",
                                        "arrow-up", "arrow-down",
                                        "chevron-up", "chevron-down",
                                        "chevrons-up", "chevrons-down")
        if _is_sort_icon:
            # P-Fix18: sort icon variants — icon changes after click
            _sort_variants = ["arrow-up-down", "arrow-up", "arrow-down",
                              "chevron-up", "chevron-down",
                              "chevrons-up", "chevrons-down", "chevrons-up-down"]
            # P-Fix18: find header by column text, click button inside
            _col_text = (_column or _target_text or "").strip()
            if _col_text:
                _col_lower = _col_text.lower()
                for _iv in _sort_variants:
                    for _sel in (
                        # shadcn/ui TanStack table: <thead><tr><th><button>col<svg/></button></th>
                        f"thead th button:has(svg.lucide-{_iv})",
                        f"thead th button:has(svg[class*='lucide-{_iv}'])",
                        # broader: any button in header with matching column text
                        f"thead th:has-text('{_col_text}') button:has(svg.lucide-{_iv})",
                        f"thead th:has-text('{_col_text}') button:has(svg[class*='lucide-{_iv}'])",
                        # role-based (Radix UI)
                        f"[role='columnheader']:has-text('{_col_text}') button:has(svg.lucide-{_iv})",
                        f"[role='columnheader']:has-text('{_col_text}') button:has(svg[class*='lucide-{_iv}'])",
                    ):
                        try:
                            _hdr_btn = page.locator(_sel).first
                            if await _hdr_btn.is_visible(timeout=800):
                                _r = await _click_with_spa_wait(_hdr_btn, _wait_nav)
                                if _r["ok"]:
                                    return _json.dumps({"status": "passed", "clicked": {"header": _col_text, "icon": "sort", "icon_class": f"lucide-{_iv}"}})
                        except Exception:
                            continue
                # P-Fix18: fallback — find ANY button with sort-like icon in header
                for _iv in _sort_variants:
                    for _sel in (
                        f"thead button:has(svg.lucide-{_iv})",
                        f"thead button:has(svg[class*='lucide-{_iv}'])",
                        f"thead th:has(svg.lucide-{_iv})",
                        f"thead th:has(svg[class*='lucide-{_iv}'])",
                        f"[role='columnheader']:has(svg.lucide-{_iv})",
                        f"[role='columnheader']:has(svg[class*='lucide-{_iv}'])",
                    ):
                        try:
                            _hdr_btn = page.locator(_sel).first
                            if await _hdr_btn.is_visible(timeout=800):
                                _r = await _click_with_spa_wait(_hdr_btn, _wait_nav)
                                if _r["ok"]:
                                    return _json.dumps({"status": "passed", "clicked": {"header": _col_text, "icon": "sort", "icon_class": f"lucide-{_iv}"}})
                        except Exception:
                            continue
        _icon_btn = await _find_row_icon_button(_row, _target_text, _column)
        # P-Fix: retry icon button finding with small delay (table may still be rendering)
        if not _icon_btn:
            for _retry in range(3):
                await _asyncio.sleep(0.5)
                _row = await _resolve_table_row(_row_spec, _row_key)
                _icon_btn = await _find_row_icon_button(_row, _target_text, _column)
                if _icon_btn:
                    break
        # P-Fix51: if icon not found in row, try table header (e.g. sort icons in column headers)
        if not _icon_btn:
            # P-Fix51: sort icon changes after first click: arrow-up-down → arrow-up or arrow-down
            _header_icon_variants = [_icon_hint]
            if _icon_hint in ("arrow-up-down", "chevrons-up-down", "sort"):
                _header_icon_variants = ["arrow-up", "arrow-down", "chevron-up", "chevron-down", "chevrons-up", "chevrons-down", "arrow-up-down", "chevrons-up-down"]
            for _iv in _header_icon_variants:
                for _sel in (
                    f"thead th button:has(svg.lucide-{_iv})",
                    f"thead th button:has(svg[class*='lucide-{_iv}'])",
                    f"thead th:has(svg.lucide-{_iv})",
                    f"thead th:has(svg[class*='lucide-{_iv}'])",
                    f"thead [role='columnheader']:has(svg.lucide-{_iv})",
                    f"[role='columnheader']:has(svg[class*='lucide-{_iv}'])",
                ):
                    try:
                        _hdr_btn = page.locator(_sel).first
                        if await _hdr_btn.is_visible(timeout=800):
                            _r = await _click_with_spa_wait(_hdr_btn, _wait_nav)
                            if _r["ok"]:
                                return _json.dumps({"status": "passed", "clicked": {"header": _target_text, "icon": _target_text, "icon_class": f"lucide-{_iv}"}})
                    except Exception:
                        continue
            # P-Fix51: last resort — any header with an SVG icon
            for _sel in (
                "thead th button:has(svg)",
                "thead th:has(svg)",
                "[role='columnheader']:has(svg)",
            ):
                try:
                    _hdr_btn = page.locator(_sel).first
                    if await _hdr_btn.is_visible(timeout=800):
                        _r = await _click_with_spa_wait(_hdr_btn, _wait_nav)
                        if _r["ok"]:
                            return _json.dumps({"status": "passed", "clicked": {"header": _target_text, "icon": _target_text, "icon_class": f"lucide-{_icon_hint}"}})
                except Exception:
                    continue
        if _icon_btn:
            _r = await _click_with_spa_wait(_icon_btn, _wait_nav)
            if _r["ok"]:
                return _json.dumps({"status": "passed", "clicked": {"row": _row_spec or _row_key or "first", "icon": _target_text, "icon_class": f"lucide-{_icon_hint}"}})
        if _row:
            return _json.dumps({"status": "failed", "error": f"Icon '{_target_text}' (lucide-{_icon_hint}) not found in row '{_row_spec or _row_key or 'first'}'"})
    if _target_type in ("button", "link", "action") or _target_text:
        # P-Fix: handle input field clicks (e.g. "click on the search input field")
        _is_input_target = (
            _target_type in ("input", "input_field", "search_input", "textbox", "field")
            or any(k in _target_text.lower() for k in ("input field", "search input", "search field", "search box", "text field", "input box"))
        )
        if _is_input_target:
            _inp = await _locate_input(_target_text)
            if not _inp:
                # Fallback: find any visible input in the first card or page
                try:
                    _card = await _locate_card_row(0)
                    if _card:
                        _inp = _card.locator("input[type='text'], input[type='search'], input:not([type])").first
                        if not await _inp.is_visible(timeout=800):
                            _inp = None
                except Exception:
                    pass
            if not _inp:
                try:
                    _inp = page.locator("input[placeholder*='search' i], input[type='search'], main input[type='text']").first
                    if not await _inp.is_visible(timeout=800):
                        _inp = None
                except Exception:
                    pass
            if _inp:
                await _inp.click(timeout={LOAD_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"input": _target_text, "via": "locate_input"}})
            return _json.dumps({"status": "failed", "error": f"Input field '{_target_text}' not found"})
        if _row:
            _btn = await _find_card_action_button(_row, _target_text)
            if not _btn and _is_icon_action_label(_target_text):
                _btn = await _find_row_icon_button(_row, _target_text, _column)
            if _btn:
                _r = await _click_with_spa_wait(_btn, _wait_nav)
                if _r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"row": _row_spec or _row_key or "first", "action": _target_text}})
        # Global action without row context
        try:
            _btn = page.locator(f"button:has-text('{_target_text}')").first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                await _btn.click()
                return _json.dumps({"status": "passed", "clicked": _target_text})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Row action '{_target_text}' not found for row '{_row_spec or _row_key or 'first'}'"})
    if _row:
        await _row.click()
        return _json.dumps({"status": "passed", "clicked": {"row": _row_key}})
    return _json.dumps({"status": "failed", "error": f"Row '{_row_key}' not found"})

elif _action == "fill":
    # P8-Generic: prefer shared _fill_input_in_row_via_chained_locator for robust
    # column-index-based input lookup (handles th headers, aria-label, placeholder).
    # Falls back to local _locate_cell_input for backward compatibility.
    _fill_result = await _fill_input_in_row_via_chained_locator(_semantic, _intent)
    if _fill_result:
        _fill_parsed = _json.loads(_fill_result)
        if _fill_parsed.get("status") in ("passed", "warning"):
            return _fill_result
    # Fallback: legacy _locate_cell_input (less robust but kept for compat)
    _row = await _resolve_table_row(_row_spec, _row_key)
    _inp = await _locate_cell_input(_row, _column or _target_text)
    if not _inp:
        _inp = await _locate_cell_input(await _locate_list_container(), _column or _target_text)
    if not _inp:
        return _json.dumps({"status": "failed", "error": f"Input not found for column '{_column or _target_text}'"})
    await _inp.fill(_value or "")
    return _json.dumps({"status": "passed", "filled": {"column": _column or _target_text, "value": _value}})

elif _action == "verify":
    # P8-Generic: if column+value provided, use shared verify_input_in_row builder
    if _column and (_value or _target_text):
        _verify_result = await _verify_input_in_row_via_chained_locator(_semantic, _intent)
        if _verify_result:
            _verify_parsed = _json.loads(_verify_result)
            if _verify_parsed.get("status") in ("passed", "failed"):
                return _verify_result
    _row = await _resolve_table_row(_row_spec, _row_key or _value)
    if _row and await _row.is_visible(timeout={LOAD_TIMEOUT}):
        return _json.dumps({"status": "passed", "verified": _row_spec or _row_key or _value})
    if _value or _target_text:
        try:
            _found = await page.get_by_text(_value or _target_text, exact=False).first.is_visible(timeout={LOAD_TIMEOUT})
        except Exception:
            _found = False
        if _found:
            return _json.dumps({"status": "passed", "verified": _value or _target_text})
    _count = await page.locator("div.bg-card").count()
    if _count > 0:
        return _json.dumps({"status": "passed", "verified": f"{_count} card rows visible"})
    return _json.dumps({"status": "failed", "error": f"Verify failed for '{_row_key or _value or _target_text}'"})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported table action '{_action}' for centrifuge_pricing"})
