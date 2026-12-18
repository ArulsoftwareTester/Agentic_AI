"""Backfill ``StartUrl`` for existing DB cases (one-time migration, P0 Task 4).

Spec: harness-runtime-executability-precheck — "Resolved Questions" point 4 +
Task 4. Existing DB cases have ``StartUrl = NULL`` (the column was added by
Task 1's migration). New cases from the Python generators emit ``start_url``,
but legacy cases need a backfill that infers ``start_url`` from the existing
``TestStepComplete`` field (base64-encoded JSON of the case steps).

Derivation priority chain (reused from the generators — do NOT duplicate):
  (1) First step is navigate -> start_url = navigate target's URL (via
      ROUTE_TO_URL lookup in nav_menu_config.py).
  (2) First step is select/click on a global element (project navigator, header
      menu, user menu, breadcrumb, global header) -> start_url = "/home".
  (3) Otherwise (anomalous) -> start_url = "/home" (safest default).

The actual derivation is delegated to ``_derive_start_url`` in
``semantic_harness._60_generator.element_case_builder`` — the SAME helper the
case generators use. This script only (a) decodes TestStepComplete and
(b) classifies which priority branch fired (for the summary report).

Usage (from the scripts/ dir or the repo root with scripts/ on PYTHONPATH):
    $env:HARNESS_DB_CONN_STR = "<Azure SQL connection string>"
    python -m semantic_harness._85_backfill.backfill_start_url

    # Or without the env var (falls back to appsettings.json):
    python -m semantic_harness._85_backfill.backfill_start_url

    # Or run the file directly:
    python CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/_85_backfill/backfill_start_url.py
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Add scripts/ to sys.path so ``import semantic_harness...`` works whether the
# script is run as a module (``python -m ...``) or as a file.
# File location: <repo>/scripts/semantic_harness/_85_backfill/backfill_start_url.py
#   parents[0] = _85_backfill
#   parents[1] = semantic_harness
#   parents[2] = scripts   <- need this on sys.path
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import pymssql  # type: ignore

from semantic_harness._60_generator.element_case_builder import (
    _GLOBAL_ELEMENT_PATTERNS,
    _default_start_url,
    _derive_start_url,
    _is_navigate_action,
)

# ── DB connection string resolution ─────────────────────────────────────────
# SECURITY: prefer the HARNESS_DB_CONN_STR env var (per workspace rule
# case-fail-diagnostic-sop.md). Fall back to reading appsettings.json at
# runtime so the script is runnable without manual setup; NO credentials are
# hardcoded in this file.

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

    Mirrors the pattern in verify_row_spec_in_db.py / case_importer._get_connection.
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
        wrong shape). Callers should default to ``_DEFAULT_START_URL`` on error.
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


# ── Branch classification (for the summary report only) ─────────────────────
#
# This mirrors the priority chain inside _derive_start_url so the summary can
# report how many cases fell into each branch. It does NOT duplicate the
# derivation logic — the actual start_url always comes from _derive_start_url.

def _classify_branch(steps: List[Dict[str, Any]]) -> str:
    """Classify which derivation priority branch fired (for reporting only).

    Returns one of ``"navigate"`` / ``"global"`` / ``"default"``.
    """
    if not steps or not isinstance(steps[0], dict):
        return "default"
    first = steps[0]
    action_text = (first.get("action") or "").strip()

    # Priority 1: first step is navigate
    if _is_navigate_action(action_text):
        return "navigate"

    # Priority 2: first step is select/click on a global element
    action_lower = action_text.lower()
    intent = first.get("intent_hint") or {}
    if isinstance(intent, dict):
        target = intent.get("target") or {}
        if isinstance(target, dict):
            sem_loc = target.get("semantic_locator") or {}
            if isinstance(sem_loc, dict) and sem_loc.get("context") == "menu":
                return "global"
    if action_lower.startswith(("select", "click")) and _GLOBAL_ELEMENT_PATTERNS.search(action_text):
        return "global"

    # Priority 3: anomalous
    return "default"


# ── Main backfill ───────────────────────────────────────────────────────────

def main() -> int:
    conn_str = _load_conn_str()
    print("Connecting to DB (pymssql, TDS 7.4)...")
    conn = _connect(conn_str)
    cursor = conn.cursor()

    # Count rows needing backfill
    cursor.execute("SELECT COUNT(*) FROM TestCaseEntity WHERE StartUrl IS NULL")
    total_null = cursor.fetchone()[0]
    print(f"Rows with StartUrl IS NULL: {total_null}")
    if total_null == 0:
        print("Nothing to backfill. Exiting.")
        conn.close()
        return 0

    # Fetch all rows needing backfill (Id, TestName, TestStepComplete)
    cursor.execute(
        "SELECT Id, TestName, TestStepComplete "
        "FROM TestCaseEntity "
        "WHERE StartUrl IS NULL "
        "ORDER BY Id"
    )
    rows = cursor.fetchall()

    branch_counts: Dict[str, int] = {"navigate": 0, "global": 0, "default": 0}
    warnings = 0
    processed = 0
    updated = 0
    sample: List[Tuple[Any, str, str, str]] = []

    pending: List[Tuple[str, Any]] = []  # (start_url, case_id)

    for row in rows:
        case_id, test_name, tsc_b64 = row[0], row[1], row[2]
        steps, err = _decode_steps(tsc_b64)
        if err:
            start_url = _default_start_url()
            branch = "default"
            warnings += 1
            name_preview = str(test_name)[:40] if test_name else "<NULL>"
            print(f"  WARN case_id={case_id} name={name_preview!r}: {err} -> default {start_url}")
        else:
            start_url = _derive_start_url(steps)
            branch = _classify_branch(steps)

        branch_counts[branch] += 1
        pending.append((start_url, case_id))
        if len(sample) < 10:
            name_preview = str(test_name)[:50] if test_name else "<NULL>"
            sample.append((case_id, name_preview, start_url, branch))

        # Batch UPDATE + commit every BATCH_SIZE rows
        if len(pending) >= BATCH_SIZE:
            _flush(cursor, pending)
            conn.commit()
            updated += len(pending)
            processed += len(pending)
            pending.clear()
            print(f"  Progress: {processed}/{total_null} rows updated (committed batch)")

    # Flush remaining
    if pending:
        _flush(cursor, pending)
        conn.commit()
        updated += len(pending)
        processed += len(pending)
        pending.clear()
        print(f"  Progress: {processed}/{total_null} rows updated (final commit)")

    conn.close()

    # Verify: count remaining NULL StartUrl
    conn2 = _connect(conn_str)
    c2 = conn2.cursor()
    c2.execute("SELECT COUNT(*) FROM TestCaseEntity WHERE StartUrl IS NULL")
    remaining_null = c2.fetchone()[0]
    conn2.close()

    # ── Summary ────────────────────────────────────────────────────────────
    print()
    print("=" * 70)
    print("BACKFILL SUMMARY")
    print("=" * 70)
    print(f"Total rows processed: {processed}")
    print(f"Total rows updated:    {updated}")
    print(f"Warnings (defaulted):  {warnings}")
    print("Count per derivation branch:")
    for k in ("navigate", "global", "default"):
        print(f"  {k:9s}: {branch_counts[k]}")
    print(f"Remaining StartUrl IS NULL: {remaining_null}")
    print()
    print("Sample of 10 inferred start_urls (for manual spot-check):")
    for case_id, name, url, branch in sample:
        print(f"  case_id={case_id}  url={url:14s} branch={branch:9s} name={name}")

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
