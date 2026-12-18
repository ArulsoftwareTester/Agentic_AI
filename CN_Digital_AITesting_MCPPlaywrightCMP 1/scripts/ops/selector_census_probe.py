#!/usr/bin/env python
"""Selector census probe (generalization of the P12 live probe).

For a live app page, dump:
  1. count/visible for EVERY row selector the runtime's row resolver knows
  2. the DOM ancestor chain of the innermost element containing a token
  3. all visible inputs matching the search-box ladder

Purpose: run this BEFORE wiring a new page/shape into the harness — if the
census shows 0 matches for the token's real DOM shape, the row resolver needs
a new selector, and you just avoided a 30-case failure wave.

P12 evidence that motivated this tool: Reference Library cards are
UL > LI > BUTTON.rounded-2xl.bg-white — none of the 8 legacy row selectors
matched, so the resolver returned None on 33 cases with the misleading error
'Row not found for row_spec=new'.

Usage:
    python scripts/ops/selector_census_probe.py \
        --url "https://.../?view=references" --state <storage_state.json> \
        --token AutoTest --out census.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright

# keep in sync with shared_ui_helpers.py.tpl _row_selectors
ROW_SELECTORS = [
    "tbody tr:not(.ant-table-placeholder):not(.el-table__empty-row)",
    "[role='row']:not([role='columnheader'])",
    ".el-table__body tr:not(.el-table__empty-row)",
    ".pro-list-table .list-table-item-content",
    "div.bg-card:not([data-slot='card-header']):not([data-slot='card-footer'])",
    "[data-slot='card']",
    "main ul li > button.block.w-full",
    "main ul li > button",
    "div.rounded-lg.border.shadow-sm",
    "tr:not(.ant-table-placeholder)",
]
SEARCH_LADDER = [
    "main input[type='search']",
    "input[placeholder*='search' i]",
    "main input[type='text']",
    "main input:not([type])",
]


async def census(page) -> dict:
    out = {}
    for sel in ROW_SELECTORS:
        try:
            loc = page.locator(sel)
            n = await loc.count()
            vis = 0
            for i in range(min(n, 8)):
                try:
                    if await loc.nth(i).is_visible():
                        vis += 1
                except Exception:
                    pass
            out[sel] = f"{vis}/{n}"
        except Exception as e:
            out[sel] = f"ERR {type(e).__name__}"
    return out


async def token_chain(page, token: str) -> str:
    try:
        el = page.locator(f"text={token}").first
        if not await el.is_visible(timeout=1500):
            return "token-not-visible"
        chain = []
        cur = el
        for _ in range(6):
            try:
                info = await cur.evaluate(
                    "e => e.tagName + '|' + (e.className||'').toString()"
                    ".slice(0,80) + '|' + (e.getAttribute('data-slot')||'')")
                chain.append(info)
                cur = cur.locator("xpath=..")
            except Exception:
                break
        return " > ".join(chain)
    except Exception as e:
        return f"ERR {type(e).__name__}: {str(e)[:120]}"


async def search_ladder(page) -> list:
    inputs = []
    for sel in SEARCH_LADDER:
        try:
            loc = page.locator(sel)
            n = await loc.count()
            for i in range(min(n, 4)):
                el = loc.nth(i)
                try:
                    if not await el.is_visible():
                        continue
                    inputs.append({
                        "ladder": sel,
                        "placeholder": await el.get_attribute("placeholder"),
                        "type": await el.get_attribute("type"),
                    })
                except Exception:
                    continue
        except Exception:
            continue
    return inputs


async def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--token", default="")
    ap.add_argument("--search", default="",
                    help="optional token to type into the search box first")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(storage_state=args.state)
        page = await ctx.new_page()
        await page.goto(args.url, wait_until="domcontentloaded")
        await page.wait_for_timeout(2500)

        if args.search:
            sl = page.locator(
                "main input[type='search'], "
                "main input[placeholder*='search' i], "
                "input[placeholder*='search' i]")
            try:
                await sl.first.click(timeout=2000)
                await sl.first.fill(args.search, timeout=2000)
                await page.wait_for_timeout(1800)
            except Exception as e:
                print(f"search self-apply FAILED: {e}", file=sys.stderr)

        report = {
            "url": page.url,
            "token": args.token,
            "row_selector_census": await census(page),
            "token_dom_chain": (await token_chain(page, args.token)
                                if args.token else ""),
            "visible_search_inputs": await search_ladder(page),
        }
        await ctx.storage_state(path=args.state)
        await browser.close()

    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    zero = all(v.startswith("0/") for v in
               report["row_selector_census"].values())
    if args.token and report["token_dom_chain"] not in (
            "", "token-not-visible") and zero:
        print("\n[VERDICT] token IS rendered but ZERO row selectors match — "
              "the resolver needs a new selector for this DOM shape.",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
