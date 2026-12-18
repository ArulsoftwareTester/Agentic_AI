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
# P-Fix-ContainerScopedLocate (2026-09-05): when the intent carries a
# container_anchor (e.g. an inline table edit row), scope element search to
# that container FIRST. Page-wide locators would otherwise match a same-label
# element outside the container (P2 evidence: edit-row fill hit the top ADD
# input, and the row's Save button was reported "not found in form" because
# it lives inside the table row).
_anchor = (_semantic.get("container_anchor")
           or _target.get("container_anchor")
           or _intent.get("container_anchor") or {})
if not isinstance(_anchor, dict):
    _anchor = {}

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# Dealforce forms use Tailwind CSS + standard HTML with some Ant Design components.
# networkidle ensures async form fields render after API data loads.
async def _wait_for_content_ready():
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass


# Locate form container. Dealforce uses standard <form> with Tailwind classes.
# Ant Design forms use .ant-form. Modal-scoped forms take priority.
async def _locate_form():
    for _sel in ["form", ".ant-form", "[role='dialog'] form", "[role='dialog'] .ant-form", "main form", "main"]:
        try:
            _f = page.locator(_sel).first
            if await _f.is_visible(timeout=800):
                return _f
        except Exception:
            continue
    return page.locator("main").first


# RC2-fix (P-SubmitOutcomeGate 2026-09-06): count visible validation-error
# indicators so a submit click can be gated by the DELTA (errors that appear
# BECAUSE of the click). Static red asterisks / helper texts exist before AND
# after the click, so the delta stays 0 (no false positive); real validation
# errors render on a rejected submit → delta > 0 → fail fast with the first
# error text instead of a misleading downstream "No data rows" failure.
# Evidence: batch 9a6615ed, 42 P1 failures — submit click dom_delta=10,
# no_effect=true (L1 warning MODAL_NOT_OPENED_BUT_CLICKED), creation silently
# skipped, then row verify failed with "No data rows found in table for
# filter match" (case 1015989920445108224).
async def _count_validation_errors():
    _n = 0
    for _sel in (
        ".ant-form-item-explain-error",
        "[role='alert']",
        ".ant-message-error", ".ant-notification-notice-error",
        ".el-form-item__error", ".el-message--error",
        ".text-red-500", ".text-red-600", ".text-red-400",
    ):
        try:
            _n += await page.locator(_sel).count()
        except Exception:
            continue
    return _n


async def _first_validation_error_text():
    for _sel in (
        "[role='alert']:visible",
        ".ant-form-item-explain-error:visible",
        ".text-red-500:visible", ".text-red-600:visible",
    ):
        try:
            _loc = page.locator(_sel)
            if await _loc.count() > 0:
                _txt = (await _loc.first.inner_text(timeout=400) or "").strip()
                if _txt:
                    return _txt
        except Exception:
            continue
    return ""


# P-Fix-EnabledRace (2026-09-09): React re-enables the submit asynchronously
# after the last field's validation settles. A one-shot is_enabled() probe
# raced that flip — identical-content NewDeal P10 submits passed/failed
# ~50/50 interleaved (batch d41e06c4 00:36-00:45: Headcount FAIL :38:46 →
# Geography PASS :38:49 → Duration FAIL :40:40). Poll briefly before
# declaring the button disabled; genuinely-invalid forms still fail fast.
async def _wait_until_enabled(_btn, _polls=16, _interval_s=0.15):
    for _ in range(_polls):
        try:
            if await _btn.is_enabled():
                return True
        except Exception:
            pass
        await _asyncio.sleep(_interval_s)
    return False


# RC2-fix: shared post-submit gate. Returns a failed-result JSON string when
# validation errors appeared because of the click, else None (submit may have
# succeeded — downstream steps/verdict continue).
async def _submit_validation_gate(_btn_label, _err_before):
    try:
        await _asyncio.sleep(0.5)
        _err_after = await _count_validation_errors()
    except Exception:
        return None
    if _err_after > _err_before:
        _first_err = ""
        try:
            _first_err = await _first_validation_error_text()
        except Exception:
            _first_err = ""
        _diag = f"validation errors {_err_before} -> {_err_after}"
        if _first_err:
            _diag += f", first: '{_first_err[:140]}'"
        return _json.dumps({
            "status": "failed",
            "error": f"Submit '{_btn_label}' rejected by form validation ({_diag})",
            "validation_error": _first_err,
        })
    return None


# Locate input by label or placeholder. Uses lazy scoring:
# Phase 1: collect candidates (no early return)
# Phase 2: 0 candidates -> None; 1 candidate -> return; 2+ -> score by priority
async def _locate_input(label_or_placeholder):
    if not label_or_placeholder:
        return None

    _candidates = []
    _needle = (label_or_placeholder or "").strip()

    # Strategy 0: page.get_by_label (Playwright semantic API)
    try:
        _inp = page.get_by_label(_needle, exact=True).first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "get_by_label"))
    except Exception:
        pass

    # Strategy A: label[for] -> #inputId
    try:
        _lbl = page.locator(f"label:has-text('{_needle}')").first
        if await _lbl.is_visible(timeout=500):
            _for = await _lbl.get_attribute("for")
            if _for:
                _inp = page.locator(f"#{_for}").first
                if await _inp.is_visible(timeout=500):
                    _candidates.append((_inp, "label_for"))
            if not _for:
                # label wrapping input (common in Tailwind forms)
                _inner_loc = _lbl.locator("input, textarea, select")
                if await _inner_loc.count() > 0:
                    _inner_inp = _inner_loc.first
                    if await _inner_inp.is_visible(timeout=500):
                        _candidates.append((_inner_inp, "label_ancestor"))
                else:
                    # sibling input — also <select> (native dropdown) and
                    # inputs/selects wrapped ONE level deep (e.g. Tailwind
                    # <div class="relative"><input role="combobox">…</div>).
                    # Evidence: live NewDeal form — 'Account / Client *' input
                    # sits inside a sibling wrapper div; Practice/Geography/
                    # Tier are sibling native <select> (probe 2026-09-04).
                    _sib_loc = _lbl.locator("xpath=following-sibling::input[1] | following-sibling::textarea[1] | following-sibling::select[1] | following-sibling::*[1]//input[1] | following-sibling::*[1]//select[1]")
                    if await _sib_loc.count() > 0:
                        _sib_inp = _sib_loc.first
                        if await _sib_inp.is_visible(timeout=500):
                            _candidates.append((_sib_inp, "label_sibling"))
    except Exception:
        pass

    # Strategy B: get_by_placeholder
    try:
        _inp = page.get_by_placeholder(_needle).first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "get_by_placeholder"))
    except Exception:
        pass

    # Strategy C: placeholder fuzzy match
    try:
        _inp = page.locator(f"input[placeholder*='{_needle}']").first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "placeholder_fuzzy"))
    except Exception:
        pass

    # Strategy D: Ant Design form item
    try:
        _inp = page.locator(f".ant-form-item-label:has-text('{_needle}') ~ .ant-form-item-control input").first
        if await _inp.is_visible(timeout=500):
            _candidates.append((_inp, "ant_form_item"))
    except Exception:
        pass

    # Strategy E: search input (Dealforce search boxes)
    _is_search = any(k in _needle.lower() for k in ("search", "filter", "query"))
    if _is_search:
        for _sel in ("input[placeholder*='search' i]", "input[type='search']", "main input.h-10"):
            try:
                _inp = page.locator(_sel).first
                if await _inp.is_visible(timeout=500):
                    _candidates.append((_inp, "search_input"))
            except Exception:
                pass

    # Phase 2: score by priority
    if not _candidates:
        return None
    if len(_candidates) == 1:
        return _candidates[0][0]

    _priority = {
        "get_by_label": 0, "label_for": 1, "label_ancestor": 2, "label_sibling": 3,
        "get_by_placeholder": 4, "ant_form_item": 5, "search_input": 6, "placeholder_fuzzy": 7,
    }
    _candidates.sort(key=lambda c: _priority.get(c[1], 99))
    return _candidates[0][0]


