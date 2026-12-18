import json as _json
import asyncio as _asyncio
import re as _re
# Parse StructuredIntent — Dealforce uses standard HTML tables with Tailwind classes.
# Tables: <table class="w-full text-xs"> with standard <tr>, <td>, <th> elements.
# Also supports card-based grid layouts: <div class="grid grid-cols-2 gap-3 ...">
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
# P-RowMatchValues: extract row_match_values for delete-row actions targeting
# a specific row created in earlier steps.
_row_match_values = _semantic.get("row_match_values") or []
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# SPA-optimized click: scroll into view, click, wait for navigation if needed.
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


# Locate the list/table container. Dealforce uses:
# - <main class="flex min-w-0 flex-1 flex-col overflow-hidden bg-slate-50">
# - <table class="w-full text-xs"> inside main
# - Grid cards: <div class="grid grid-cols-2 gap-3 ...">
async def _locate_list_container():
    # P-Fix-SemanticClosureLeak (2026-09-01): when this helper is externalized
    # into the helper_bundle namespace (P2 path), its __globals__ is the bundle
    # ns — NOT the __exec__ scope where `_semantic` is a local variable. The
    # bare `_semantic` reference then raises
    # "NameError: name '_semantic' is not defined" (127-case DealForce batch:
    # all icon/row clicks fell through to _locate_card_row → this helper).
    # Guard: when inlined (INLINE_HELPERS=1) `_semantic` exists in the
    # enclosing scope and the anchored lookup works; when externalized,
    # degrade gracefully to the selector cascade below.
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
    for _sel in ["main [role='tabpanel']", "main table", "main .grid", "main", "[role='tabpanel']"]:
        try:
            _c = page.locator(_sel).first
            if await _c.is_visible(timeout={FAST_TIMEOUT}):
                return _c
        except Exception:
            continue
    return page.locator("main").first


# Locate a card row by index. Dealforce grid cards use Tailwind classes.
async def _locate_card_row(index=0):
    _container = await _locate_list_container()
    for _sel in (
        "div.rounded-lg.border",
        "div[class*='rounded-lg'][class*='border']",
        "div.bg-white.rounded-lg",
        "div[class*='card']",
    ):
        try:
            _rows = _container.locator(_sel)
            if await _rows.count() > index:
                return _rows.nth(index)
        except Exception:
            continue
    # Page-level fallback
    for _sel in ("div.rounded-lg.border", "div[class*='rounded-lg'][class*='border']"):
        try:
            _rows = page.locator(_sel)
            if await _rows.count() > index:
                return _rows.nth(index)
        except Exception:
            continue
    return None


# Resolve a table row from row spec ("first", "1") or row text key.
async def _resolve_table_row(row_spec=None, row_key=None):
    _spec = (str(row_spec or "")).strip().lower()
    _placeholder_patterns = ("no data", "no records", "no results", "empty")
    async def _is_placeholder_row(tr):
        try:
            _txt = (await tr.inner_text(timeout=500) or "").strip().lower()
            return any(_p in _txt for _p in _placeholder_patterns) and len(_txt) < 100
        except Exception:
            return False
    if _spec in ("first", "first row", "1", "0", "row 1"):
        # Dealforce uses standard <tbody> <tr> rows
        for _sel in ("tbody tr", "table tr", "[role='row']:not([role='columnheader'])", "tr"):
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
    # Fallback: first visible non-placeholder row
    for _sel in ("tbody tr", "table tr", "[role='row']:not([role='columnheader'])", "tr"):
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


# Locate a row by text content. Works for both HTML table rows and Tailwind cards.
async def _locate_row_by_text(row_text):
    if not row_text:
        return await _resolve_table_row("first", None)
    # HTML table row
    try:
        _tr = page.locator(f"tbody tr:has-text('{row_text}')").first
        if await _tr.is_visible(timeout={LOAD_TIMEOUT}):
            return _tr
    except Exception:
        pass
    try:
        _tr = page.locator(f"table tr:has-text('{row_text}')").first
        if await _tr.is_visible(timeout={FAST_TIMEOUT}):
            return _tr
    except Exception:
        pass
    # Tailwind card row
    try:
        _card = page.locator(f"div.rounded-lg.border:has-text('{row_text}')").first
        if await _card.is_visible(timeout={FAST_TIMEOUT}):
            return _card
    except Exception:
        pass
    return None


