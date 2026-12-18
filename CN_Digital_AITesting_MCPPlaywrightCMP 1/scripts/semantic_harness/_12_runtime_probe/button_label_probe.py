"""Opener/filter button-label probe — G2-census evidence (bf9481e4).

Spec: activate-fixes-regen-stale-cases-bf9481e4 (G2-census Text mismatch x5).

Read-mostly: visits three list views and dumps exact visible button/link
texts (opener candidates), headings, and (PipelinePage only) the filter-bar
control labels + empty-state text. No clicks, no writes.

Failure evidence being settled (batch bf9481e4 Text mismatch cluster):
  - '+ New Quote' x2 and '+ New Analysis' x2: case expected the opener button
    text; runtime DOM census (10:36) recorded '＋ New' — override census and
    runtime disagree, so the live truth is captured here before touching the
    census.
  - Deals P4 filter label x1: case expected a filter label; actual was the
    empty-state text — the live filter-bar labels are captured here.

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.button_label_probe

Output: ``notes/dealforce/harness/_button_label_probe_result.json``.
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
    _detect_login_state,
)

_SETTLE_MS = 2500

_TARGETS = [
    {"page": "QuoteAnalyzerView", "view": "quote"},
    {"page": "RfpAnalyzerPage", "view": "wizard"},
    {"page": "PipelinePage", "view": "pipeline"},
]

_BUTTON_TEXTS_JS = """
() => {
  const seen = new Set();
  const out = [];
  document.querySelectorAll('button, a, [role="button"]').forEach(el => {
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return;
    const t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
    if (!t || t.length > 80) return;
    const key = el.tagName + '|' + t;
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ tag: el.tagName.toLowerCase(), text: t });
  });
  return out;
}
"""

_HEADINGS_JS = """
() => Array.from(document.querySelectorAll('h1, h2, h3'))
  .map(el => (el.innerText || '').replace(/\\s+/g, ' ').trim())
  .filter(Boolean).slice(0, 12)
"""

_FILTER_BAR_JS = """
() => {
  const out = { inputs: [], selects: [], empty_state: '' };
  document.querySelectorAll('input, select').forEach(el => {
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return;
    let label = el.getAttribute('aria-label') || el.placeholder || '';
    if (!label) {
      const wrap = el.closest('label');
      if (wrap) label = (wrap.innerText || '').trim();
    }
    out.inputs.push({ tag: el.tagName, label: (label || '').slice(0, 80) });
  });
  const bodyText = (document.querySelector('main') || document.body).innerText || '';
  const m = bodyText.match(/No [^\\n]{0,80}(match|found)[^\\n]{0,40}/i);
  if (m) out.empty_state = m[0].trim();
  return out;
}
"""


def main() -> int:
    from playwright.sync_api import sync_playwright

    project = "dealforce"
    storage = _auth_storage_state(project)
    base = _base_url(project)
    result: Dict[str, Any] = {
        "probe": "button_label",
        "project": project,
        "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
        "base_url": base,
        "evidence": {},
        "notes": [],
    }
    exit_code = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx_kwargs: Dict[str, Any] = {}
        if storage:
            ctx_kwargs["storage_state"] = str(storage)
        context = browser.new_context(**ctx_kwargs)
        page = context.new_page()

        try:
            page.goto(base, wait_until="domcontentloaded", timeout=30000)
        except Exception as exc:  # noqa: BLE001
            result["status"] = "app_not_reachable"
            result["notes"].append(f"goto failed: {exc}")
            browser.close()
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        if _detect_login_state(page) != "authenticated":
            result["status"] = "auth_not_established"
            browser.close()
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 3

        for tgt in _TARGETS:
            entry: Dict[str, Any] = {"url": f"{base}?view={tgt['view']}"}
            try:
                page.goto(entry["url"], wait_until="domcontentloaded", timeout=30000)
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:  # noqa: BLE001
                    pass
                page.wait_for_timeout(_SETTLE_MS)
                entry["headings"] = page.evaluate(_HEADINGS_JS)
                entry["buttons"] = page.evaluate(_BUTTON_TEXTS_JS)
                entry["new_openers"] = [
                    b for b in entry["buttons"]
                    if "new" in b["text"].lower() or "＋" in b["text"] or "+" in b["text"]
                ]
                if tgt["page"] == "PipelinePage":
                    entry["filter_bar"] = page.evaluate(_FILTER_BAR_JS)
                entry["ok"] = True
            except Exception as exc:  # noqa: BLE001
                entry["ok"] = False
                entry["error"] = str(exc)[:200]
                exit_code = 1
            result["evidence"][tgt["page"]] = entry

        browser.close()

    result["status"] = "ok" if exit_code == 0 else "partial_error"
    out_path = Path(__file__).resolve().parents[3] / "notes" / "dealforce" / "harness"
    out_path.mkdir(parents=True, exist_ok=True)
    dest = out_path / "_button_label_probe_result.json"
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