# ── Container-scoped locators (P-Fix-ContainerScopedLocate) ────────────────
async def _first_visible_row(reverse=False):
    """RC6b (P-InlineEditAnchor): pick the first (or last) visible
    non-placeholder <tr>. Placeholder rows ("No data", "No records") must be
    skipped so the anchor never resolves to the empty-state row."""
    for _sel in ("tbody tr", "table tr", "[role='row']:not([role='columnheader'])", "tr"):
        try:
            _rows = page.locator(_sel)
            _cnt = await _rows.count()
            _idxs = range(min(_cnt, 20)) if not reverse else range(min(_cnt, 20) - 1, -1, -1)
            for _i in _idxs:
                _tr = _rows.nth(_i)
                try:
                    if not await _tr.is_visible(timeout=300):
                        continue
                    _txt = (await _tr.inner_text(timeout=300) or "").strip().lower()
                except Exception:
                    continue
                if _txt and len(_txt) < 100 and any(
                    _p in _txt for _p in ("no data", "no records", "no results", "empty")
                ):
                    continue
                return _tr
        except Exception:
            continue
    return None


async def _anchor_scope(_anchor=None):
    """Resolve the container_anchor dict to a visible Playwright scope.

    RC-fix (2026-09-06): _anchor is a PARAMETER, not a script global. Under
    P2 helper externalization the helper's __globals__ is the shared bundle
    namespace, where the per-step script variable `_anchor` (parsed from the
    intent JSON header) does not exist — the previous global reference raised
    "name '_anchor' is not defined" inside the helper. Callers (which run in
    the script namespace) pass it explicitly.

    Priority: row > fieldset > section > card > container > heading.
    Returns None when no anchor text exists or no container is visible —
    callers fall back to page-wide locators.

    RC6b (P-InlineEditAnchor): positional row values ("first", "last", "1",
    "row 1") resolve to the first/last visible non-placeholder <tr> —
    has-text('first') would never match a real row, so inline-edit anchors
    carrying a positional row identity (P2 "Click 'Edit' on the first row")
    previously degraded to page-wide search.
    """
    if not isinstance(_anchor, dict) or not _anchor:
        return None
    _row_txt = (_anchor.get("row") or "").strip()
    if _row_txt:
        _norm = _row_txt.lower()
        if _norm in ("first", "first row", "1", "row 1", "0", "top"):
            _el = await _first_visible_row(reverse=False)
            if _el is not None:
                return _el
        elif _norm in ("last", "last row", "bottom"):
            _el = await _first_visible_row(reverse=True)
            if _el is not None:
                return _el
        else:
            try:
                _loc = page.locator(f"tr:has-text('{_row_txt}')")
                if await _loc.count() > 0:
                    # Inline edit rows duplicate the static row — the editable
                    # clone renders after the original, so prefer the LAST match.
                    _el = _loc.last
                    if await _el.is_visible(timeout=500):
                        return _el
            except Exception:
                pass
    _pairs = (
        ("fieldset", _anchor.get("fieldset")),
        ("section", _anchor.get("section")),
        ("div", _anchor.get("card")),
        ("div", _anchor.get("container")),
    )
    for _tag, _txt in _pairs:
        _txt = (_txt or "").strip()
        if not _txt:
            continue
        try:
            _loc = page.locator(f"{_tag}:has-text('{_txt}')")
            if await _loc.count() == 0:
                continue
            _el = _loc.first
            if await _el.is_visible(timeout=500):
                return _el
        except Exception:
            continue
    _heading = (_anchor.get("heading") or "").strip()
    if _heading:
        for _sel in (
            f"div:has(h2:text-is('{_heading}'))",
            f"div:has(h3:text-is('{_heading}'))",
            f"tr:has-text('{_heading}')",
        ):
            try:
                _el = page.locator(_sel).first
                if await _el.is_visible(timeout=500):
                    return _el
            except Exception:
                continue
    return None


async def _locate_input_in_anchor(label_text="", _anchor=None):
    """Find an editable input inside the container_anchor scope.

    Label/placeholder matching first (when known), then the first visible
    editable input in the container. Returns None when no anchor container
    resolves or nothing matches — caller falls back to page-wide search.
    RC-fix: _anchor passed explicitly (P2 externalization — see _anchor_scope).
    """
    _scope = await _anchor_scope(_anchor)
    if _scope is None:
        return None
    _lt = (label_text or "").strip()
    if _lt:
        for _sel in (
            f"input[placeholder*='{_lt}' i]",
            f"textarea[placeholder*='{_lt}' i]",
            f"input[aria-label*='{_lt}' i]",
            f"label:has-text('{_lt}') input",
            f"label:has-text('{_lt}') textarea",
        ):
            try:
                _cand = _scope.locator(_sel)
                if await _cand.count() > 0:
                    _el = _cand.first
                    if await _el.is_visible(timeout=400):
                        return _el
            except Exception:
                continue
    try:
        _all = _scope.locator("input, textarea")
        _n = await _all.count()
        for _i in range(min(_n, 8)):
            _el = _all.nth(_i)
            _t = (await _el.get_attribute("type") or "").lower()
            if _t in ("hidden", "submit", "button", "checkbox", "radio", "file"):
                continue
            if await _el.is_visible(timeout=400):
                return _el
    except Exception:
        pass
    return None