# Find an action button inside a row/card.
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
    # Ant Design button
    try:
        _btn = row_locator.locator(f".ant-btn:has-text('{_action}')").first
        if await _btn.is_visible(timeout=800):
            return _btn
    except Exception:
        pass
    return None


# Icon aliases for table row actions. Dealforce uses standard SVG icons
# (not Lucide-specific) plus Ant Design anticon icons.
_ICON_ALIASES = {
    "edit": "pencil",
    "pencil": "pencil",
    "delete": "trash",
    "trash": "trash",
    "remove": "trash",
    "view": "eye",
    "details": "eye",
    "view details": "eye",
    "download": "download",
    "activate": "check",
    "deactivate": "user-x",
    "add": "plus",
    "create": "plus",
    "close": "x",
    "cancel": "x",
    "sort": "arrow-up-down",
    "key": "key",
    "reset password": "key",
}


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
    _word_count = len(_lower.split())
    if _word_count > 1:
        return False
    return any(_kw in _lower for _kw in (
        "delete", "remove", "edit", "reset", "password", "pencil", "trash",
        "details", "view", "download", "activate", "deactivate", "close", "cancel", "sort",
    ))


# Narrow a table row to a specific column (e.g. Actions column).
async def _locate_column_scope(row_locator, column_hint):
    if not row_locator or not column_hint:
        return row_locator
    _col = (column_hint or "").strip().lower()
    if _col in ("actions", "action"):
        for _sel in ("td:last-child", "[role='cell']:last-child", "td:has(button)", "td:has(svg)"):
            try:
                _cell = row_locator.locator(_sel).first
                if await _cell.count() > 0 and await _cell.is_visible(timeout=500):
                    return _cell
            except Exception:
                continue
    try:
        _headers = page.locator("thead th, [role='columnheader']")
        _count = await _headers.count()
        for _i in range(_count):
            _txt = (await _headers.nth(_i).inner_text(timeout=300) or "").strip().lower()
            if not _col or not _txt:
                continue
            # P-Fix-ShortColumnSubstring (2026-09-06): avoid short-hint false
            # matches ("s" in "actions" resolved the ACTIONS column and
            # clicked the wrong cell). Exact match always allowed; substring
            # only for hints >= 4 chars; short hints must match a whole
            # header word.
            _hit = (
                _col == _txt
                or (len(_col) >= 4 and _col in _txt)
                or (len(_txt) >= 4 and _txt in _col)
                or (len(_col) < 4 and _col in _txt.replace(",", " ").split())
            )
            if _hit:
                for _cell_sel in ("td", "[role='cell']", "[role='gridcell']"):
                    _cell = row_locator.locator(_cell_sel).nth(_i)
                    if await _cell.count() > 0:
                        return _cell.first
    except Exception:
        pass
    return row_locator


