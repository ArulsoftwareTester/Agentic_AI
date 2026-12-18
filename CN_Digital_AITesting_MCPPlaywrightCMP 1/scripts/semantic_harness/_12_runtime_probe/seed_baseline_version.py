"""One-shot seed migration — version master row + BaselineVersion backfill.

Spec: versioned-baseline-drift-triage (Task 1.3, master-data revision). The
versioned drift pipeline diffs census batches BY VERSION PAIR (each
version's newest batch), but every batch created before the versioned
migration carries an empty ``BaselineVersion`` — the version-pair selector
refuses to touch empty-version batches (stale snapshots must not pollute
the diff), so the very first legacy baseline has to be written ONCE by this
script. Since the version-master revision the stamp is the STABLE
VersionCode proxy key from ``DriftVersionMasterEntity`` (NOT the raw
version string — renaming the formal version name later is a ONE-ROW edit
on the master table):

  1. RESOLVE-OR-CREATE the master row via POST
     /TestCase/ResolveDriftVersionMaster (Source="seed", DisplayName
     defaults to ``v1.1-legacy``, overridable via ``--display``; when the
     latest batch already carries a stamp, THAT stamp becomes the raw text
     so the master row always matches the DB data). Idempotent: an existing
     row with the same DisplayName/VersionCode is returned unchanged.
     ``--code`` skips resolution and targets an EXISTING master row by its
     VersionCode (error when missing — the script never invents codes).
  2. BACKFILL the project's NEWEST census batch: rows with an empty
     ``BaselineVersion`` are stamped with the master row's VersionCode.
  3. OLDER batches stay EMPTY-version (they never join any diff —
     deliberately, per spec: "更旧批次留空版本、不参与 diff").
  4. IDEMPOTENT: rows already stamped with a version are skipped (the
     UPDATE only touches rows with an empty version) and the script NEVER
     overwrites an existing stamp — a fully-stamped batch whose stamp
     differs from the master's VersionCode is refused with a warning
     (pass ``--code`` to align with the correct master row).

This script does NOT belong to the probe's regular logic — it is a manual,
run-once migration step. ``drift_detector`` fails with a pointer to this
script when the previous version has no census batch (fail-fast, no
implicit backfill).

Access: the master row goes through the backend API (DriftApiClient — the
VersionCode allocation logic lives server-side); the batch backfill uses
the project's existing direct-DB convention (the same ``case_importer``
connection helpers the drift detector's suite sync uses — pymssql when
available, else pyodbc; connection string from the ``HARNESS_DB_CONN_STR``
env var, never hardcoded), because the backend API has no endpoint for
stamping EXISTING batches (ImportDomCensusSnapshot only creates new ones).

Usage (PowerShell)::

    # No env var needed since Task 0.1 (spec: role-permission-handling-and-
    # case-dualization): the connection string is auto-discovered from
    # YiSha.Admin.WebApi/Web appsettings.json (JSONC comment-tolerant; the
    # SystemConfig:DBConnectionString node, else any string value containing
    # "Data Source="/"Server="). HARNESS_DB_CONN_STR still overrides.
    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.seed_baseline_version --project dealforce
    # overrides:
    python -m semantic_harness._12_runtime_probe.seed_baseline_version `
        --project dealforce --display v1.1-legacy --code V1
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from semantic_harness._12_runtime_probe.drift_api_client import DriftApiClient
from semantic_harness._12_runtime_probe.drift_detector import (
    _resolve_project_id,
)
from semantic_harness._90_pipeline import case_importer

logger = logging.getLogger(__name__)

# Default seed display name (Task 1.3: the pre-versioning baseline — the
# human-facing formal name; the census stamp gets the master row's
# auto-allocated stable VersionCode).
SEED_DISPLAY_DEFAULT = "v1.1-legacy"


# ── Connection-string discovery (spec: role-permission-handling-and-case-
#    dualization Task 0.1 — the HARNESS_DB_CONN_STR-only contract failed when
#    the env var was unset; the seed now READS the connection string from the
#    backend's appsettings.json, comment-tolerant) ────────────────────────────

def _strip_json_comments(text: str) -> str:
    """Strip ``//`` and ``/* */`` comments OUTSIDE string literals.

    The YiSha appsettings files are JSONC (inline ``//`` comments everywhere),
    and naive ``text.split('//')`` stripping would also cut URLs INSIDE quoted
    values (``"http://localhost:5001"``). This scanner only treats ``//`` as a
    comment opener when it is not inside a double-quoted string (``\\``
    escapes honored). The output is parseable by :func:`json.loads`.
    """
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            newline = text.find("\n", i)
            # Keep the newline itself so line numbers survive for error msgs.
            i = n if newline < 0 else newline
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _iter_string_values(node) -> Iterator[str]:
    """Yield every string leaf of a parsed JSON tree (dict/list aware)."""
    if isinstance(node, dict):
        for value in node.values():
            yield from _iter_string_values(value)
    elif isinstance(node, list):
        for value in node:
            yield from _iter_string_values(value)
    elif isinstance(node, str):
        yield node


def _looks_like_conn_str(value: str) -> bool:
    lowered = value.lower()
    return "data source=" in lowered or "server=" in lowered


def _extract_conn_str(payload: dict) -> str:
    """SystemConfig node's DBConnectionString first, then ANY string value in
    the document that looks like an ADO.NET/SQL connection string (the task's
    "DBConnectionString 不在顶层就遍历所有字符串值" fallback)."""
    system_config = payload.get("SystemConfig")
    if isinstance(system_config, dict):
        for key in ("DBConnectionString", "DbConnectionString", "ConnectionString"):
            value = system_config.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    for value in _iter_string_values(payload):
        if _looks_like_conn_str(value):
            return value.strip()
    return ""


def _appsettings_candidates() -> list:
    """appsettings.json candidates of the C# backend, discovered by walking up
    from this file (…/CMP/scripts/semantic_harness/_12_runtime_probe → repo
    root). YiSha.Admin.WebApi FIRST — its DB is the one the seed's API client
    (localhost:5001) talks to, so the direct-DB backfill and the API master row
    always land in the same database; YiSha.Admin.Web is the fallback."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        yisha_web = parent / "CN_Digital_AITesting_MCPPlaywright" / "YiSha.Web"
        if yisha_web.is_dir():
            return [
                yisha_web / "YiSha.Admin.WebApi" / "appsettings.json",
                yisha_web / "YiSha.Admin.Web" / "appsettings.json",
            ]
    return []


def resolve_conn_str_from_appsettings(explicit: str = "") -> str:
    """Resolve the DB connection string: ``explicit`` → ``HARNESS_DB_CONN_STR``
    env var → appsettings.json discovery (comment-tolerant JSONC parsing).

    Returns "" when nothing resolves — the caller raises with a pointer to
    this chain so the operator never stares at a bare driver error.
    """
    if (explicit or "").strip():
        return explicit.strip()
    env = os.environ.get("HARNESS_DB_CONN_STR", "")
    if env.strip():
        return env.strip()
    override = os.environ.get("HARNESS_APPSETTINGS_PATH", "")
    candidates = (
        [Path(override)] if override.strip() else _appsettings_candidates()
    )
    for path in candidates:
        if not path.is_file():
            continue
        try:
            raw = path.read_text(encoding="utf-8")
            payload = json.loads(_strip_json_comments(raw))
            conn = _extract_conn_str(payload)
        except (OSError, ValueError) as exc:
            logger.warning(
                "[SeedVersion] could not parse %s: %s", path, exc,
            )
            continue
        if conn:
            logger.info(
                "[SeedVersion] DB connection string resolved from %s", path,
            )
            return conn
    return ""


# ── DB helpers (thin, conn-injected → unit-testable with a fake conn) ───────

def _find_latest_census_batch(conn, project_id: int) -> str:
    """BatchId of the project's newest census batch ("" when none).

    "Newest" = highest Id (rows are inserted batch-at-once, so the max Id
    always belongs to the latest batch — the same newest-first convention
    GetDomCensusBatches exposes). ``BaseIsDelete = 0`` follows the YiSha
    BaseEntity convention used by every other direct-DB query in this repo.
    """
    cursor = conn.cursor()
    case_importer._execute(
        cursor,
        "SELECT TOP 1 BatchId FROM DomCensusSnapshotEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 "
        "ORDER BY Id DESC",
        (project_id,),
        conn,
    )
    row = cursor.fetchone()
    return str(row[0] or "").strip() if row else ""


def _count_unstamped_rows(conn, project_id: int, batch_id: str) -> int:
    """Rows of ``batch_id`` still carrying an empty BaselineVersion."""
    cursor = conn.cursor()
    case_importer._execute(
        cursor,
        "SELECT COUNT(*) FROM DomCensusSnapshotEntity "
        "WHERE ProjectId = %s AND BatchId = %s AND BaseIsDelete = 0 "
        "AND (BaselineVersion IS NULL OR BaselineVersion = '')",
        (project_id, batch_id),
        conn,
    )
    row = cursor.fetchone()
    return int(row[0] or 0) if row else 0


def _existing_stamp_version(conn, project_id: int, batch_id: str) -> str:
    """First non-empty BaselineVersion found inside ``batch_id`` ("" when all
    rows are unstamped) — used for the idempotency skip / refuse checks."""
    cursor = conn.cursor()
    case_importer._execute(
        cursor,
        "SELECT TOP 1 BaselineVersion FROM DomCensusSnapshotEntity "
        "WHERE ProjectId = %s AND BatchId = %s AND BaseIsDelete = 0 "
        "AND BaselineVersion IS NOT NULL AND BaselineVersion <> ''",
        (project_id, batch_id),
        conn,
    )
    row = cursor.fetchone()
    return str(row[0] or "").strip() if row else ""


# ── Master-row resolution (API-backed) ──────────────────────────────────────

def _find_master_by_code(
    client: DriftApiClient, project_id: int, version_code: str,
) -> dict:
    """Master row with ``version_code`` (case-insensitive) or None."""
    wanted = version_code.strip().lower()
    for master in client.get_drift_version_master_list(project_id):
        if str(master.get("VersionCode") or "").strip().lower() == wanted:
            return master
    return None


def _resolve_seed_master(
    client: DriftApiClient,
    project_id: int,
    display: str,
    code: str,
    existing_stamp: str,
) -> dict:
    """Resolve-or-create the seed master row (Source="seed").

    ``code`` → target an EXISTING row by VersionCode (RuntimeError when
    missing — never invent codes). Otherwise the raw text is the existing
    batch stamp when present (master always matches the DB data) and the
    ``display`` name otherwise; ResolveDriftVersionMaster returns the
    matching row or creates one with the next auto VersionCode.
    """
    if code.strip():
        master = _find_master_by_code(client, project_id, code)
        if master is None:
            raise RuntimeError(
                f"no drift version master row with VersionCode="
                f"{code.strip()!r} for project_id={project_id} — create it "
                "first (SaveDriftVersionMaster / platform UI) or drop --code "
                "to resolve-or-create by display name"
            )
        return master
    raw = existing_stamp or display.strip()
    if not raw:
        raise RuntimeError("seed version must be a non-empty string (--display)")
    return client.resolve_drift_version_master(
        project_id, raw_version=raw, source="seed",
    )


# ── Seed (one-shot, idempotent) ─────────────────────────────────────────────

def seed_baseline_version(
    project_id: int,
    display: str = SEED_DISPLAY_DEFAULT,
    code: str = "",
    conn=None,
    client=None,
    conn_str: str = "",
) -> int:
    """Resolve-or-create the seed master row, then stamp the latest batch.

    The project's NEWEST census batch gets ``BaselineVersion =
    <master.VersionCode>`` on its still-empty rows (one-shot). Idempotent:
    the UPDATE only touches rows whose BaselineVersion is still empty —
    already-stamped rows are skipped, and an existing stamp is never
    overwritten (a fully-stamped batch whose stamp differs from the master's
    VersionCode is REFUSED with a warning).

    Args:
        project_id: DB project id.
        display: Formal display name for the resolve-or-create call
            (default ``v1.1-legacy``). Ignored when ``code`` is given or the
            latest batch already carries a stamp (that stamp wins so the
            master row always matches the DB data).
        code: Optional existing VersionCode to target directly (skips
            resolve-or-create; error when the row does not exist).
        conn: Optional injected DB connection (tests); a case_importer
            connection is opened otherwise.
        client: Optional injected DriftApiClient (tests); a real client is
            constructed otherwise.
        conn_str: Optional explicit DB connection string override (only used
            when ``conn`` is not injected; empty → HARNESS_DB_CONN_STR →
            appsettings.json discovery, see resolve_conn_str_from_appsettings).

    Returns:
        Number of rows actually backfilled (0 = already seeded / nothing
        to seed / batch stamp refused).
    """
    # Fail-fast arg validation BEFORE any DB/API access (the same contract
    # as the pre-master revision: an empty version arg is rejected up front).
    if not (code or "").strip() and not (display or "").strip():
        raise RuntimeError("seed version must be a non-empty string (--display)")

    owned_conn = conn is None
    if owned_conn:
        conn_str = resolve_conn_str_from_appsettings(conn_str)
        if not conn_str:
            raise RuntimeError(
                "no DB connection string resolved — set HARNESS_DB_CONN_STR, "
                "pass conn_str=, or ensure YiSha.Admin.WebApi/Web "
                "appsettings.json carries SystemConfig:DBConnectionString"
            )
        conn = case_importer._get_connection(conn_str)
    try:
        batch_id = _find_latest_census_batch(conn, project_id)
        if not batch_id:
            logger.info(
                "[SeedVersion] project_id=%d has no census batches — "
                "nothing to seed", project_id,
            )
            return 0
        existing = _existing_stamp_version(conn, project_id, batch_id)

        client = client or DriftApiClient()
        master = _resolve_seed_master(
            client, project_id, display, code, existing,
        )
        version_code = str(master.get("VersionCode") or "").strip()
        if not version_code:
            raise RuntimeError(
                "drift version master row returned without a VersionCode — "
                "cannot stamp the census batch"
            )
        logger.info(
            "[SeedVersion] master row — id=%s code=%s display=%r source=%s",
            master.get("Id"), version_code,
            master.get("DisplayName") or "", master.get("Source") or "",
        )

        unstamped = _count_unstamped_rows(conn, project_id, batch_id)
        if unstamped == 0:
            if existing == version_code:
                logger.info(
                    "[SeedVersion] latest batch %s is already stamped with "
                    "BaselineVersion='%s' — idempotent skip", batch_id,
                    version_code,
                )
            else:
                logger.warning(
                    "[SeedVersion] latest batch %s is fully stamped with "
                    "BaselineVersion='%s' (master code '%s') — skipping "
                    "(this one-shot script never overwrites a version "
                    "stamp; pass --code %s to align with that master row)",
                    batch_id, existing or "?", version_code, existing or "V1",
                )
            return 0
        if existing and existing != version_code:
            logger.warning(
                "[SeedVersion] latest batch %s mixes BaselineVersion='%s' "
                "with empty rows (master code '%s') — refusing to stamp "
                "(mixing versions inside one batch would pollute the "
                "version-pair diff)",
                batch_id, existing, version_code,
            )
            return 0

        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "UPDATE DomCensusSnapshotEntity SET BaselineVersion = %s "
            "WHERE ProjectId = %s AND BatchId = %s "
            "AND (BaselineVersion IS NULL OR BaselineVersion = '')",
            (version_code, project_id, batch_id),
            conn,
        )
        conn.commit()
        # Report the count from a fresh read (rowcount is driver-dependent).
        stamped = _count_unstamped_rows(conn, project_id, batch_id)
        backfilled = unstamped - max(stamped, 0)
        logger.info(
            "[SeedVersion] backfilled %d row(s) of latest batch %s with "
            "BaselineVersion='%s' (project_id=%d; older batches left "
            "empty-version — they never participate in version-pair diffs)",
            backfilled, batch_id, version_code, project_id,
        )
        return backfilled
    finally:
        if owned_conn:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 — best-effort close
                pass


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> int:
    """CLI entry point (see module docstring for usage)."""
    parser = argparse.ArgumentParser(
        description="One-shot seed migration — resolve-or-create the seed "
                    "drift version master row (Source=seed) and stamp the "
                    "project's newest DOM census batch with its stable "
                    "VersionCode. Idempotent; never overwrites existing "
                    "version stamps.",
    )
    parser.add_argument(
        "--project", default="dealforce",
        help="Project name (default: dealforce)",
    )
    parser.add_argument(
        "--display", "--baseline-version", dest="display",
        default=SEED_DISPLAY_DEFAULT,
        help=f"Formal display name for the resolve-or-create call "
             f"(default: {SEED_DISPLAY_DEFAULT}); ignored when the latest "
             f"batch already carries a stamp or --code is given",
    )
    parser.add_argument(
        "--code", default="",
        help="Existing master-row VersionCode to target directly, e.g. V1 "
             "(skips resolve-or-create; error when the row does not exist)",
    )
    parser.add_argument(
        "--conn-str", default="",
        help="DB connection string override (default: HARNESS_DB_CONN_STR "
             "env var — same convention as case_importer)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    project_id = _resolve_project_id(args.project)
    if project_id <= 0:
        logger.error(
            "[SeedVersion] cannot resolve project_id for '%s' — set "
            "project_id in the project config or the HARNESS_PROJECT_ID "
            "env var", args.project,
        )
        return 1

    try:
        backfilled = seed_baseline_version(
            project_id, display=args.display, code=args.code,
            conn_str=args.conn_str,
        )
    except Exception as exc:  # noqa: BLE001 — CLI boundary
        logger.error("[SeedVersion] seed failed: %s", exc)
        return 2
    print(f"backfilled={backfilled}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