async def _locate_button_in_anchor(button_text="", _anchor=None):
    """Find a button-like element inside the container_anchor scope.

    RC6e-fix (2026-09-06): two changes, both evidence-backed by the 6-case
    rerun (runGuids a4e0fa2d / f7225182, TaskBoard Update Entity):
      1. Modal priority — when the previous step (row Edit click) opened a
         dialog, the anchor row's buttons are aria-hidden behind the overlay:
         row-scoped "button:visible" RESOLVED to the row Edit button but the
         click burned 30s on actionability timeout ("Save Task" never lives
         in the row). Search a visible [role='dialog']/.ant-modal FIRST.
      2. No generic fallback when a label was requested — the old
         "button:visible" fallback inside the row returned an arbitrary row
         button (Edit) whenever the labeled button was absent, i.e. the
         "Save Task mis-clicks Edit" family. With a label, return None on
         no-match so the caller's page-wide _locate_button cascade runs.
    """
    _bt = (button_text or "").strip()
    # 1) Modal/dialog priority: a visible dialog covers the anchor row.
    try:
        _dlg = page.locator("[role='dialog']:visible, .ant-modal:visible").first
        if await _dlg.is_visible(timeout=400):
            if _bt:
                try:
                    _db = _dlg.locator(f"button:has-text('{_bt}')").first
                    if await _db.is_visible(timeout=400):
                        return _db
                except Exception:
                    pass
            else:
                try:
                    _db = _dlg.locator("button:visible").first
                    if await _db.is_visible(timeout=400):
                        return _db
                except Exception:
                    pass
    except Exception:
        pass
    # 2) Anchor row scope.
    _scope = await _anchor_scope(_anchor)
    if _scope is None:
        return None
    _sels = [f"button:has-text('{_bt}')"] if _bt else [
        "button:visible", "[role='button']:visible",
    ]
    for _sel in _sels:
        try:
            _cand = _scope.locator(_sel)
            _n = await _cand.count()
            for _i in range(min(_n, 5)):
                _el = _cand.nth(_i)
                if await _el.is_visible(timeout=400):
                    return _el
        except Exception:
            continue
    return None


# Locate combobox/dropdown trigger. Dealforce uses Ant Design select and
# Tailwind-styled dropdowns. Ant Design: .ant-select-selector
async def _locate_combobox(label_text):
    _label_text = (label_text or "").strip()
    _scopes = []
    for _sel in ("[role='dialog']:visible", ".ant-modal:visible", "main", "body"):
        try:
            _loc = page.locator(_sel).first
            if await _loc.is_visible(timeout=500):
                _scopes.append(_loc)
        except Exception:
            continue
    if not _scopes:
        _scopes = [page]

    for _scope in _scopes:
        # Ant Design select
        try:
            _selects = _scope.locator(".ant-select")
            _sc = await _selects.count()
            if _sc == 1:
                _trigger = _selects.first
                if await _trigger.is_visible(timeout={FAST_TIMEOUT}):
                    return _trigger
            elif _sc > 1 and _label_text:
                _esc_label = _label_text.replace("'", "\\'")
                for _css_sel in (
                    f"label:has-text('{_esc_label}') ~ .ant-select",
                    f".ant-form-item-label:has-text('{_esc_label}') ~ .ant-form-item-control .ant-select",
                ):
                    try:
                        _trigger = _scope.locator(_css_sel).first
                        if await _trigger.is_visible(timeout=800):
                            return _trigger
                    except Exception:
                        continue
        except Exception:
            pass

        # Standard combobox (role=combobox)
        try:
            _comboboxes = _scope.locator("button[role='combobox'], [role='combobox']")
            _cb_count = await _comboboxes.count()
            if _cb_count == 1:
                _trigger = _comboboxes.first
                if await _trigger.is_visible(timeout={FAST_TIMEOUT}):
                    return _trigger
            elif _cb_count > 1 and _label_text:
                # P-Fix-ScopedCombobox (2026-09-07): multi-combobox pages made
                # the count==1 gate useless and fell through to "Input not
                # found". Scope by the field label instead.
                # Evidence: live NewDeal intake — 'Account / Client *' is a
                # search-combobox input[role=combobox] (aria-label="Client
                # (Codename)", options are custom BUTTON list) while other
                # fields add page-wide role=combobox matches; batch c740d813
                # 18 cases failed "Input 'Account / Client *' not found".
                _esc_lbl = _label_text.replace("'", "\\'")
                for _css in (
                    f"div:has(> label:has-text('{_esc_lbl}')) [role='combobox']",
                    f"label:has-text('{_esc_lbl}') ~ * [role='combobox']",
                    f"div:has(> label:has-text('{_esc_lbl}')) input[type='text']",
                ):
                    try:
                        _tr = _scope.locator(_css).first
                        if await _tr.is_visible(timeout=600):
                            return _tr
                    except Exception:
                        continue
        except Exception:
            pass

        # Native <select> fallback
        if _label_text:
            _esc_label = _label_text.replace("'", "\\'")
            for _sel in (
                f"label:has-text('{_esc_label}') ~ select",
                f"select[aria-label*='{_esc_label}' i]",
            ):
                try:
                    _sel_el = _scope.locator(_sel).first
                    if await _sel_el.is_visible(timeout=500):
                        return _sel_el
                except Exception:
                    continue
    return None


# RC4-fix (P-DatePickerFill 2026-09-06): batch 9a6615ed New Deal form cases
# (21 failures) — "Input 'RFP Deadline *' not found": the field is a DATE
# PICKER, invisible to both _locate_input (no matching <input>) and
# _locate_combobox (which matches .ant-select / role=combobox only).
# Supports: antd .ant-picker (type into inner input + Enter), native
# <input type='date'>, and shadcn/React calendar triggers (button with
# calendar icon → click matching day cell in the popover).
async def _locate_date_picker(label_text):
    _lbl = (label_text or "").replace("*", "").strip()
    _scopes = []
    for _sel in ("[role='dialog']:visible", ".ant-modal:visible", "main", "body"):
        try:
            _loc = page.locator(_sel).first
            if await _loc.is_visible(timeout=400):
                _scopes.append(_loc)
        except Exception:
            continue
    if not _scopes:
        _scopes = [page]
    for _scope in _scopes:
        # Native date input labeled by the field label
        if _lbl:
            for _sel in (
                f"input[type='date'][aria-label*='{_lbl}' i]",
                f"label:has-text('{_lbl}') ~ input[type='date']",
                f".ant-form-item:has(.ant-form-item-label:has-text('{_lbl}')) input[type='date']",
            ):
                try:
                    _nat = _scope.locator(_sel).first
                    if await _nat.is_visible(timeout=400):
                        return _nat
                except Exception:
                    continue
        # antd picker scoped by form-item label
        if _lbl:
            for _sel in (
                f".ant-form-item:has(.ant-form-item-label:has-text('{_lbl}')) .ant-picker",
                f"label:has-text('{_lbl}') ~ .ant-picker",
                f"div:has(> label:has-text('{_lbl}')) .ant-picker",
            ):
                try:
                    _ap = _scope.locator(_sel).first
                    if await _ap.is_visible(timeout=400):
                        return _ap
                except Exception:
                    continue
        # shadcn / generic calendar-icon trigger scoped by form item or label row
        # P-Fix-ReadonlyCalendarPick (2026-09-09): Dealforce uses a bare
        # aria-label='Pick date' button whose svg has NO calendar class —
        # svg[class*='calendar'] never matched (probe _tmp_probe_rfp_calendar2.json).
        for _sel in (
            f"[data-slot='form-item']:has(label:has-text('{_lbl}')) button:has(svg[class*='calendar'])" if _lbl else "",
            f"div:has(> label:has-text('{_lbl}')) button:has(svg[class*='calendar'])" if _lbl else "",
            f"div:has(> label:has-text('{_lbl}')) button[aria-label*='date' i]" if _lbl else "",
            "[role='dialog']:visible button:has(svg[class*='calendar'])",
            "button:has(svg[class*='calendar'])",
            "button[aria-label*='pick date' i]",
        ):
            if not _sel:
                continue
            try:
                _btns = _scope.locator(_sel)
                _bc = await _btns.count()
                if _bc == 1 and await _btns.first.is_visible(timeout=400):
                    return _btns.first
                if _bc > 1 and _lbl:
                    # nearest trigger inside the label's form row
                    _near = _scope.locator(
                        f"label:has-text('{_lbl}')").first.locator(
                        "xpath=following::button[svg or contains(@class,'calendar')][1]")
                    if await _near.count() > 0 and await _near.first.is_visible(timeout=400):
                        return _near.first
            except Exception:
                continue
    return None