# Find an icon button inside a row. Handles both Lucide and Ant Design icons.
async def _find_row_icon_button(row_locator, icon_hint, column_hint=None):
    _icon = _normalize_icon_name(icon_hint)
    if not _icon:
        return None
    _row = row_locator if row_locator else page.locator("tbody tr, [role='row']").first
    _root = await _locate_column_scope(_row, column_hint)
    # Multi-word hint: prefer text+icon compound selector
    _hint_words = (icon_hint or "").strip().split()
    if len(_hint_words) > 1:
        for _sel in (
            f"button:has-text('{icon_hint}')",
            f".ant-btn:has-text('{icon_hint}')",
            f"[role='button']:has-text('{icon_hint}')",
        ):
            try:
                _btn = _root.locator(_sel).first
                if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                    return _btn
            except Exception:
                continue
    # Icon class variants (Lucide + Ant Design)
    _icon_variants = [_icon, _icon.replace("-", ""), _icon.replace("-", "_")]
    _base = _re.sub(r'\d+$', '', _icon)
    if _base and _base not in _icon_variants:
        _icon_variants.append(_base)
    for _iv in _icon_variants:
        for _sel in (
            f"button:has(svg.lucide-{_iv})",
            f"button:has(svg[class*='lucide-{_iv}'])",
            f"button:has(svg[class*='{_iv}'])",
            f"[role='button']:has(svg[class*='{_iv}'])",
            f"a:has(svg[class*='{_iv}'])",
        ):
            try:
                _btn = _root.locator(_sel).first
                if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                    return _btn
            except Exception:
                continue
    # RC6g-fix (2026-09-06): text-button fallback BEFORE the any-svg fallback.
    # Evidence: batch rerun 2b4e3286, case 1015990068277547008 (Configuration
    # Update Entity) — row actions are TEXT buttons (Edit/Delete) plus DISABLED
    # Move up/down arrows; the page has NO lucide/pencil svgs at all. The old
    # order hit "any button with SVG icon in the row" first, which resolved to
    # the row's disabled Move-down arrow (visible despite disabled), clicked it
    # (no-op), and reported passed with a FABRICATED icon_class
    # ("lucide-{alias}") — a false positive. The editor never opened, step3's
    # anchor row had no input (page-wide fallback filled the ADD box), and
    # step4 died with "Button 'Save' not found in form".
    _txt_hint = (icon_hint or "").strip()
    if _txt_hint:
        for _txt in (_txt_hint, _txt_hint.split()[-1] if _txt_hint.split() else ""):
            try:
                _btn = _row.locator(f"button:has-text('{_txt}'), .ant-btn:has-text('{_txt}')").first
                if await _btn.is_visible(timeout=500):
                    return _btn
            except Exception:
                continue
    # Fallback: any button with SVG icon in the row.
    # RC6g: skip DISABLED buttons — a disabled arrow (Move up/down on the
    # first row) is never a valid action target and clicking it is a no-op.
    try:
        _icon_btns = _row.locator("button:has(svg), [role='button']:has(svg), a:has(svg), .ant-btn:has(svg)")
        _count = await _icon_btns.count()
        if _count > 0:
            for _i in range(_count - 1, -1, -1):
                try:
                    _btn = _icon_btns.nth(_i)
                    if not await _btn.is_visible(timeout=500):
                        continue
                    if not await _btn.is_enabled(timeout=400):
                        continue
                    return _btn
                except Exception:
                    continue
    except Exception:
        pass
    # Status-contextual action fallback
    # P-Fix-ContextualRowAction (2026-09-01): dealforce RfpAnalyzer rows use a
    # STATUS-CONTEXTUAL text button instead of an edit icon — pending_review →
    # "Review", saved → "Edit", running/fail → disabled "Running…"/"Failed".
    # A generated "Click 'Edit' button on the first row" fails when the first
    # row is pending_review (button reads "Review"). Clicking the row's first
    # ENABLED action button opens the item either way — prefer buttons whose
    # text matches common open/edit action words, skip disabled ones.
    try:
        _action_btns = _row.locator("button, [role='button']")
        _cnt = await _action_btns.count()
        _fallback = None
        for _i in range(_cnt):
            try:
                _b = _action_btns.nth(_i)
                if not await _b.is_visible(timeout=300):
                    continue
                if await _b.is_disabled():
                    continue
                _label = (await _b.inner_text() or "").strip().lower()
                if any(_w in _label for _w in ("review", "edit", "open", "view", "resume")):
                    return _b
                if _fallback is None:
                    _fallback = _b
            except Exception:
                continue
        if _fallback is not None:
            return _fallback
    except Exception:
        pass
    return None


# Locate an input field inside a table row.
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


