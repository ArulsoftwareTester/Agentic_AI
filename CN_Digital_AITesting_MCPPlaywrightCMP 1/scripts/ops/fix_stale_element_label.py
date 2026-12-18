#!/usr/bin/env python
"""Surgical stale-element-label fix for already-imported cases.

When the deployed app renames a visible element (e.g. a search placeholder)
after cases were generated, the affected cases keep the OLD label in four
columns and fail at runtime with ELEMENT_NOT_FOUND even though the element
is simply renamed:

  - TestName           — display name (plain text)
  - TestCaseDetail     — human-readable step list (plain text)
  - TestStepComplete   — base64 JSON, per-step action/expectation texts
  - IntentHints        — plain JSON, per-step recorded Target.label
                         (FastPath consumes these at runtime)

This tool rewrites the old label to the live label in all four columns,
preserving each column's original storage encoding (base64 stays base64)
and validating JSON columns before writing. Pair it with an
``element_remap`` entry in live_ui_overrides so FUTURE generation uses the
live label directly (this script only repairs already-imported cases).

Safety rails:
  - DRY-RUN by default; pass --apply to write.
  - Only touches cases that actually contain the old label.
  - JSON columns must still parse after the rewrite or the case is skipped.

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python scripts/ops/fix_stale_element_label.py \
        --old "Search RFP name…" --new "Search RFP Name, ppportunity Name or deal ID…" \
        --case-ids 1018770022748786688,1018770024602669056 --apply
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from semantic_harness._90_pipeline import case_importer as ci  # noqa: E402


def _decode(raw: str) -> tuple[str, bool]:
    """Decode a backend column best-effort; return (text, was_base64)."""
    try:
        return base64.b64decode(raw).decode("utf-8"), True
    except Exception:
        return raw, False


def _encode(text: str, was_base64: bool) -> str:
    if was_base64:
        return base64.b64encode(text.encode("utf-8")).decode("ascii")
    return text


def _rewrite_json(text: str, old: str, new: str) -> str | None:
    """Replace in a JSON column; return None when the result no longer parses."""
    if old not in text:
        return None
    patched = text.replace(old, new)
    try:
        json.loads(patched)
    except Exception:
        return None
    return patched


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--old", required=True, help="stale label to replace")
    ap.add_argument("--new", required=True, help="live label to write")
    ap.add_argument("--case-ids", default="",
                    help="comma-separated TestCaseEntity.Id list; "
                         "omit to auto-detect via LIKE across the project")
    ap.add_argument("--project-id", default="1013446403617202176")
    ap.add_argument("--apply", action="store_true",
                    help="write changes (default: dry-run)")
    args = ap.parse_args()

    old, new = args.old, args.new
    like = f"%{old}%"
    conn = ci._get_connection(ci.DEFAULT_CONN_STR)
    try:
        cur = conn.cursor()
        if args.case_ids:
            ids = [int(x) for x in args.case_ids.split(",") if x.strip()]
        else:
            ci._execute(
                cur,
                "SELECT Id FROM TestCaseEntity WHERE ProjectId=%s "
                "AND BaseIsDelete=0 AND (TestName LIKE %s "
                " OR CAST(TestCaseDetail AS varchar(max)) LIKE %s "
                " OR CAST(TestStepComplete AS varchar(max)) LIKE %s "
                " OR CAST(IntentHints AS varchar(max)) LIKE %s) ORDER BY Id",
                (args.project_id, like, like, like, like), conn)
            ids = [int(r[0]) for r in cur.fetchall()]
        if not ids:
            print("no cases reference the old label — nothing to do")
            return 0

        idl = ",".join(str(i) for i in ids)
        ci._execute(
            cur,
            f"SELECT Id, TestName, "
            f"ISNULL(CAST(TestCaseDetail AS varchar(max)),''), "
            f"ISNULL(CAST(TestStepComplete AS varchar(max)),''), "
            f"ISNULL(CAST(IntentHints AS varchar(max)),'') "
            f"FROM TestCaseEntity WHERE Id IN ({idl}) ORDER BY Id",
            (), conn)
        rows = cur.fetchall()

        changed: list[tuple] = []
        for cid, name, detail, tsc_raw, hints_raw in rows:
            tsc_text, tsc_b64 = _decode(tsc_raw)
            hints_text, hints_b64 = _decode(hints_raw)
            hits = {
                "name": old in (name or ""),
                "detail": old in (detail or ""),
                "tsc": old in tsc_text,
                "hints": old in hints_text,
            }
            if not any(hits.values()):
                print(f"  skip {cid}: no occurrence of old label")
                continue
            new_name = name.replace(old, new) if hits["name"] else None
            new_detail = detail.replace(old, new) if hits["detail"] else None
            new_tsc = _rewrite_json(tsc_text, old, new) if hits["tsc"] else None
            new_hints = _rewrite_json(hints_text, old, new) if hits["hints"] else None
            if hits["tsc"] and new_tsc is None:
                print(f"  !! {cid}: TestStepComplete would not parse after "
                      f"rewrite — case skipped")
                continue
            if hits["hints"] and new_hints is None:
                print(f"  !! {cid}: IntentHints would not parse after "
                      f"rewrite — case skipped")
                continue
            changed.append((
                new_name if new_name is not None else name,
                new_detail if new_detail is not None else detail,
                _encode(new_tsc, tsc_b64) if new_tsc is not None else tsc_raw,
                new_hints if new_hints is not None else hints_raw,
                cid,
            ))
            print(f"  plan {cid}: "
                  + " ".join(k for k, v in hits.items() if v)
                  + (" [APPLY]" if args.apply else " [dry-run]"))

        if args.apply and changed:
            for name_v, detail_v, tsc_v, hints_v, cid in changed:
                ci._execute(
                    cur,
                    "UPDATE TestCaseEntity SET TestName=%s, TestCaseDetail=%s, "
                    "TestStepComplete=%s, IntentHints=%s WHERE Id=%s",
                    (name_v, detail_v, tsc_v, hints_v, cid), conn)
            conn.commit()
            print(f"applied: {len(changed)} case(s) updated")
        else:
            print(f"dry-run: {len(changed)} case(s) would be updated "
                  f"(pass --apply to write)")

        # post-verify
        ci._execute(
            cur,
            "SELECT COUNT(*) FROM TestCaseEntity WHERE ProjectId=%s "
            "AND BaseIsDelete=0 AND (TestName LIKE %s "
            " OR CAST(TestCaseDetail AS varchar(max)) LIKE %s "
            " OR CAST(TestStepComplete AS varchar(max)) LIKE %s "
            " OR CAST(IntentHints AS varchar(max)) LIKE %s)",
            (args.project_id, like, like, like, like), conn)
        left = int(cur.fetchone()[0])
        print(f"post-verify: cases still referencing old label = {left}")
        return 0 if (not args.apply or left == 0) else 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
