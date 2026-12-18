"""Backfill ``StartUrl`` for existing DB cases (one-time migration, P0 Task 4).

Spec: harness-runtime-executability-precheck "Resolved Questions" point 4 +
Task 4. Existing DB cases have ``StartUrl = NULL`` or empty (the column was
added by Task 1's migration). New cases from the Python generators emit
``start_url``, but legacy cases need a backfill that infers ``start_url`` from
the existing ``TestStepComplete`` field (base64-encoded JSON of the case
steps).

Derivation priority chain (reused from the generators — do NOT duplicate):
  (1) First step is navigate -> start_url = navigate target's URL (via
      ROUTE_TO_URL lookup in nav_menu_config.py).
  (2) First step is select/click on a global element (project navigator,
      header menu, user menu, breadcrumb, global header) -> start_url = "/home".
  (3) Otherwise (anomalous) -> start_url = "/home" (safest default).

The actual derivation is delegated to ``_derive_start_url`` in
``semantic_harness._60_generator.element_case_builder`` — the SAME helper the
case generators use. This script only (a) decodes TestStepComplete and
(b) writes the derived URL back to the ``StartUrl`` column.

Counting semantics (per Task 4 spec — ``[Backfill] processed=N updated=N skipped=N``):
  - processed = rows examined that need backfill (StartUrl IS NULL OR = '')
  - updated   = rows whose TestStepComplete decoded successfully and a URL was
                written (always derived, possibly the "/home" default)
  - skipped   = rows whose TestStepComplete could not be decoded (NULL / empty
                / bad base64 / bad JSON / wrong shape) — left untouched for
                manual review

Usage (from the scripts/ dir or the repo root with scripts/ on PYTHONPATH):
    $env:HARNESS_DB_CONN_STR = "<Azure SQL connection string>"
    python -m semantic_harness._90_pipeline.backfill_start_url

    # Preview without writing:
    python -m semantic_harness._90_pipeline.backfill_start_url --dry-run

    # Or run the file directly:
    python CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/_90_pipeline/backfill_start_url.py --dry-run
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Add scripts/ to sys.path so ``import semantic_harness...`` works whether the
# script is run as a module (``python -m ...``) or as a file.
# File location: <repo>/scripts/semantic_harness/_90_pipeline/backfill_start_url.py
#   parents[0] = _90_pipeline
#   parents[1] = semantic_harness
#   parents[2] = scripts   <- need this on sys.path
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import pymssql  # type: ignore

from semantic_harness._60_generator.element_case_builder import (
    _default_start_url,
    _derive_start_url,
)

# ── DB connection string resolution ─────────────────────────────────────────
# Reuse the find_suite_info.py pattern: read DBConnectionString from
# appsettings.json. SECURITY: prefer the HARNESS_DB_CONN_STR env var (per
# workspace rule case-fail-diagnostic-sop.md). NO credentials are hardcoded.

# Candidate appsettings.json paths (source first, then bin/Debug copy).
_APPSETTINGS_CANDIDATES = [
    r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright"
    r"\YiSha.Web\YiSha.Admin.WebApi\appsettings.json",
    r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright"
    r"\YiSha.Web\YiSha.Admin.WebApi\bin\Debug\net8.0\appsettings.json",
]

BATCH_SIZE = 100


def _load_conn_str() -> str:
    """Load the DB connection string.

    Priority:
      1. ``HARNESS_DB_CONN_STR`` env var (per workspace security rule).
      2. ``DBConnectionString`` value from appsettings.json (regex-extracted;
         the file contains JSON-with-comments so json.loads would choke).

    Raises:
        RuntimeError: if no connection string can be resolved.
    """
    env = os.environ.get("HARNESS_DB_CONN_STR", "").strip()
    if env:
        return env
    for path in _APPSETTINGS_CANDIDATES:
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                text = f.read()
        except FileNotFoundError:
            continue
        m = re.search(r'"DBConnectionString":\s*"([^"]+)"', text)
        if m:
            return m.group(1)
    raise RuntimeError(
        "Could not load DB connection string. Set $env:HARNESS_DB_CONN_STR "
        "or ensure appsettings.json exists at one of: "
        + ", ".join(_APPSETTINGS_CANDIDATES)
    )


def _parse_conn_str(conn_str: str) -> Dict[str, Any]:
    """Parse a SQL Server connection string into pymssql connect kwargs.

    Mirrors the pattern in find_suite_info.py / case_importer._get_connection.
    """
    parts: Dict[str, str] = {}
    for part in conn_str.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            parts[k.strip()] = v.strip()

    raw_server = parts.get("Server") or parts.get("Data Source") or ""
    raw_server = raw_server.replace("tcp:", "")
    if "," in raw_server:
        host, port_str = raw_server.rsplit(",", 1)
        port = int(port_str.strip()) if port_str.strip().isdigit() else 1433
    else:
        host, port = raw_server, 1433

    return {
        "server": host,
        "port": port,
        "user": parts.get("User ID") or parts.get("Uid") or "",
        "password": parts.get("Password") or parts.get("Pwd") or "",
        "database": parts.get("Database") or parts.get("Initial Catalog") or "",
        "tds_version": "7.4",  # Azure SQL requires TDS 7.3+; 7.4 auto-encrypts
    }


def _connect(conn_str: str):
    """Open a pymssql connection from a connection string."""
    return pymssql.connect(**_parse_conn_str(conn_str))


# ── TestStepComplete decoding ───────────────────────────────────────────────

def _decode_steps(tsc_b64: Optional[str]) -> Tuple[List[Dict[str, Any]], str]:
    """Decode TestStepComplete (base64 JSON) into the case steps list.

    Args:
        tsc_b64: The raw TestStepComplete column value (base64-encoded JSON
            of ``{"steps": [...], ...}``).

    Returns:
        (steps, error_msg). On success error_msg is "". On failure steps is
        ``[]`` and error_msg describes why (empty / bad base64 / bad JSON /
        wrong shape). Callers should skip these rows for manual review.
    """
    if not tsc_b64:
        return [], "empty TestStepComplete"
    try:
        decoded = base64.b64decode(tsc_b64).decode("utf-8")
    except Exception as e:  # base64 / unicode decode failure
        return [], f"base64 decode error: {e}"
    try:
        data = json.loads(decoded)
    except Exception as e:
        return [], f"json parse error: {e}"
    if not isinstance(data, dict):
        return [], f"decoded JSON is not a dict (type={type(data).__name__})"
    steps = data.get("steps", [])
    if not isinstance(steps, list):
        return [], "steps field is not a list"
    return steps, ""


# ── Main backfill ───────────────────────────────────────────────────────────

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backfill StartUrl for existing TestCaseEntity rows."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview the derived start_urls without writing to the DB.",
    )
    args = parser.parse_args(argv)

    conn_str = _load_conn_str()
    mode = "DRY-RUN" if args.dry_run else "WRITE"
    print(f"Connecting to DB (pymssql, TDS 7.4) — mode={mode}...")
    conn = _connect(conn_str)
    cursor = conn.cursor()

    # Count rows needing backfill (StartUrl IS NULL OR empty string).
    cursor.execute(
        "SELECT COUNT(*) FROM TestCaseEntity "
        "WHERE StartUrl IS NULL OR StartUrl = ''"
    )
    total_pending = cursor.fetchone()[0]
    print(f"Rows needing backfill (StartUrl IS NULL OR ''): {total_pending}")
    if total_pending == 0:
        print("Nothing to backfill. Exiting.")
        conn.close()
        return 0

    # Fetch all rows needing backfill.
    # NOTE: The TestCaseEntity primary key column is ``Id`` (not TestCaseId);
    # ``TestCaseId`` is the conceptual identifier referenced in the task spec.
    cursor.execute(
        "SELECT Id, TestName, TestStepComplete "
        "FROM TestCaseEntity "
        "WHERE StartUrl IS NULL OR StartUrl = '' "
        "ORDER BY Id"
    )
    rows = cursor.fetchall()

    processed = 0
    updated = 0
    skipped = 0
    pending: List[Tuple[str, Any]] = []  # (start_url, case_id)
    sample: List[Tuple[Any, str, str]] = []  # (case_id, start_url, test_name)

    for row in rows:
        case_id, test_name, tsc_b64 = row[0], row[1], row[2]
        processed += 1
        steps, err = _decode_steps(tsc_b64)
        if err:
            skipped += 1
            name_preview = str(test_name)[:40] if test_name else "<NULL>"
            print(f"  SKIP case_id={case_id} name={name_preview!r}: {err}")
            continue

        # Decode succeeded — derive start_url (always returns a non-empty URL;
        # falls back to "/home" when the first step is anomalous / empty).
        start_url = _derive_start_url(steps)
        updated += 1
        pending.append((start_url, case_id))
        if len(sample) < 10:
            name_preview = str(test_name)[:50] if test_name else "<NULL>"
            sample.append((case_id, start_url, name_preview))

        # Batch UPDATE + commit every BATCH_SIZE rows (skip in dry-run).
        if not args.dry_run and len(pending) >= BATCH_SIZE:
            _flush(cursor, pending)
            conn.commit()
            pending.clear()
            print(f"  [Backfill] processed={processed} updated={updated} skipped={skipped} (committed batch)")

    # Flush remaining (skip in dry-run).
    if not args.dry_run and pending:
        _flush(cursor, pending)
        conn.commit()
        pending.clear()

    conn.close()

    # ── Summary ────────────────────────────────────────────────────────────
    print()
    print("=" * 70)
    print(f"BACKFILL SUMMARY ({mode})")
    print("=" * 70)
    print(f"[Backfill] processed={processed} updated={updated} skipped={skipped}")
    if args.dry_run:
        print("DRY-RUN: no rows were written to the DB.")
    else:
        # Verify: count remaining NULL/empty StartUrl.
        conn2 = _connect(conn_str)
        c2 = conn2.cursor()
        c2.execute(
            "SELECT COUNT(*) FROM TestCaseEntity "
            "WHERE StartUrl IS NULL OR StartUrl = ''"
        )
        remaining = c2.fetchone()[0]
        conn2.close()
        print(f"Remaining rows with StartUrl IS NULL OR '': {remaining}")

    if sample:
        print()
        print("Sample of 10 derived start_urls (for manual spot-check):")
        for case_id, url, name in sample:
            print(f"  case_id={case_id}  url={url:14s} name={name}")

    return 0


def _flush(cursor, updates: List[Tuple[str, Any]]) -> None:
    """Execute pending UPDATEs for one batch."""
    for start_url, case_id in updates:
        cursor.execute(
            "UPDATE TestCaseEntity SET StartUrl = %s WHERE Id = %s",
            (start_url, case_id),
        )


if __name__ == "__main__":
    sys.exit(main())