def _parse_day_number(value):
    _parts = [p for p in (value or "").replace("/", "-").split("-") if p.strip().isdigit()]
    for _p in reversed(_parts):
        _n = int(_p)
        if 1 <= _n <= 31:
            return str(_n)
    return ""


def _parse_ymd(value):
    """Parse yyyy/mm/dd | yyyy-mm-dd | mm/dd/yyyy -> (year, month, day)."""
    _s = (value or "").strip().replace("-", "/")
    _parts = [p for p in _s.split("/") if p.strip().isdigit()]
    if len(_parts) != 3:
        return None
    _a, _b, _c = (int(p) for p in _parts)
    if _a >= 1000:
        return (_a, _b, _c)
    if _c >= 1000:
        return (_c, _a, _b)
    return None


async def _fill_date_value(trigger, value):
    """Fill a date picker trigger. Returns dict(ok=bool, via=..., captured=...)."""
    _val = (value or "").strip()
    # 1) Native <input type='date'>
    try:
        _tag = (await trigger.evaluate("e => e.tagName.toLowerCase()") or "").strip()
    except Exception:
        _tag = ""
    if _tag == "input":
        try:
            _ro = await trigger.get_attribute("readonly", timeout=300)
        except Exception:
            _ro = None
        if _ro is None:
            try:
                await trigger.fill(_val)
                _shown = (await trigger.input_value(timeout=500)) or ""
                return {"ok": _shown == _val, "via": "native_date_input", "captured": _shown}
            except Exception:
                return {"ok": False, "via": "native_date_input", "captured": ""}
        # P-Fix-ReadonlyCalendarPick (2026-09-09): readonly input — clicking it
        # opens the calendar popup, fall through to the calendar path below.
    # 2) antd picker: click → type into inner input → Enter
    try:
        _inp = trigger.locator("input").first
        if await _inp.count() > 0:
            await trigger.click()
            await _asyncio.sleep(0.3)
            await _inp.fill(_val)
            await page.keyboard.press("Enter")
            await _asyncio.sleep(0.4)
            _shown = (await _inp.input_value(timeout=500)) or ""
            if _shown and (_val in _shown or _shown in _val):
                return {"ok": True, "via": "antd_picker_input", "captured": _shown}
            # panel may still be open — close it
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass
    except Exception:
        pass
    # 3) Calendar popover: click trigger, navigate months, click the day cell.
    # P-Fix-ReadonlyCalendarPick (2026-09-09, probe _tmp_probe_rfp_calendar2.json):
    # the Dealforce popup is a plain `div.absolute.z-20` with NO calendar-ish
    # class, a `<span>September 2026</span>` header and bare `>` / `<` text
    # nav buttons — every [class*='calendar'] day-cell selector missed, and
    # the popup stayed on the current month (target 2026/12 vs September: no
    # day-31 cell exists). Replaced the dead selector cascade with a
    # structural JS fill: find the popup by (month header + >=28 day buttons),
    # navigate months via header delta, click the enabled target day.
    try:
        await trigger.click()
        await _asyncio.sleep(0.5)
        _ymd = _parse_ymd(_val)
        if not _ymd:
            return {"ok": False, "via": "calendar_month_nav_day", "captured": "",
                    "error": f"unparseable date value '{_val}'"}
        _y, _m, _d = _ymd
        _js_res = await page.evaluate(
            """
            async (args) => {
              const [ty, tm, td] = args;
              const MONTHS = ['january','february','march','april','may','june',
                              'july','august','september','october','november','december'];
              const sleep = ms => new Promise(r => setTimeout(r, ms));
              const isDayBtn = b => /^\\d{1,2}$/.test((b.textContent || '').trim());
              function findPopup() {
                for (const c of document.querySelectorAll('div')) {
                  const st = getComputedStyle(c);
                  if (st.position !== 'absolute' && st.position !== 'fixed') continue;
                  const txt = (c.innerText || '').toLowerCase();
                  if (!MONTHS.some(mo => txt.includes(mo))) continue;
                  const n = [...c.querySelectorAll('button')].filter(isDayBtn).length;
                  if (n >= 28) return c;
                }
                return null;
              }
              function headerOf(p) {
                const span = p.querySelector('span');
                const txt = (((span && span.textContent) || p.innerText) || '').trim().toLowerCase();
                const mi = MONTHS.findIndex(mo => txt.includes(mo));
                let yr = 0;
                for (const tok of txt.split(/\\s+/)) {
                  const v = parseInt(tok, 10);
                  if (v >= 1900 && v <= 2999) { yr = v; break; }
                }
                return {mi, yr};
              }
              let popup = findPopup();
              if (!popup) return {ok: false, error: 'calendar popup not found after trigger click'};
              let guard = 0;
              while (guard++ < 48) {
                const h = headerOf(popup);
                if (h.mi < 0 || !h.yr) return {ok: false, error: 'cannot read calendar header'};
                const delta = (ty - h.yr) * 12 + (tm - 1 - h.mi);
                if (delta === 0) break;
                const want = delta > 0 ? '>' : '<';
                const nav = [...popup.querySelectorAll('button')]
                  .find(b => (b.textContent || '').trim() === want);
                if (!nav) return {ok: false, error: 'calendar nav button ' + want + ' not found'};
                nav.click();
                await sleep(180);
                popup = findPopup() || popup;
              }
              if (guard >= 48) return {ok: false, error: 'month navigation exceeded 48 steps'};
              const target = [...popup.querySelectorAll('button')]
                .find(b => (b.textContent || '').trim() === String(td));
              if (!target) return {ok: false, error: 'day cell ' + td + ' not found in target month'};
              if (target.disabled) return {ok: false, error: 'day cell ' + td + ' is disabled (date in the past?)'};
              target.click();
              await sleep(250);
              return {ok: true};
            }
            """,
            [_y, _m, _d],
        )
        _captured = ""
        try:
            if _tag == "input":
                _captured = (await trigger.input_value(timeout=800)) or ""
            else:
                # button trigger: the committed value lives in the sibling
                # input (probe 3 path B: day click worked, button itself has
                # no text — read the preceding input, not the trigger).
                for _csel in ("xpath=preceding-sibling::input[1]",
                              "xpath=preceding::input[1]"):
                    try:
                        _cel = trigger.locator(_csel).first
                        if await _cel.count() > 0:
                            _captured = (await _cel.input_value(timeout=800)) or ""
                            if _captured:
                                break
                    except Exception:
                        continue
        except Exception:
            pass
        if isinstance(_js_res, dict) and _js_res.get("ok"):
            _expect = f"{_y:04d}/{_m:02d}/{_d:02d}"
            _ok = (bool(_captured) and _captured.strip() not in ("", "yyyy/mm/dd")
                   and (_expect in _captured or _val in _captured))
            return {"ok": _ok, "via": "calendar_month_nav_day", "captured": _captured,
                    "error": "" if _ok else f"day clicked but captured '{_captured}' != expected '{_expect}'"}
        _err = ""
        if isinstance(_js_res, dict):
            _err = str(_js_res.get("error") or "calendar fill failed")
        return {"ok": False, "via": "calendar_month_nav_day", "captured": _captured,
                "error": _err[:200]}
    except Exception as _e:
        return {"ok": False, "via": "calendar_month_nav_day", "captured": "",
                "error": str(_e)[:200]}