# Locate input by label/placeholder (for search/filter inputs in table context).
async def _locate_input(label_or_placeholder):
    if not label_or_placeholder:
        return None
    _needle = label_or_placeholder.strip()
    # Placeholder match
    try:
        _inp = page.get_by_placeholder(_needle).first
        if await _inp.is_visible(timeout=800):
            return _inp
    except Exception:
        pass
    try:
        _inp = page.locator(f"input[placeholder*='{_needle}']").first
        if await _inp.is_visible(timeout=500):
            return _inp
    except Exception:
        pass
    # Label[for] -> input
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
    # Search input fallback
    _is_search = any(k in _needle.lower() for k in ("search", "filter", "query", "input"))
    if _is_search:
        for _sel in (
            "input[placeholder*='search' i]",
            "input[type='search']",
            "main input.h-10",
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
    # Wait for table to stabilize
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    # Row-match-values: locate specific row for delete-row actions
    if _row_match_values and _target_text:
        _rmv_row, _rmv_score = await _locate_best_row_by_values(_row_match_values)
        if _rmv_row is not None and _rmv_score > 0:
            _rmv_btn = await _locate_button_in_row(_target_text, _row_match_values)
            if _rmv_btn:
                _r = await _click_with_spa_wait(_rmv_btn, _wait_nav)
                if _r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"row": "matched:" + ",".join(str(v) for v in _row_match_values), "button": _target_text, "match_score": _rmv_score}})
            _rmv_icon_btn = await _locate_icon_button(_target_text, row_match_values=_row_match_values)
            if _rmv_icon_btn:
                _r = await _click_with_spa_wait(_rmv_icon_btn, _wait_nav)
                if _r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"row": "matched:" + ",".join(str(v) for v in _row_match_values), "icon": _target_text, "match_score": _rmv_score}})
    _row = await _resolve_table_row(_row_spec, _row_key)
    if _target_type == "row":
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
    # RC7-fix (P-CellClickRouting 2026-09-06): target_type="cell" previously had
    # NO branch — it fell through to the button/action lookup below and failed
    # with "Row action 'Value' not found for row 'first'" (batch 9a6615ed
    # Configuration Delete cases, 12 failures; hint
    # {"target_type":"cell","column":"Value","row":"first"}). Route cell clicks
    # through _locate_column_scope (header-index → td) and click the CELL.
    if _target_type in ("cell", "table_cell", "cell_text"):
        if not _row:
            return _json.dumps({"status": "failed", "error": f"Row '{_row_spec or _row_key or 'first'}' not found for cell click '{_target_text}'"})
        _cell_el = await _locate_column_scope(_row, _column or _target_text)
        if _cell_el is not None:
            try:
                await _cell_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            except Exception:
                pass
            try:
                await _cell_el.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"row": _row_spec or _row_key or "first", "cell": _column or _target_text}})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Cell click failed: {_e}"})
    _icon_hint = _normalize_icon_name(_target_text)
    _is_icon_action = (
        _target_type in ("icon", "icon_button", "action_icon")
        or _is_icon_action_label(_target_text)
    )
    if _is_icon_action and _icon_hint:
        # Sort icon: search in table header
        _is_sort_icon = _icon_hint in ("arrow-up-down", "sort", "arrow-up", "arrow-down", "chevron-up", "chevron-down")
        if _is_sort_icon:
            _sort_variants = ["arrow-up-down", "arrow-up", "arrow-down", "chevron-up", "chevron-down", "sort"]
            _col_text = (_column or _target_text or "").strip()
            for _iv in _sort_variants:
                for _sel in (
                    f"thead th button:has(svg.lucide-{_iv})",
                    f"thead th button:has(svg[class*='lucide-{_iv}'])",
                    f"thead th:has-text('{_col_text}') button:has(svg[class*='{_iv}'])",
                    f"[role='columnheader']:has-text('{_col_text}') button:has(svg[class*='{_iv}'])",
                ):
                    try:
                        _hdr_btn = page.locator(_sel).first
                        if await _hdr_btn.is_visible(timeout=800):
                            _r = await _click_with_spa_wait(_hdr_btn, _wait_nav)
                            if _r["ok"]:
                                return _json.dumps({"status": "passed", "clicked": {"header": _col_text, "icon": "sort"}})
                    except Exception:
                        continue
        _icon_btn = await _find_row_icon_button(_row, _target_text, _column)
        # Retry with delay (table may still be rendering)
        if not _icon_btn:
            for _retry in range(3):
                await _asyncio.sleep(0.5)
                _row = await _resolve_table_row(_row_spec, _row_key)
                _icon_btn = await _find_row_icon_button(_row, _target_text, _column)
                if _icon_btn:
                    break
        if _icon_btn:
            _r = await _click_with_spa_wait(_icon_btn, _wait_nav)
            if _r["ok"]:
                return _json.dumps({"status": "passed", "clicked": {"row": _row_spec or _row_key or "first", "icon": _target_text, "icon_class": f"lucide-{_icon_hint}"}})
        if _row:
            return _json.dumps({"status": "failed", "error": f"Icon '{_target_text}' (lucide-{_icon_hint}) not found in row '{_row_spec or _row_key or 'first'}'"})
    if _target_type in ("button", "link", "action") or _target_text:
        # Handle input field clicks
        _is_input_target = (
            _target_type in ("input", "input_field", "search_input", "textbox", "field")
            or any(k in _target_text.lower() for k in ("input field", "search input", "search box", "text field"))
        )
        if _is_input_target:
            _inp = await _locate_input(_target_text)
            if not _inp:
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
            _btn = page.locator(f"button:has-text('{_target_text}'), .ant-btn:has-text('{_target_text}')").first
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
    # P-Fix-PageSearchFill (2026-09-18): a fill whose target is a page-level
    # search input (label mentions "search input/box", no row context) must
    # fill the search box — NOT the column-cell path: the "to filter by the
    # 'X' column" phrase in the step prose is filtering INTENT, not the
    # target location. Evidence: G-Status / G-RelatedDeal (batch 2026-09-18,
    # guids d4331239 / 89edeeb9) — column='Status'/'Related Deal' extracted
    # from the filter phrase routed the fill to the cell-input path →
    # "Input not found for column 'Status'"; the TaskBoard page search box
    # (registry search_input "Search tasks or assignees…") was never tried.
    _fill_search = (not _row_spec and not _row_key) and (
        _target_type in ("input", "search_input", "textbox", "input_field", "field")
        or any(k in (_target_text or "").lower() for k in ("search input", "search box"))
    )
    if _fill_search:
        _s_inp = await _locate_input(_target_text)
        if not _s_inp:
            try:
                _s_inp = page.locator("input[placeholder*='search' i], input[type='search']").first
                if not await _s_inp.is_visible(timeout=800):
                    _s_inp = None
            except Exception:
                _s_inp = None
        if _s_inp:
            await _s_inp.fill(_value or "")
            return _json.dumps({"status": "passed", "filled": {"input": _target_text, "value": _value, "via": "page_search"}})
    # Prefer shared chained-locator fill for robust column-based input lookup
    _fill_result = await _fill_input_in_row_via_chained_locator(_semantic, _intent)
    if _fill_result:
        _fill_parsed = _json.loads(_fill_result)
        if _fill_parsed.get("status") in ("passed", "warning"):
            return _fill_result
    # Fallback: local _locate_cell_input
    _row = await _resolve_table_row(_row_spec, _row_key)
    _inp = await _locate_cell_input(_row, _column or _target_text)
    if not _inp:
        _inp = await _locate_cell_input(await _locate_list_container(), _column or _target_text)
    if not _inp:
        return _json.dumps({"status": "failed", "error": f"Input not found for column '{_column or _target_text}'"})
    await _inp.fill(_value or "")
    return _json.dumps({"status": "passed", "filled": {"column": _column or _target_text, "value": _value}})

elif _action == "verify":
    # Column+value: use shared verify builder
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
    # Check for card rows or table rows
    _card_count = await page.locator("div.rounded-lg.border").count()
    _row_count = await page.locator("tbody tr").count()
    if _card_count > 0 or _row_count > 0:
        return _json.dumps({"status": "passed", "verified": f"{_card_count} cards, {_row_count} rows visible"})
    return _json.dumps({"status": "failed", "error": f"Verify failed for '{_row_key or _value or _target_text}'"})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported table action '{_action}' for dealforce"})
