"""DictionaryPage row-EDIT state probe — P2 remodel evidence (p40).

Spec: remodel-p2-edit-and-close-fail-ledger Task 1.

Question the 13 failing "Update Entity (P2) - Edit (Privileged)" cases hinge on:
the generator modeled edit as  click page-level 'Edit' -> fill the CREATE input
('New client option…') -> click 'Save'  — a flow that matches no reachable user
path. Live evidence needed BEFORE touching the scenario template (no blind
modeling):

  1. IDLE      — category buttons, table rows (Value texts), per-row Edit
                 buttons in the Actions column, top CREATE input state.
  2. ROW EDIT  — click the first row's Edit button (fall back to click-row-
                 then-Edit) and capture the edit state: which input becomes
                 editable (inline row input vs REUSED top input), its
                 locator evidence (placeholder/aria/row anchor), Save/Cancel/
                 Delete visibility, DOM hash delta.
  3. SAFE EXIT — click Cancel (NEVER Save): zero writes, nothing persists.
                 Network capture proves no PATCH/PUT/POST left the page.

The probe account is the harness session (read-mostly RBAC): write attempts
are expected to 403, and the probe never attempts one anyway.

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.dict_rowedit_probe

Output: ``notes/dealforce/harness/_p40_dict_rowedit_probe.json``.
Exit codes: 0 ok (verdict inside); 3 auth failed; 1 probe error.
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

# One JS pass: visible buttons + visible table rows + visible inputs.
_STATE_CENSUS_JS = """
() => {
  const vis = el => { const r = el.getBoundingClientRect();
                      return r.width > 0 && r.height > 0; };

  const buttons = [];
  document.querySelectorAll('button').forEach(b => {
    if (!vis(b)) return;
    buttons.push({
      text: (b.innerText || '').trim().slice(0, 40),
      aria: b.getAttribute('aria-label') || '',
      disabled: !!b.disabled,
      in_row: !!b.closest('tr'),
    });
  });

  const inputs = [];
  document.querySelectorAll('input, textarea').forEach(el => {
    if (!vis(el)) return;
    let label = el.getAttribute('aria-label') || el.placeholder || '';
    if (!label) {
      const wrap = el.closest('label');
      if (wrap) label = (wrap.innerText || '').trim();
    }
    inputs.push({
      tag: el.tagName, type: el.type || '',
      placeholder: el.placeholder || '',
      label: (label || '').slice(0, 70),
      readOnly: !!el.readOnly, disabled: !!el.disabled,
      value: (el.value || '').slice(0, 40),
      in_row: !!el.closest('tr'),
      id: el.id || '', name: el.name || '',
    });
  });

  const rows = [];
  document.querySelectorAll('table tr, [role=row]').forEach(tr => {
    if (!vis(tr)) return;
    const t = (tr.innerText || '').replace(/\\s+/g, ' ').trim();
    if (!t || t.toLowerCase().startsWith('value actions')) return;
    const editBtn = tr.querySelector("button");
    rows.push({
      text: t.slice(0, 90),
      buttons_in_row: Array.from(tr.querySelectorAll('button'))
        .map(b => (b.innerText || '').trim()).filter(Boolean).slice(0, 5),
      first_button_disabled: editBtn ? !!editBtn.disabled : null,
    });
  });

  return {
    buttons, inputs, rows,
    dom_hash: document.body.innerHTML.length,
    category_selected_hint: (document.querySelector(
      '[class*=active] button, button[class*=active]') || {}).innerText || '',
  };
}
"""


def _census(page) -> Dict[str, Any]:
    try:
        return page.evaluate(_STATE_CENSUS_JS) or {}
    except Exception:  # noqa: BLE001
        return {}


def _goto(page, url: str) -> None:
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(_SETTLE_MS)


def run_probe() -> Dict[str, Any]:
    from playwright.sync_api import sync_playwright

    result: Dict[str, Any] = {
        "probe": "dict_rowedit_state",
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

        _goto(page, f"{base_url}?view=dictionary")
        try:
            if page.locator("input[type=password]").count() > 0:
                result["status"] = "auth_not_established"
                result["notes"].append(
                    "password form rendered with saved storage state")
                browser.close()
                return result
        except Exception:  # noqa: BLE001
            pass

        ev: Dict[str, Any] = result["evidence"]

        # ── 1. IDLE census ──────────────────────────────────────────────
        idle = _census(page)
        ev["idle"] = idle

        # ── 2. pick a category whose table has rows ─────────────────────
        categories = [b["text"] for b in idle.get("buttons", [])
                      if b.get("text") and not b.get("in_row")
                      and b["text"] not in ("Add Option", "Edit", "Save",
                                            "Cancel", "Delete")]
        ev["category_buttons_seen"] = categories
        chosen = None
        for cat in categories:
            page.locator(f"button:has-text('{cat}')").first.click(timeout=6000)
            page.wait_for_timeout(_SETTLE_MS)
            state = _census(page)
            if state.get("rows"):
                chosen = {"category": cat, "state_after_select": state}
                break
        ev["category_pick"] = {"chosen": chosen.get("category") if chosen else None,
                               "tried": categories[:8]}
        if not chosen:
            ev["verdict"] = "no_category_with_rows_visible"
            result["status"] = "ok"
            result["evidence"]["all_write_attempts"] = writes
            browser.close()
            return result
        rows = chosen["state_after_select"].get("rows") or []
        ev["rows_seen"] = rows[:6]

        # ── 3. enter row-EDIT state ─────────────────────────────────────
        dom_before = chosen["state_after_select"].get("dom_hash")
        # JS click on the row's own Edit button — row markup may be <tr> or
        # [role=row] divs (first run died on a text= locator timeout), so a
        # structural click inside the row element is the robust path.
        edit_path: Dict[str, Any] = {"attempted": ["js_click_row_edit_button"]}
        edit_path["js_click_result"] = page.evaluate(
            """
            () => {
              const vis = el => { const r = el.getBoundingClientRect();
                                  return r.width > 0 && r.height > 0; };
              const rows = document.querySelectorAll('table tr, [role=row]');
              for (const tr of rows) {
                if (!vis(tr)) continue;
                const t = (tr.innerText || '').replace(/\\s+/g, ' ').trim();
                if (!t || t.toLowerCase().startsWith('value actions')) continue;
                for (const b of tr.querySelectorAll('button')) {
                  if ((b.innerText || '').trim() === 'Edit' && vis(b)) {
                    b.click();
                    return {clicked: true, row_text: t.slice(0, 90)};
                  }
                }
                return {clicked: false, reason: 'first_row_has_no_visible_edit',
                        row_text: t.slice(0, 90)};
              }
              return {clicked: false, reason: 'no_visible_rows'};
            }
            """
        )
        page.wait_for_timeout(_SETTLE_MS)

        edit_state = _census(page)
        edit_state["dom_hash_delta"] = (
            (edit_state.get("dom_hash") or 0) - (dom_before or 0))
        ev["edit_path"] = edit_path
        ev["edit_state"] = edit_state

        # edit-input locator evidence: enabled inputs present in edit state
        editable = [i for i in edit_state.get("inputs", [])
                    if not i.get("disabled") and not i.get("readOnly")]
        ev["editable_inputs_in_edit_state"] = editable
        save_visible = [b for b in edit_state.get("buttons", [])
                        if b.get("text") in ("Save", "Cancel", "Delete")]
        ev["guard_buttons_in_edit_state"] = save_visible

        # ── 4. fill the edit input, then CANCEL (zero writes) ───────────
        fill_probe: Dict[str, Any] = {"attempted": False}
        try:
            if editable:
                target = editable[0]
                sel = None
                if target.get("placeholder"):
                    ph = (target["placeholder"].replace("\\", "\\\\")
                          .replace("'", "\\'"))
                    sel = f"{target['tag'].lower()}[placeholder='{ph}']"
                elif target.get("id"):
                    sel = f"#{target['id']}"
                elif target.get("name"):
                    sel = (f"{target['tag'].lower()}[name='{target['name']}']")
                if sel:
                    try:
                        loc = page.locator(sel).first
                        fill_probe.update({
                            "attempted": True, "selector": sel,
                            "value_before": loc.input_value(timeout=2000),
                        })
                        loc.fill("probe-edit-0911", timeout=4000)
                        fill_probe["value_after"] = loc.input_value(timeout=2000)
                        fill_probe["fill_stuck"] = (
                            fill_probe.get("value_after") == "probe-edit-0911")
                    except Exception as exc:  # noqa: BLE001
                        fill_probe["error"] = str(exc)[:200]
        except Exception as exc:  # noqa: BLE001 — keep evidence, safe-exit below
            fill_probe["section_error"] = str(exc)[:200]
        ev["edit_fill_probe"] = fill_probe

        cancel = page.locator("button:has-text('Cancel')").first
        ev["cancel_clicked"] = False
        try:
            cancel.click(timeout=5000)
            ev["cancel_clicked"] = True
            page.wait_for_timeout(_SETTLE_MS)
        except Exception as exc:  # noqa: BLE001
            ev["notes"].append(f"cancel click failed: {str(exc)[:160]}")
        ev["post_cancel_state"] = {
            "guard_buttons": [b for b in (_census(page).get("buttons") or [])
                              if b.get("text") in ("Save", "Cancel", "Delete")],
        }

        # ── verdict ─────────────────────────────────────────────────────
        has_editable = bool(editable)
        has_guards = bool(save_visible)
        if has_editable and has_guards:
            inline = [i for i in editable if i.get("in_row")]
            top = [i for i in editable if not i.get("in_row")]
            if inline and not top:
                ev["verdict"] = "row_inline_edit_input"
            elif top and not inline:
                reused = any("option" in (i.get("placeholder") or "").lower()
                             for i in top)
                ev["verdict"] = ("top_input_reused_for_edit" if reused
                                 else "top_input_enabled_for_edit")
            else:
                ev["verdict"] = "both_inline_and_top_editable_ambiguous"
            ev["verdict_basis"] = {
                "editable_inputs": editable,
                "guard_buttons": save_visible,
                "fill_stuck": fill_probe.get("fill_stuck"),
            }
        else:
            ev["verdict"] = "edit_state_not_reached"
            ev["verdict_basis"] = {"editable_inputs": editable,
                                   "guard_buttons": save_visible}

        result["evidence"]["all_write_attempts"] = writes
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
            "probe": "dict_rowedit_state",
            "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
            "status": "error",
            "error": str(exc)[:500],
        }
    out = (Path(__file__).resolve().parents[3] / "notes" / "dealforce" / "harness"
           / "_p40_dict_rowedit_probe.json")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(json.dumps({
        "status": result.get("status"),
        "verdict": (result.get("evidence") or {}).get("verdict"),
        "writes": result.get("evidence", {}).get("all_write_attempts"),
        "output": str(out),
    }, ensure_ascii=False, indent=2))
    if result.get("status") == "auth_not_established":
        return 3
    return 0 if result.get("status") == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