# Select an option from a dropdown. Handles Ant Design and standard listbox.
async def _select_combobox_option(option_text):
    if not option_text:
        return False
    # Exact match first
    for _sel in [
        f"[role='listbox'] [role='option']:text-is('{option_text}')",
        f".ant-select-item-option[title='{option_text}']",
        f".ant-select-item-option:has-text('{option_text}')",
        f"[role='option']:text-is('{option_text}')",
    ]:
        try:
            _opt = page.locator(_sel).first
            if await _opt.is_visible(timeout={FAST_TIMEOUT}):
                await _opt.click()
                return True
        except Exception:
            continue
    # Contains match
    for _sel in [
        f"[role='listbox'] [role='option']:has-text('{option_text}')",
        f".ant-select-item-option:has-text('{option_text}')",
        f"[role='option']:has-text('{option_text}')",
    ]:
        try:
            _opt = page.locator(_sel).first
            if await _opt.is_visible(timeout={FAST_TIMEOUT}):
                await _opt.click()
                return True
        except Exception:
            continue
    return False


async def _select_first_combobox_option():
    """Select first available option, skipping placeholder/wildcard options."""
    _skip_keywords = ("all", "any", "none", "select...", "choose...")
    try:
        await page.wait_for_selector("[role='listbox'], .ant-select-dropdown", timeout=3000)
    except Exception:
        pass
    for _sel in ("[role='listbox'] [role='option']", ".ant-select-item-option", "[role='option']"):
        try:
            _opts = page.locator(_sel)
            _count = await _opts.count()
            for _i in range(min(_count, 20)):
                _el = _opts.nth(_i)
                if await _el.is_visible(timeout=300):
                    _txt = (await _el.inner_text(timeout=300) or "").strip()
                    if any(_k in _txt.lower() for _k in _skip_keywords):
                        continue
                    await _el.click()
                    return _txt
        except Exception:
            pass
    return None


# P-Fix-SearchComboboxSuggestionPick (2026-09-09): a search-style combobox
# input (e.g. NewDeal 'Account / Client *') only commits React form state
# when a SUGGESTION ROW is picked — typing alone leaves the form invalid and
# the submit button permanently disabled (11 batch failures). Probe evidence
# (_tmp_probe_newdeal_submit5/6.json): waiting for [role='option'] times out
# because rows are plain BUTTONs inside a custom absolute dropdown
# (div[class*='absolute'][class*='z-30']); after a row click the input value
# becomes the option name, the submit button enables and navigation succeeds.
async def _is_search_combobox_input(_inp):
    """Cheap gate: does this input behave like a (search) combobox?"""
    for _attr in ("role", "aria-autocomplete", "aria-expanded", "aria-controls"):
        try:
            if (await _inp.get_attribute(_attr, timeout=300) or "").strip():
                return True
        except Exception:
            continue
    try:
        if "search" in ((await _inp.get_attribute("placeholder", timeout=300)) or "").lower():
            return True
    except Exception:
        pass
    return False


async def _visible_suggestion_rows():
    """Visible suggestion rows of an OPEN dropdown as [(locator, text), ...].

    Standard roles first (listbox option / antd item), then the custom
    floating-panel shape (absolute-positioned div holding BUTTON rows — the
    probe-verified DealForce client combobox). Numeric-only texts (calendar
    day cells) are ignored.
    """
    _rows = []
    for _sel in ("[role='listbox'] [role='option']", "[role='option']", ".ant-select-item-option"):
        try:
            _loc = page.locator(_sel)
            _n = min(await _loc.count(), 20)
            for _i in range(_n):
                _el = _loc.nth(_i)
                try:
                    if not await _el.is_visible(timeout=200):
                        continue
                    _txt = ((await _el.inner_text(timeout=200)) or "").strip()
                except Exception:
                    continue
                if _txt:
                    _rows.append((_el, _txt))
            if _rows:
                return _rows
        except Exception:
            continue
    try:
        _panels = page.locator("div[class*='absolute'][class*='z-']")
        _pn = min(await _panels.count(), 6)
        for _p in range(_pn):
            _panel = _panels.nth(_p)
            try:
                if not await _panel.is_visible(timeout=200):
                    continue
            except Exception:
                continue
            try:
                _btns = _panel.locator("button")
                _bn = min(await _btns.count(), 20)
            except Exception:
                continue
            for _b in range(_bn):
                try:
                    if not await _btns.nth(_b).is_visible(timeout=200):
                        continue
                    _txt = ((await _btns.nth(_b).inner_text(timeout=200)) or "").strip()
                except Exception:
                    continue
                if len(_txt) >= 2 and not _txt.replace(".", "").isdigit():
                    _rows.append((_btns.nth(_b), _txt))
            if _rows:
                return _rows
    except Exception:
        pass
    return _rows


async def _pick_search_suggestion(_inp, _value):
    """Wait for the async suggestion dropdown, click the row matching _value
    (exact → contains), and return {"picked", "captured"} — or None when no
    dropdown appeared / nothing matched (caller falls back to plain-input
    semantics so negative-search steps keep their legacy behavior).
    """
    _want = (_value or "").strip().lower()
    _rows = []
    for _ in range(10):  # bounded ~2.5s — React fetches options async
        _rows = await _visible_suggestion_rows()
        if _rows:
            break
        await _asyncio.sleep(0.25)
    for _pass in ("exact", "contains"):
        for _el, _txt in _rows:
            _t = _txt.lower()
            _hit = _t == _want if _pass == "exact" else _want in _t
            if not _hit:
                continue
            try:
                await _el.click(timeout=2000)
            except Exception:
                continue
            await _asyncio.sleep(0.4)
            try:
                _captured = (await _inp.input_value(timeout=1000)) or ""
            except Exception:
                _captured = _txt
            return {"picked": _txt, "captured": _captured}
    return None


async def _clear_combobox_selection(trigger_el):
    """Clear combobox selection by clicking clear button or selecting empty option."""
    for _sel in [
        "button[aria-label*='clear' i]",
        ".ant-select-clear",
        "[role='option']:has-text('All')",
        "[role='option']:has-text('Clear')",
    ]:
        try:
            _el = page.locator(_sel).first
            if await _el.is_visible(timeout=500):
                await _el.click()
                return True
        except Exception:
            continue
    try:
        await page.locator("body").click(position={"x": 0, "y": 0})
    except Exception:
        pass
    return False


