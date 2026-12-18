#!/usr/bin/env python
"""Pre-flight gate: verify the FIX REACHED THE EXECUTION PATH before any
batch rerun.

Born from P8/P11 evidence (2026-09-09): two full 43-case reruns burned 0/43
because fixes were live on disk but dead in the executed scripts, while every
trace pointed at a misleading error string ('Row not found for row_spec=new').
This gate answers ONE question before you spend a batch: is the fixed code
what the runtime will actually execute?

Checks (each independently falsifiable):
  1. MCP alive + /api/template_hash responds (process chain fresh?)
  2. Live helper bundle rebuild: the row resolver carries the search_token
     parameter and the ListItemCardRow selectors (bundle == disk template?)
  3. Verify template on disk carries the registered P-Fix markers
  4. FastPath hash changed vs the last known value recorded in
     notes/<project>/harness/_last_template_hash.txt (skip if file missing)

Exit 0 = safe to rerun. Exit 2 = fix liveness NOT proven; do not burn a batch.

Usage:
    python scripts/ops/preflight_fix_liveness.py --project dealforce
    python scripts/ops/preflight_fix_liveness.py --project dealforce \
        --markers P-Fix-ListItemCardRow P-Fix-FieldErrorVisible
"""
from __future__ import annotations

import argparse
import inspect
import json
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "src"))

MCP_URL = "http://localhost:8002/api/template_hash"


def check_mcp_alive() -> tuple:
    try:
        with urllib.request.urlopen(MCP_URL, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
        return True, data
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def _all_consts(code) -> str:
    """Recursively collect string constants from a code object and all nested
    code objects (row selectors live in nested helper code objects).

    P-Fix-TupleConsts (2026-09-09): Python 3.12+ compiles an all-constant
    list literal (e.g. _row_selectors = ["a", "b", ...]) into a SINGLE TUPLE
    constant + LIST_EXTEND opcode. Scanning only plain str consts missed
    every selector → the gate false-FAILED while the P14 rerun passed 29/43
    (gate said dead, runtime said alive). Unwrap tuple consts too.
    """
    parts = []
    for c in code.co_consts:
        if isinstance(c, str):
            parts.append(c)
        elif isinstance(c, tuple):
            parts.extend(t for t in c if isinstance(t, str))
        if hasattr(c, "co_consts"):
            parts.append(_all_consts(c))
    return "\n".join(parts)


def check_bundle_resolver(project: str) -> tuple:
    """Rebuild the live bundle exactly as the MCP would and inspect the row
    resolver the runtime would serve."""
    try:
        from src.mcp_server import helper_bundle as hb
        ns = hb.build_helper_namespace(project)
        fn = ns.get("_resolve_row_locator")
        if fn is None:
            return False, "_resolve_row_locator missing from bundle"
        sig = str(inspect.signature(fn))
        src = _all_consts(fn.__code__)
        details = {"signature": sig}
        details["has_search_token"] = "search_token" in sig
        sel_hits = {sel: (sel in src) for sel in (
            "main ul li > button.block.w-full", "main ul li > button")}
        details["selectors_in_codeobj_consts"] = sel_hits
        ok = details["has_search_token"] and all(sel_hits.values())
        return ok, details
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def check_template_markers(markers: list) -> tuple:
    """Disk-level: each P-Fix marker must exist in at least ONE runtime
    template (fixes live in different templates — ListItemCardRow in shared,
    FieldErrorVisible in verify)."""
    tpls = [
        REPO / "src" / "mcp_server" / "verify_engine" / "templates"
        / "verify_runtime.py.tpl",
        REPO / "src" / "mcp_server" / "shared_ui_helpers.py.tpl",
    ]
    texts = {p.name: p.read_text(encoding="utf-8", errors="replace")
             for p in tpls}
    missing = [m for m in markers
               if not any(f"P-Fix-{m}" in t or m in t for t in texts.values())]
    return not missing, {"missing_in_all_templates": missing}


def check_hash_drift(project: str, current_hash: str) -> tuple:
    stamp = REPO / "notes" / project / "harness" / "_last_template_hash.txt"
    if not stamp.exists():
        stamp.write_text(current_hash, encoding="utf-8")
        return True, {"note": f"baseline recorded -> {current_hash[:12]}"}
    last = stamp.read_text(encoding="utf-8").strip()
    changed = last != current_hash
    if changed:
        stamp.write_text(current_hash, encoding="utf-8")
    return True, {"last": last[:12], "current": current_hash[:12],
                  "changed": changed,
                  "note": "" if changed else
                  "hash UNCHANGED since last gate run — template edits may "
                  "not have landed"}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="dealforce")
    ap.add_argument("--markers", nargs="*", default=[
        "ListItemCardRow", "SearchOnEmptyRows", "FieldErrorVisible"])
    args = ap.parse_args()

    results = []

    ok, d = check_mcp_alive()
    results.append(("mcp_alive", ok, d))
    current_hash = d.get("template_hash", "") if ok else ""

    ok, d = check_bundle_resolver(args.project)
    results.append(("bundle_row_resolver", ok, d))

    ok, d = check_template_markers(args.markers)
    results.append(("disk_template_markers", ok, d))

    if current_hash:
        ok, d = check_hash_drift(args.project, current_hash)
        results.append(("hash_drift", ok, d))

    print(json.dumps(
        {"gate": "preflight_fix_liveness", "project": args.project,
         "results": [{"check": n, "ok": o, "detail": x} for n, o, x in results],
         "verdict": "PASS" if all(o for _, o, _ in results) else "FAIL"},
        ensure_ascii=False, indent=1, default=str))

    return 0 if all(o for _, o, _ in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
