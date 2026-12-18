"""Teams 'Add' + NewDeal 'RFP Deadline' probe — G3-a / G3-b evidence (bf9481e4).

Spec: activate-fixes-regen-stale-cases-bf9481e4 (G2-census / G3-a / G3-b).
Two live targets in ONE run, both read-mostly (the only write attempt is one
Teams member add with a probe token; the account is read-only RBAC so the
POST 403s and nothing persists):

  A. TeamsView 'Add' click semantics (L1_VERIFY_FAILED "modal not opened" x2):
       - form inventory of TeamsView (inputs / buttons / member rows)
       - click 'Add' with EMPTY email  -> DOM diff + network capture
       - fill email, click 'Add'       -> POST status? row added? toast?
     Decision this evidence feeds:
       - empty-click zero side effect => P1 content lacks the email prefill;
         Teams is an INLINE create form (like DictionaryPage 'Add Option') AND
         org/members writes are 403 for the probe account (read-only RBAC) =>
         census: inline_create_form_pages += TeamsView, read_only_pages +=
         TeamsView; regenerate (harness layer), no executor click-branch bug.

  B. NewDealPage 'RFP Deadline *' readonly date (DISABLED submit x9 + L1 x1):
       - form inventory of ?view=intake; locate the date input
         (live-confirmed: INPUT[type=text] placeholder='yyyy/mm/dd'
         readOnly=True — the census label 'RFP Deadline *' is a sibling text)
       - locator.fill('2026-12-31')      -> readonly reject or value sticks?
       - click the input                 -> calendar popup census (selectors,
         day cells), click a day, re-read value
       - prefill required fields         -> submit button disabled state
         BEFORE vs AFTER (causal chain end). The submit is NEVER clicked.

Locator rule (index-space lesson, live 2026-09-08): the inventory enumerates
input+select+textarea in ONE DOM pass — a combined index must never index a
tag-filtered locator. Attribute selectors (placeholder) are used instead.

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.teams_add_and_rfp_date_probe

Output: ``notes/dealforce/harness/_teams_add_and_rfp_date_probe_result.json``.
Exit codes: 0 ok (verdicts inside); 3 auth failed; 1 probe error.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from semantic_harness._12_runtime_probe.ref_row_destiny_probe import (
    _auth_storage_state,
    _base_url,
)

_SETTLE_MS = 1500
_CLICK_DIFF_MS = 1500
_SELECT_TIMEOUT_MS = 8000

# One JS pass that inventories every visible input/select/textarea with its
# best-effort label (aria / placeholder / <label> wrapper / preceding text).
_FORM_INVENTORY_JS = """
() => {
  const out = [];
  document.querySelectorAll('input, select, textarea').forEach(el => {
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return;
    let label = el.getAttribute('aria-label') || el.placeholder || '';
    if (!label) {
      const wrap = el.closest('label');
      if (wrap) label = (wrap.innerText || '').trim();
    }
    if (!label) {
      let sib = el.previousElementSibling, hops = 0;
      while (sib && hops < 3) {
        const t = (sib.innerText || '').trim();
        if (t) { label = t; break; }
        sib = sib.previousElementSibling; hops++;
      }
    }
    if (!label && el.parentElement) {
      const parts = (el.parentElement.innerText || '').split('\\n')
        .map(s => s.trim()).filter(Boolean);
      label = parts[0] || '';
    }
    const opts = el.tagName === 'SELECT'
      ? Array.from(el.options).slice(0, 12).map(o => o.text.trim())
      : [];
    out.push({
      tag: el.tagName, type: el.type || '',
      label: (label || '').slice(0, 70),
      placeholder: el.placeholder || '',
      readOnly: !!el.readOnly, disabled: !!el.disabled,
      value: (el.value || '').slice(0, 30),
      id: el.id || '', name: el.name || '',
      options: opts,
    });
  });
  return out;
}
"""

# Calendar-popup census: any element whose class/name smells like a calendar.
_CALENDAR_CENSUS_JS = """
() => {
  const hits = [];
  const sel = '[class*=calendar],[class*=datepicker],[class*=date-picker],'
            + '[class*=flatpickr],[class*=rdt],[class*=DayPicker],'
            + '[role=dialog],[role=listbox],[class*=popover],[class*=popup],'
            + '[class*=dropdown],[class*=picker]';
  document.querySelectorAll(sel).forEach(el => {
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return;
    const dayCells = el.querySelectorAll(
      'button, td, [class*=day], [role=gridcell], [role=option]');
    const texts = [];
    dayCells.forEach(d => {
      const t = (d.innerText || '').trim();
      if (/^\\d{1,2}$/.test(t) && texts.length < 12) texts.push(t);
    });
    hits.push({
      tag: el.tagName, cls: (el.className || '').toString().slice(0, 120),
      day_cell_candidates: dayCells.length, sample_day_texts: texts,
      inner_sample: (el.innerText || '').replace(/\\s+/g, ' ').slice(0, 160),
    });
  });
  return hits;
}
"""


def _inventory(page) -> List[Dict[str, Any]]:
    try:
        return page.evaluate(_FORM_INVENTORY_JS) or []
    except Exception:  # noqa: BLE001
        return []


def _calendar_census(page) -> List[Dict[str, Any]]:
    try:
        return page.evaluate(_CALENDAR_CENSUS_JS) or []
    except Exception:  # noqa: BLE001
        return []


def _goto(page, url: str) -> None:
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(_SETTLE_MS)


def _click_menu(page, label: str) -> None:
    btn = page.locator(f"button:has-text('{label}'), a:has-text('{label}')").first
    btn.click(timeout=8000)
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(_SETTLE_MS)


def _locator_for(entry: Dict[str, Any], idx_in_tag_space: int) -> str:
    """Robust CSS selector for an inventory entry.

    The inventory enumerates input+select+textarea in ONE DOM pass, so a
    combined index must NEVER be used with a tag-filtered locator (index-space
    mismatch — live-probe lesson 2026-09-08). Prefer attribute selectors
    (placeholder), fall back to nth within the entry's own tag space.
    """
    tag = entry["tag"].lower()
    ph = (entry.get("placeholder") or "").strip()
    if ph:
        safe = ph.replace("\\", "\\\\").replace("'", "\\'")
        return f"{tag}[placeholder='{safe}']"
    name = entry.get("name") or ""
    if name:
        return f"{tag}[name='{name}']"
    return f"{tag}:visible >> nth={idx_in_tag_space}"


def _tag_space_index(inv: List[Dict[str, Any]], idx: int) -> int:
    """Index of inv[idx] among entries sharing its tag (for nth fallbacks)."""
    tag = inv[idx]["tag"]
    return sum(1 for e in inv[:idx] if e["tag"] == tag)


def _match_input(inv: List[Dict[str, Any]], label_sub: str) -> int:
    """Index of the inventory entry whose label/placeholder contains the
    substring (case-insensitive)."""
    low = label_sub.lower().rstrip("*").strip()
    cands = [
        i for i, e in enumerate(inv)
        if low in (e.get("label") or "").lower()
        or low in (e.get("placeholder") or "").lower()
    ]
    return cands[0] if cands else -1


def _match_date_input(inv: List[Dict[str, Any]]) -> int:
    """RFP Deadline input heuristics (live-confirmed 2026-09-08): the field is
    INPUT[type=text] with placeholder 'yyyy/mm/dd' and readOnly=True; the
    visible label 'RFP Deadline *' is a sibling text node, so also fall back
    to 'the only visible readOnly text input'."""
    idx = _match_input(inv, "yyyy/mm/dd")
    if idx >= 0:
        return idx
    readonly = [
        i for i, e in enumerate(inv)
        if e.get("tag") == "INPUT" and e.get("type") == "text" and e.get("readOnly")
    ]
    return readonly[0] if len(readonly) == 1 else -1


# ── Part A: Teams 'Add' ─────────────────────────────────────────────────────

def _probe_teams(page, writes: List[Dict[str, Any]]) -> Dict[str, Any]:
    ev: Dict[str, Any] = {}
    _click_menu(page, "Teams")

    inv = _inventory(page)
    ev["form_inventory"] = inv
    email_idx = _match_input(inv, "Member email")
    ev["email_input_found"] = email_idx >= 0
    if email_idx >= 0:
        ev["email_input"] = inv[email_idx]

    ev["add_button_count"] = page.locator("button:has-text('Add')").count()
    if ev["add_button_count"] == 0:
        ev["verdict"] = "add_button_not_found"
        return ev
    add_btn = page.locator("button:has-text('Add')").first
    ev["add_button_label"] = (add_btn.inner_text() or "").strip()
    ev["add_button_disabled"] = add_btn.is_disabled()
    ev["add_button_aria"] = add_btn.get_attribute("aria-label") or ""

    # ── A1: empty-email click ───────────────────────────────────────────
    before_count = len(_inventory(page))
    add_btn.click(timeout=5000)
    page.wait_for_timeout(_CLICK_DIFF_MS)
    after_count = len(_inventory(page))
    ev["empty_click"] = {
        "input_count_before": before_count,
        "input_count_after": after_count,
        "new_inputs_after": after_count - before_count,
        "visible_dialogs": page.locator("[role=dialog]:visible").count(),
        "calendar_hits": _calendar_census(page),
    }

    # ── A2: filled-email click (POST expected; read-only RBAC => 403) ───
    token = f"probe-qa-{datetime.now().strftime('%H%M%S')}@example.com"
    filled: Dict[str, Any] = {"filled": False}
    if email_idx >= 0:
        selector = _locator_for(inv[email_idx], _tag_space_index(inv, email_idx))
        target = page.locator(selector).first
        try:
            target.fill(token, timeout=4000)
            filled.update({"filled": True, "selector": selector,
                           "value_after": target.input_value(timeout=2000)})
        except Exception as exc:  # noqa: BLE001
            filled["error"] = str(exc)[:200]
    ev["filled_click"] = filled
    if filled.get("filled"):
        add_btn.click(timeout=5000)
        page.wait_for_timeout(2500)
        try:
            body = page.locator("main").inner_text(timeout=3000)
        except Exception:  # noqa: BLE001
            body = page.locator("body").inner_text(timeout=3000)
        local = token.split("@")[0]
        ev["filled_click"].update({
            "token": token,
            "token_in_main_after_add": local in (body or ""),
            "writes_captured": [w for w in writes if "cdn-cgi" not in w.get("url", "")][-3:],
        })
        ev["cleanup_remove"] = {"attempted": False,
                                "reason": "POST expected 403 (read-only RBAC) — nothing to clean"}

    # ── verdict ──────────────────────────────────────────────────────────
    ec = ev.get("empty_click") or {}
    if ec.get("visible_dialogs", 0) > 0:
        ev["verdict"] = "add_opens_modal"
    elif ec.get("new_inputs_after", 0) > 0:
        ev["verdict"] = "add_expands_inline_form"
    else:
        ev["verdict"] = "add_click_noop_without_prefill"
    return ev


# ── Part B: NewDeal RFP Deadline ────────────────────────────────────────────

# Runtime placeholder fragments for the intake form (live-confirmed
# 2026-09-08: census labels like 'Opportunity Name *' are NOT the DOM
# placeholders — 'e.g. Core Payment Routing Modernization' etc.).
_NEWDEAL_REQUIRED = (
    ("Core Payment Routing", "PROBE-{ts}"),           # Opportunity Name *
    ("Practice / Modality", "Data Annotation"),        # SELECT
    ("Geography", "EMEA"),                             # SELECT
    ("Client Tier", "Tier 2 (Growth)"),                # SELECT
    ("12 Weeks", "12 Weeks"),                          # Estimated Duration *
    ("Number of resources", "42"),                     # Estimated Headcount *
)


def _fill_field(page, inv: List[Dict[str, Any]], label: str, value: str) -> Dict[str, Any]:
    idx = _match_input(inv, label)
    if idx < 0:
        return {"label": label, "matched": False}
    entry = inv[idx]
    selector = _locator_for(entry, _tag_space_index(inv, idx))
    loc = page.locator(selector).first
    out: Dict[str, Any] = {
        "label": label, "matched": True, "tag": entry["tag"], "selector": selector,
    }
    try:
        if entry["tag"] == "SELECT":
            opts = entry.get("options") or []
            exact = next((o for o in opts if value.lower() in (o or "").lower()), "")
            fallback = opts[1] if len(opts) > 1 else (opts[0] or "")
            try:
                loc.select_option(label=exact or fallback,
                                  timeout=_SELECT_TIMEOUT_MS)
            except Exception:  # noqa: BLE001
                loc.select_option(label=fallback, timeout=_SELECT_TIMEOUT_MS)
            out.update({"via": "select_option",
                        "value_after": loc.input_value(timeout=3000)})
        else:
            loc.fill(value, timeout=4000)
            out.update({"via": "fill",
                        "value_after": loc.input_value(timeout=3000)})
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:200]
    return out


def _submit_state(page) -> Dict[str, Any]:
    btn = page.locator("button:has-text('Create Deal & Proceed to Scoring')").first
    st: Dict[str, Any] = {"found": btn.count() > 0}
    if st["found"]:
        st["disabled"] = btn.is_disabled()
    return st


def _probe_newdeal_date(page) -> Dict[str, Any]:
    ev: Dict[str, Any] = {}
    base = _base_url("dealforce")
    _goto(page, f"{base}?view=intake")

    inv = _inventory(page)
    ev["form_inventory"] = inv
    date_idx = _match_date_input(inv)
    ev["date_input_index"] = date_idx
    if date_idx < 0:
        ev["verdict"] = "rfp_deadline_input_not_found"
        return ev
    entry = inv[date_idx]
    ev["date_input_attrs"] = {
        k: entry.get(k) for k in ("tag", "type", "readOnly", "disabled", "placeholder")
    }
    date_selector = _locator_for(entry, _tag_space_index(inv, date_idx))
    ev["date_selector"] = date_selector
    date_loc = page.locator(date_selector).first

    # ── B1: locator.fill (R2-a readonly noop-skip evidence) ──────────────
    fill_res: Dict[str, Any] = {"attempted": True}
    for fmt in ("2026-12-31", "2026/12/31"):
        try:
            date_loc.fill(fmt, timeout=4000)
            val = date_loc.input_value(timeout=3000)
            fill_res[fmt] = {"value_after": val, "stuck": bool(val) and val != "yyyy/mm/dd"}
            if fill_res[fmt]["stuck"]:
                break
        except Exception as exc:  # noqa: BLE001
            fill_res[fmt] = {"error": str(exc)[:160]}
    ev["fill_attempt"] = fill_res

    # ── B2: prefill the other required fields (baseline submit state) ───
    ts = datetime.now().strftime("%H%M%S")
    ev["required_fills"] = [
        _fill_field(page, inv, label, value.replace("{ts}", ts))
        for label, value in _NEWDEAL_REQUIRED
    ]
    ev["submit_state_before_calendar"] = _submit_state(page)

    # ── B3: calendar popup census + day click ────────────────────────────
    try:
        date_loc.click(timeout=4000)
    except Exception as exc:  # noqa: BLE001
        ev["calendar"] = {"click_error": str(exc)[:160]}
    page.wait_for_timeout(900)
    cal = _calendar_census(page)
    ev["calendar"] = {"popup_found": bool(cal), "popups": cal[:4]}

    day_clicked: Dict[str, Any] = {"attempted": False}
    if ev["calendar"]["popup_found"]:
        day_sel = page.locator(
            "[class*=calendar] button, [class*=calendar] td, "
            "[class*=datepicker] button, [class*=datepicker] td, "
            "[class*=flatpickr] button, [class*=flatpickr] .flatpickr-day, "
            "[class*=picker] button, [class*=picker] td, "
            "[role=dialog] button, [role=listbox] [role=option]"
        )
        try:
            if day_sel.count() > 0:
                day_clicked["attempted"] = True
                day_sel.first.click(timeout=4000)
                page.wait_for_timeout(600)
                day_clicked["clicked"] = True
                day_clicked["clicked_text"] = (day_sel.first.inner_text() or "")[:20]
        except Exception as exc:  # noqa: BLE001
            day_clicked["error"] = str(exc)[:160]
    ev["day_click"] = day_clicked
    try:
        ev["date_value_after_calendar"] = date_loc.input_value(timeout=3000)
    except Exception as exc:  # noqa: BLE001
        ev["date_value_after_calendar"] = f"error: {str(exc)[:120]}"
    ev["submit_state_after_calendar"] = _submit_state(page)

    # ── verdict ──────────────────────────────────────────────────────────
    stuck = bool(fill_res.get("2026-12-31", {}).get("stuck")
                 or fill_res.get("2026/12/31", {}).get("stuck"))
    readonly = bool(entry.get("readOnly"))
    val_after = ev.get("date_value_after_calendar") or ""
    real_val = val_after not in ("", "yyyy/mm/dd") and not str(val_after).startswith("error")
    if readonly and not stuck and not real_val:
        ev["verdict"] = "date_readonly_unassignable_executor_must_skip_fast"
    elif stuck or real_val:
        ev["verdict"] = "date_assignable_via_playwright_fill"
    else:
        ev["verdict"] = "date_unassignable_in_probe"
    ev["verdict_basis"] = {
        "input_readonly": readonly,
        "fill_stuck": stuck,
        "value_after_calendar": val_after,
        "submit_disabled_before_calendar": (
            ev.get("submit_state_before_calendar") or {}).get("disabled"),
        "submit_disabled_after_calendar": (
            ev.get("submit_state_after_calendar") or {}).get("disabled"),
    }
    return ev


def run_probe() -> Dict[str, Any]:
    from playwright.sync_api import sync_playwright

    result: Dict[str, Any] = {
        "probe": "teams_add_and_rfp_date",
        "project": "dealforce",
        "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
        "status": "error",
        "evidence": {},
        "notes": [],
    }
    base_url = _base_url("dealforce")
    result["base_url"] = base_url
    storage_state = _auth_storage_state("dealforce")
    result["storage_state"] = str(storage_state) if storage_state else ""

    writes: List[Dict[str, Any]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx_kwargs: Dict[str, Any] = {}
        if storage_state:
            ctx_kwargs["storage_state"] = str(storage_state)
        context = browser.new_context(**ctx_kwargs)
        page = context.new_page()

        def _on_response(resp) -> None:
            try:
                req = resp.request
                if req.method in ("POST", "PUT", "PATCH", "DELETE"):
                    writes.append({
                        "method": req.method, "url": (resp.url or "")[-90:],
                        "status": resp.status,
                    })
            except Exception:  # noqa: BLE001
                pass

        page.on("response", _on_response)

        _goto(page, base_url)
        try:
            if page.locator("input[type=password]").count() > 0:
                result["status"] = "auth_not_established"
                result["notes"].append("password form rendered with saved storage state")
                browser.close()
                return result
        except Exception:  # noqa: BLE001
            pass

        result["evidence"]["teams_add"] = _probe_teams(page, writes)
        result["evidence"]["newdeal_rfp_date"] = _probe_newdeal_date(page)
        result["evidence"]["all_write_attempts"] = [
            w for w in writes if "cdn-cgi" not in w.get("url", "")]
        result["status"] = "ok"
        browser.close()
    return result


def main() -> int:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    try:
        result = run_probe()
    except Exception as exc:  # noqa: BLE001 — probe must always emit JSON
        result = {
            "probe": "teams_add_and_rfp_date",
            "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
            "status": "error",
            "error": str(exc)[:500],
        }
    out = (Path(__file__).resolve().parents[3] / "notes" / "dealforce" / "harness"
           / "_teams_add_and_rfp_date_probe_result.json")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": result.get("status"),
        "teams_verdict": (result.get("evidence", {}).get("teams_add") or {}).get("verdict"),
        "date_verdict": (result.get("evidence", {}).get("newdeal_rfp_date") or {}).get("verdict"),
        "output": str(out),
    }, ensure_ascii=False, indent=2))
    if result.get("status") == "auth_not_established":
        return 3
    return 0 if result.get("status") == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