# Locate a button. Dialog-scoped search first, then page-wide.
async def _locate_button(button_text):
    if button_text:
        try:
            _dlg = page.locator("[role='dialog']:visible, .ant-modal:visible").first
            if await _dlg.is_visible(timeout=500):
                _btn = _dlg.get_by_role("button", name=button_text).first
                if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                    return _btn
                _btn = _dlg.locator(f"button:has-text('{button_text}')").first
                if await _btn.is_visible(timeout=800):
                    return _btn
        except Exception:
            pass
    # Try button name variants
    _variants = [button_text]
    _key = (button_text or "").lower()
    if "submit" in _key or "save" in _key:
        _variants.extend(["Save", "Submit", "OK", "Confirm"])
    if "cancel" in _key or "close" in _key:
        _variants.extend(["Cancel", "Close", "×"])
    if "create" in _key or "add" in _key:
        _variants.extend(["Create", "Add", "Save", "Submit"])
    _seen = set()
    for _v in _variants:
        _vk = _v.strip().lower() if _v else ""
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
        try:
            _btn = page.locator(f".ant-btn:has-text('{_v}')").first
            if await _btn.is_visible(timeout=800):
                return _btn
        except Exception:
            pass
    # Switch/toggle fallback
    try:
        _switch = page.locator(f"[role='switch'][aria-label*='{button_text}' i], button[role='switch']").first
        if await _switch.is_visible(timeout=500):
            return _switch
    except Exception:
        pass
    return None


if _action == "fill":
    # Detect no-op "leave empty" steps
    _step_desc = (_intent.get("step_action", "") or _intent.get("expectation", "") or "").lower()
    _val_lower = (_value or "").lower().strip()
    _noop_signals = (
        (("leave" in _step_desc) and ("empty" in _step_desc or "blank" in _step_desc))
        or ("don't fill" in _step_desc or "do not fill" in _step_desc)
        or (_val_lower in ("empty", "blank", "") and "required field" in _target_text.lower())
    )
    if _noop_signals:
        return _json.dumps({"status": "passed", "noop": True, "reason": "leave fields empty"})
    # Anchor-scoped first (P-Fix-ContainerScopedLocate): when the intent
    # carries a container_anchor (inline edit row etc.), restrict the input
    # search to that container — page-wide search would hit a same-label
    # input outside the container (e.g. the top ADD box). Falls back to the
    # page-wide _locate_input when the anchor is absent or stale.
    _inp = await _locate_input_in_anchor(_target_text, _anchor) if _anchor else None
    if not _inp and _target_text:
        _inp = await _locate_input(_target_text)
    # Type guard: numeric input can't accept non-numeric value
    if _inp and _value:
        try:
            _inp_type = (await _inp.get_attribute("type") or "").lower()
            _is_numeric_value = _value.lstrip("-").replace(".", "", 1).isdigit()
            if _inp_type == "number" and not _is_numeric_value:
                _inp = None
        except Exception:
            pass
    # Empty label: find any visible input in form/dialog
    if not _inp and not _target_text:
        for _sel in ("form input:visible", "[role='dialog'] input:visible", ".ant-form input:visible", "main input:visible"):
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
        # Combobox fallback: fill target may be a dropdown, not a text input
        _cb = await _locate_combobox(_target_text) if _target_text else None
        if _cb:
            try:
                _cur_val_el = _cb.locator("span").first
                _cur_val = (await _cur_val_el.inner_text(timeout=500)).strip() if await _cur_val_el.count() > 0 else ""
                if _value and _cur_val.lower() == (_value or "").lower():
                    return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _value, "skipped": "already_correct", "captured_value": _value}})
            except Exception:
                pass
            if not (_value or "").strip():
                # P-Fix-EmptyValueNoop (2026-09-07): Error State steps fill a
                # required dropdown with an EMPTY value (validation probe).
                # Leaving it untouched is the correct action — failing with
                # "could not select ''" was a false negative.
                # Evidence: batch c740d813 "New Deal - Error State" 5 cases.
                return _json.dumps({"status": "passed", "noop": True, "reason": "combobox left empty (empty-value step)", "filled": {"field": _target_text, "value": ""}})
            await _cb.click()
            await _asyncio.sleep(0.3)
            _sel_ok = await _select_combobox_option(_value) if _value else False
            if _sel_ok:
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "via": "fill_to_combobox_fallback", "captured_value": _value}})
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass
            return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' not found, combobox fallback could not select '{_value}'"})
        # RC4-fix: date-picker fallback before declaring "Input not found"
        if _target_text:
            try:
                _dp = await _locate_date_picker(_target_text)
            except Exception:
                _dp = None
            if _dp:
                _dp_res = await _fill_date_value(_dp, _value)
                if _dp_res.get("ok"):
                    return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _value, "via": _dp_res.get("via"), "captured_value": _dp_res.get("captured")}})
                return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' not found, date-picker fallback could not set '{_value}' (via={_dp_res.get('via')})"})
        # P-Fix-SearchPlaceholderFallback (2026-09-18): a step like "fill the
        # search input above the table" names no real <label> — the page's
        # search box only has a placeholder. Try generic search selectors
        # before declaring "Input not found".
        # Evidence: G-Updated step "search input above the RfpAnalyzerPage
        # table" vs RfpAnalyzer.tsx placeholder="Search RFP name...".
        if _target_text and ("search input" in _target_text.lower() or "search box" in _target_text.lower()):
            for _sel in ("input[placeholder*='search' i]", "input[type='search']"):
                try:
                    _s_el = page.locator(_sel).first
                    if await _s_el.is_visible(timeout=800):
                        await _s_el.fill(_value or "")
                        return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _value, "via": "search_placeholder_fallback"}})
                except Exception:
                    continue
        return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' not found"})
    # Value pre-check: skip if already correct
    try:
        _cur_input_val = (await _inp.input_value(timeout=500)) or ""
        if _value and _cur_input_val == _value:
            return _json.dumps({"status": "passed", "filled": {"field": _target_text or "auto-detected", "value": _value, "skipped": "already_correct", "captured_value": _value}})
    except Exception:
        pass
    _fill_value = _value if _value is not None else ""
    # P-Fix-FillSelectTag (2026-09-07): the label-sibling fix can now resolve a
    # native <select> into _inp; Locator.fill() raises "Element is not an
    # <input>" on it. Select by option label/value instead (exact → contains),
    # and treat an empty value as an intentional leave-empty step.
    # Evidence: live NewDeal form — Practice/Modality, Geography, Client Tier,
    # Source are native <select> (probe 2026-09-04 _tmp_probe_newdeal_submit4).
    try:
        _inp_tag = (await _inp.evaluate("el => el.tagName.toLowerCase()")) or ""
    except Exception:
        _inp_tag = ""
    if _inp_tag == "select":
        if not _fill_value.strip():
            return _json.dumps({"status": "passed", "noop": True, "reason": "select left empty (empty-value step)", "filled": {"field": _target_text or "auto-detected", "value": ""}})
        _opts = _inp.locator("option")
        try:
            _n = await _opts.count()
        except Exception:
            _n = 0
        _want = _fill_value.strip().lower()
        _picked = ""
        for _pass in ("exact", "contains"):
            for _i in range(_n):
                try:
                    _ov = ((await _opts.nth(_i).get_attribute("value")) or "").strip()
                    _ot = ((await _opts.nth(_i).inner_text(timeout=200)) or "").strip()
                except Exception:
                    continue
                _hit = (_ov.lower() == _want or _ot.lower() == _want) if _pass == "exact" else bool(_ot and _want in _ot.lower())
                if _hit and (_ov or _ot):
                    await _inp.select_option(_ov if _ov else _ot)
                    _picked = _ot or _ov
                    break
            if _picked:
                break
        if not _picked:
            return _json.dumps({"status": "failed", "error": f"option '{_fill_value}' not in native <select> options", "_root_cause": "ASSERTION_INVALID", "hint": "generated value must come from live option census (enum list)"})
        return _json.dumps({"status": "passed", "selected": {"field": _target_text or "auto-detected", "value": _picked, "via": "fill_to_native_select", "captured_value": _picked}})
    # R2-a v2 (2026-09-08, probe-corrected): readonly date input. Live probe
    # `_teams_add_and_rfp_date_probe_result.json` shows Locator.fill() on the
    # readonly 'RFP Deadline *' input SUCCEEDS and the value sticks
    # (fill '2026-12-31' -> input_value '2026-12-31'), so v1's unconditional
    # noop-skip masked a working path and left form validation failing
    # (submit DISABLED, batch bf9481e4, 9 cases). Order now: (1) direct fill
    # capped at 5s (fast-fail contract), (2) calendar-popup fill via the
    # date-picker locator, (3) explicit FAIL — an unfillable required date is
    # a real blocker for downstream submit steps and MUST NOT be reported as
    # passed (that masking is exactly what produced the DISABLED cluster).
    try:
        _ro_attr = await _inp.get_attribute("readonly", timeout=500)
        _ro_aria = await _inp.get_attribute("aria-readonly", timeout=500)
    except Exception:
        _ro_attr = None
        _ro_aria = None
    _is_readonly = _ro_attr is not None or (str(_ro_aria or "").strip().lower() == "true")
    if _is_readonly:
        try:
            await _inp.fill(_fill_value, timeout=5000)
            await _asyncio.sleep(0.2)
            _got = (await _inp.input_value(timeout=2000)) or ""
            if _got.strip() == _fill_value.strip():
                return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _fill_value, "via": "fill_readonly_input", "captured_value": _got}})
        except Exception:
            pass
        try:
            _dp = await _locate_date_picker(_target_text)
        except Exception:
            _dp = None
        # P-Fix-ReadonlyCalendarPick (2026-09-09): clicking the readonly input
        # itself opens the calendar popup (probe _tmp_probe_rfp_calendar2.json:
        # MutationObserver caught div.absolute.z-20 with a month header and a
        # day grid) — use the input as trigger when no dedicated picker trigger
        # is found, and surface the calendar error in the failure message.
        if _dp is None:
            _dp = _inp
        _dp_res = await _fill_date_value(_dp, _fill_value)
        if _dp_res.get("ok"):
            return _json.dumps({"status": "passed", "filled": {"field": _target_text, "value": _fill_value, "via": _dp_res.get("via"), "captured_value": _dp_res.get("captured")}})
        return _json.dumps({"status": "failed", "error": f"readonly date input '{_target_text}' cannot be filled with '{_fill_value}': direct fill rejected and calendar fill failed ({(_dp_res or {}).get('error') or 'no calendar path'}) (probes _tmp_probe_rfp_calendar2.json)"})
    await _inp.fill(_fill_value)
    await _asyncio.sleep(0.2)
    # P-Fix-SearchComboboxSuggestionPick (2026-09-09): a search-style
    # combobox input only commits React form state when a suggestion row is
    # picked (probe _tmp_probe_newdeal_submit5/6.json) — typing alone left
    # the submit button disabled (11 batch cases). Gate on combobox
    # semantics so plain inputs are unaffected; a matched row → committed
    # value; no dropdown / no match → legacy plain-input behavior (negative
    # fabricated-token searches keep passing via downstream zero-row checks).
    if _fill_value.strip() and await _is_search_combobox_input(_inp):
        _sugg = await _pick_search_suggestion(_inp, _fill_value)
        if _sugg:
            return _json.dumps({"status": "passed", "selected": {"field": _target_text or "auto-detected", "value": _sugg["captured"] or _sugg["picked"], "via": "search_combobox_suggestion", "picked_row": _sugg["picked"], "captured_value": _sugg["captured"]}})
    try:
        _actual_val = (await _inp.input_value(timeout=500)) or ""
        if _actual_val != _fill_value:
            return _json.dumps({"status": "failed", "error": f"Fill verification failed: expected '{_fill_value}', actual '{_actual_val}'"})
    except Exception:
        pass
    return _json.dumps({"status": "passed", "filled": {"field": _target_text or "auto-detected", "value": _fill_value, "captured_value": _fill_value}})

elif _action == "select":
    _step_text_lower = (_intent.get("step_action", "") or _intent.get("expectation", "") or _target_text or "").lower()
    _is_clear_intent = any(_k in _step_text_lower for _k in ("clear", "reset", "remove filter", "remove selection"))
    _trigger = await _locate_combobox(_target_text)
    _select_error = ""
    if _trigger:
        # Value pre-check
        if _value:
            try:
                _cur_val_el = _trigger.locator("span").first
                _cur_val = (await _cur_val_el.inner_text(timeout=500)).strip() if await _cur_val_el.count() > 0 else ""
                if _cur_val.lower() == _value.lower():
                    return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "skipped": "already_selected", "captured_value": _value}})
            except Exception:
                pass
        await _trigger.click()
        await _asyncio.sleep(0.3)
        if _is_clear_intent and not _value:
            if await _clear_combobox_selection(_trigger):
                return _json.dumps({"status": "passed", "cleared": _target_text})
        if _value and await _select_combobox_option(_value):
            return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "captured_value": _value}})
        # Type-to-search fallback
        if _value:
            try:
                await _trigger.press("Control+a")
                await _trigger.type(_value, delay=50)
                await _asyncio.sleep(0.5)
                if await _select_combobox_option(_value):
                    return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "via": "type_to_search", "captured_value": _value}})
            except Exception:
                pass
        # Fuzzy select first option
        if _value and not _is_clear_intent:
            _first_val = await _select_first_combobox_option()
            if _first_val:
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _first_val, "fuzzy": True, "intended": _value, "captured_value": _first_val}})
            _select_error = f"option '{_value}' not found in dropdown"
        if not _value and not _is_clear_intent:
            _first_val = await _select_first_combobox_option()
            if _first_val:
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _first_val, "fuzzy": True, "captured_value": _first_val}})
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
    else:
        _select_error = f"combobox '{_target_text}' not found"
    # Native <select> fallback
    try:
        _sel_candidates = page.locator(f"select[aria-label*='{_target_text}' i], label:has-text('{_target_text}') ~ select")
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
    except Exception:
        pass
    # Radio/checkbox by label
    if _value:
        try:
            _opt = page.get_by_label(_value).first
            if await _opt.is_visible(timeout={FAST_TIMEOUT}):
                await _opt.click()
                return _json.dumps({"status": "passed", "selected": {"field": _target_text, "value": _value, "captured_value": _value}})
        except Exception:
            pass
    if _is_clear_intent:
        _btn = await _locate_button("Clear")
        if _btn:
            await _btn.click()
            return _json.dumps({"status": "passed", "cleared": _target_text})
    return _json.dumps({"status": "failed", "error": f"Select '{_value}' for '{_target_text}' failed ({_select_error})"})

elif _action == "submit":
    _btn = await _locate_button_in_anchor(_target_text or "Submit", _anchor) if _anchor else None
    if not _btn:
        _btn = await _locate_button(_target_text or "Submit")
    if not _btn:
        _btn = page.locator("form button[type='submit'], .ant-btn-primary").first
    if not _btn or not await _btn.is_visible(timeout={FAST_TIMEOUT}):
        return _json.dumps({"status": "failed", "error": "Submit button not found"})
    # P-Fix-DisabledFailFast (2026-09-03, find/do): probe enabled state BEFORE
    # clicking. A disabled submit (e.g. inline form with required fields empty)
    # would otherwise burn the full click actionability timeout then fail with
    # an opaque Playwright error. Fail fast with an actionable diagnostic.
    # P-Fix-EnabledRace (2026-09-09): probe is now a bounded wait — see helper.
    try:
        if not await _wait_until_enabled(_btn):
            return _json.dumps({"status": "failed", "error": f"Submit button '{_target_text or 'Submit'}' found but DISABLED — required form fields likely empty/invalid (missing form-open stage or fill failure?)"})
    except Exception:
        pass
    _err_before = await _count_validation_errors()
    await _btn.click()
    # RC2-fix: fail fast when the click triggered validation errors
    _gate = await _submit_validation_gate(_target_text or "Submit", _err_before)
    if _gate is not None:
        return _gate
    await _wait_for_content_ready()
    return _json.dumps({"status": "passed", "submitted": _target_text or "Submit"})

elif _action == "click":
    _target_lower = (_target_text or "").lower()
    # Tab click
    if any(k in _target_lower for k in ("tab", "sub-tab", "subtab")):
        try:
            _tab = page.get_by_role("tab", name=_target_text).first
            if await _tab.is_visible(timeout={FAST_TIMEOUT}):
                await _tab.click()
                return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
    # Input field click
    if any(k in _target_lower for k in ("input", "field", "search", "textbox")):
        _inp = await _locate_input_in_anchor(_target_text, _anchor) if _anchor else None
        if not _inp:
            _inp = await _locate_input(_target_text)
        if _inp:
            await _inp.click()
            return _json.dumps({"status": "passed", "clicked": {"input": _target_text}})
    # Anchor-scoped button first (row-level Save/Cancel live inside the
    # container, not the form) — page-wide fallback keeps stale anchors safe.
    _btn = await _locate_button_in_anchor(_target_text, _anchor) if _anchor else None
    if not _btn:
        _btn = await _locate_button(_target_text)
    if not _btn:
        return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' not found in form"})
    # P-Fix-DisabledFailFast (2026-09-03, find/do): probe enabled state BEFORE
    # clicking — same rationale as the submit branch. Covers form-open openers
    # that stay disabled until preconditions are met (row selected, etc.).
    # P-Fix-EnabledRace (2026-09-09): probe is now a bounded wait — see helper.
    try:
        if not await _wait_until_enabled(_btn):
            return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' found but DISABLED — preconditions unmet (row not selected / form invalid / wrong stage order?)"})
    except Exception:
        pass
    _err_before = await _count_validation_errors()
    await _btn.click()
    # RC2-fix: gate submit-like clicks on the validation-error delta. Opener
    # clicks ("New Case") do not match these keywords; "Create *"-labeled
    # openers match but never produce a positive delta (no errors appear on
    # open), so the delta-based gate stays safe for them.
    if any(_k in _target_lower for _k in ("save", "submit", "confirm", "create", "update", "add option", "publish", "ok")):
        _gate = await _submit_validation_gate(_target_text, _err_before)
        if _gate is not None:
            return _gate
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
    # Toggle a Tailwind switch or Ant Design Switch/Checkbox
    if _target_type not in ("switch", "checkbox"):
        return _json.dumps({"status": "failed", "error": f"toggle only supports switch/checkbox, got type='{_target_type}'"})
    try:
        _form = await _locate_form()
        _toggle_el = None
        _needle = (_label or _target_text or "").strip()

        # Strategy 1: by role + name
        if _needle:
            for _role in ("switch", "checkbox"):
                try:
                    _el = _form.get_by_role(_role, name=_needle).first
                    if await _el.is_visible(timeout=500):
                        _toggle_el = _el
                        break
                except Exception:
                    pass

        # Strategy 2: by aria-label
        if not _toggle_el and _needle:
            for _sel in (
                f"button[role='switch'][aria-label*='{_needle}' i]",
                f"button[role='checkbox'][aria-label*='{_needle}' i]",
                f".ant-switch[aria-label*='{_needle}' i]",
            ):
                try:
                    _el = _form.locator(_sel).first
                    if await _el.is_visible(timeout=500):
                        _toggle_el = _el
                        break
                except Exception:
                    pass

        # Strategy 3: toggle inside container with label text
        if not _toggle_el and _needle:
            for _role in ("switch", "checkbox"):
                try:
                    _el = _form.locator(
                        f"div:has-text('{_needle}') button[role='{_role}'], "
                        f"label:has-text('{_needle}') button[role='{_role}'], "
                        f".ant-form-item:has-text('{_needle}') .ant-switch"
                    ).first
                    if await _el.is_visible(timeout=500):
                        _toggle_el = _el
                        break
                except Exception:
                    pass

        # Strategy 4: fallback — any visible switch/checkbox
        if not _toggle_el:
            for _sel in (
                "button[role='switch']:visible",
                "button[role='checkbox']:visible",
                ".ant-switch:visible",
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

        _before_checked = await _is_choice_checked(_toggle_el)
        await _toggle_el.click(timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.5)
        _after_checked = await _is_choice_checked(_toggle_el)

        if _after_checked == _before_checked:
            return _json.dumps({"status": "failed", "error": f"Switch/checkbox '{_needle}' did not toggle (still {_before_checked})"})

        return _json.dumps({"status": "passed", "toggled": {"label": _needle, "before": _before_checked, "after": _after_checked}})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Toggle failed: {_e}"})

elif _action == "clear":
    # Clear a text input (not combobox — select branch handles that)
    _input_el = await _locate_input(_target_text) if _target_text else None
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
    return _json.dumps({"status": "failed", "error": f"Unsupported form action '{_action}' for dealforce"})
