"""W6: Case importer — import generated cases into TestCaseEntity table.

Per spec §3.2 Step 9 + §8.5 bug fix #2: import cases to DB with TestId set
(to avoid Library page 500 error caused by NULL TestId → DeduplicateByTestId
ArgumentNullException).

Per spec §8.6.19: Snowflake ID generation mirrors C# Snowflake.cs algorithm
(TwEpoch = 1546272000000 = 2019-01-01 UTC, NOT 2020).

Modes:
  - insert:       Hard-delete all cases for this ProjectId, then insert new cases
  - upsert:       Hard-delete all cases for this ProjectId, then insert new cases
  - delete:       Hard-delete all cases for this ProjectId (used by rollback)
  - incremental:  Preserve existing cases; only delete + regenerate cases
                  listed in change_impact_report.affected_case_ids, then
                  upsert the new cases passed in. Unaffected cases retain
                  their run history. Requires change_impact_report.

Usage:
    python -m semantic_harness._90_pipeline.case_importer --project testing_coworker --mode insert
    python -m semantic_harness._90_pipeline.case_importer --project testing_coworker --mode delete
    python -m semantic_harness._90_pipeline.case_importer --project testing_coworker --mode incremental
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._00_config.project_config import ProjectConfig, resolve_platform_value

logger = logging.getLogger(__name__)


# ── Snowflake ID Generator (mirrors C# Snowflake.cs) ─────────────────────────

class Snowflake:
    """Thread-safe Snowflake ID generator mirroring C# YiSha.IdGenerator.Snowflake.

    C# reference: YiSha.Util/YiSha.IdGenerator/Snowflake.cs
      TwEpoch = 1546272000000 (2019-01-01 00:00:00 UTC)
      Bits:   timestamp(41) | datacenterId(5) | workerId(5) | sequence(12)
    """

    TwEpoch = 1546272000000  # 2019-01-01 00:00:00 UTC
    WorkerIdBits = 5
    DatacenterIdBits = 5
    SequenceBits = 12

    WorkerIdShift = SequenceBits  # 12
    DatacenterIdShift = SequenceBits + WorkerIdBits  # 17
    TimestampLeftShift = SequenceBits + WorkerIdBits + DatacenterIdBits  # 22
    SequenceMask = -1 ^ (-1 << SequenceBits)  # 0xFFF

    def __init__(self, worker_id: int = 1, datacenter_id: int = 1) -> None:
        if worker_id < 0 or worker_id > 31:
            raise ValueError(f"worker_id must be 0-31, got {worker_id}")
        if datacenter_id < 0 or datacenter_id > 31:
            raise ValueError(f"datacenter_id must be 0-31, got {datacenter_id}")
        self.worker_id = worker_id
        self.datacenter_id = datacenter_id
        self._sequence = 0
        self._last_timestamp = -1
        self._lock = threading.Lock()

    def _now_ms(self) -> int:
        return int(time.time() * 1000)

    def next_id(self) -> int:
        with self._lock:
            ts = self._now_ms()
            if ts < self._last_timestamp:
                raise RuntimeError(
                    f"Clock moved backwards: {self._last_timestamp - ts}ms"
                )
            if ts == self._last_timestamp:
                self._sequence = (self._sequence + 1) & self.SequenceMask
                if self._sequence == 0:
                    ts = self._til_next_millis(self._last_timestamp)
            else:
                self._sequence = 0
            self._last_timestamp = ts
            return (
                ((ts - self.TwEpoch) << self.TimestampLeftShift)
                | (self.datacenter_id << self.DatacenterIdShift)
                | (self.worker_id << self.WorkerIdShift)
                | self._sequence
            )

    def _til_next_millis(self, last_ts: int) -> int:
        ts = self._now_ms()
        while ts <= last_ts:
            ts = self._now_ms()
        return ts


# Module-level singleton (worker_id=1, datacenter_id=1 per spec §8.6.19)
_snowflake = Snowflake(worker_id=1, datacenter_id=1)


def generate_id() -> int:
    """Generate a Snowflake ID compatible with C# IdGeneratorHelper."""
    return _snowflake.next_id()


def generate_meaningful_test_id(case_name: str) -> str:
    """Generate a human-readable TestId from case_name.

    Format: TC-{CASE_NAME_UPPER}
    Example: 'switch_project' -> 'TC-SWITCH_PROJECT'
             'Environment & Account - Create Entity (P1)' -> 'TC-ENV_ACCT_CREATE_P1'

    TestId is capped at 30 chars for readability in the Library UI. Uses
    abbreviation + 6-char hash suffix to fit within 30 chars when needed.

    Layout when truncation needed: TC-{name(19)}_{hash6} = 3 + 19 + 1 + 6 = 29
    """
    import hashlib

    # Abbreviations for common words to shorten TestId
    _ABBREVIATIONS = {
        "CAPABILITYINSIGHTS": "CAP",
        "CAPABILITY": "CAP",
        "ENVIRONMENT": "ENV",
        "ACCOUNT": "ACCT",
        "DOCUMENTATION": "DOC",
        "TESTSUITE": "TS",
        "TESTCASE": "TC",
        "TESTCASEPAGE": "TCP",
        "RUNPASS": "RP",
        "PREPROCESSING": "PRE",
        "SEARCH_SPECIALCHAR": "SCHSP",
        "SEARCH_VALID": "SCHV",
        "SEARCH_EMPTY": "SCHE",
        "SEARCH_ACTION": "SCHA",
        "SPECIALCHAR": "SPCH",
        "MAXLENGTH": "MAX",
        "BOUNDARY": "BND",
        "VERIFY_STATE": "VST",
        "VERIFY_VALUE": "VVL",
        "VERIFY_REQUIRED": "VREQ",
        "VERIFY_CHECKED": "VCHK",
        "VERIFY_ACTIVE": "VACT",
        "VERIFY_SELECTED": "VSEL",
        "VERIFY_CELL": "VCELL",
        "VERIFY_MODAL": "VMOD",
        "CLICK_WITH_PRECONDITION": "CLKPC",
        "SWITCH_TO": "SW",
        "SORT_ASC": "SA",
        "SORT_DESC": "SD",
        "FILTER_BY": "FLT",
        "OPEN_MODAL": "OPEN",
        "CLOSE_MODAL": "CLOSE",
        "SELECT_OPTION": "SEL",
        "TOGGLE": "TGL",
        "SEARCH_INPUT": "SCHI",
        "MODAL_TRIGGER": "MODT",
        "FORM_FIELD": "FF",
        "TABLE_COLUMN": "TBCOL",
        "ELEMENT": "ELM",
        "ACTION": "ACT",
        "SELECTOR": "SEL",
        "TARGET": "TGT",
        "MODULE": "MOD",
    }

    normalized = (
        case_name.strip()
        .upper()
        .replace("&", "AND")
        .replace("/", "_OR_")
        .replace(" ", "_")
        .replace("-", "_")
    )
    cleaned = "".join(c for c in normalized if c.isalnum() or c == "_")
    # Collapse consecutive underscores and strip edges
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    cleaned = cleaned.strip("_")
    if not cleaned:
        return "TC-UNNAMED"

    # Apply abbreviations to shorten the name
    for long_word, short_word in sorted(_ABBREVIATIONS.items(), key=lambda x: -len(x[0])):
        cleaned = cleaned.replace(long_word, short_word)
    # Collapse underscores again after abbreviation
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    cleaned = cleaned.strip("_")

    prefix = "TC-"
    max_total = 30  # TestId capped at 30 chars for Library UI readability
    if len(prefix) + len(cleaned) <= max_total:
        return f"{prefix}{cleaned}"

    # Truncate and append 6-char hash suffix for uniqueness.
    # Layout: TC-{name(19)}_{hash6} = 3 + 19 + 1 + 6 = 29
    hash_suffix = hashlib.md5(cleaned.encode("utf-8")).hexdigest()[:6].upper()
    name_budget = max_total - len(prefix) - 1 - len(hash_suffix)  # 20
    truncated = cleaned[:name_budget].rstrip("_")
    return f"{prefix}{truncated}_{hash_suffix}"


# ── DB connection (PowerShell-free, uses pyodbc if available, else falls back to instructions) ──

# Per spec §8.6.6: prefer PowerShell + System.Data.SqlClient on Windows.
# But this script is Python — we use pyodbc if available, otherwise emit SQL
# for the user to run manually. The connection string matches spec SOP.

# SECURITY: Read connection string from env var, NEVER hardcode credentials.
# Set $env:HARNESS_DB_CONN_STR before running the pipeline (per workspace rule
# case-fail-diagnostic-sop.md §Step 0). Empty default forces explicit config.
DEFAULT_CONN_STR = os.environ.get("HARNESS_DB_CONN_STR", "")


def _get_connection(conn_str: str):
    """Get a DB connection. Tries pymssql first (pure Python, no driver needed),
    then pyodbc (requires ODBC Driver 17/18 for SQL Server).

    Per spec §8.6.6, on Windows we should prefer PowerShell + .NET SqlClient.
    But for cross-platform Python, we try pymssql/pyodbc. If neither works,
    raise with clear instructions.
    """
    # Parse connection string once (both backends need it)
    parts = dict(p.split("=", 1) for p in conn_str.split(";") if "=" in p)
    # Server value may be "tcp:hostname,port" — extract hostname and port separately
    raw_server = parts.get("Server", "").replace("tcp:", "")
    if "," in raw_server:
        server, port_str = raw_server.split(",", 1)
        port = int(port_str.strip()) if port_str.strip().isdigit() else 1433
    else:
        server = raw_server
        port = 1433
    user = parts.get("User ID", "")
    password = parts.get("Password", "")
    database = parts.get("Database") or parts.get("Initial Catalog", "")

    # Try pymssql first (pure Python, no ODBC driver required)
    # Azure SQL requires TDS 7.3+; 7.4 handles encryption automatically
    try:
        import pymssql  # type: ignore
        return pymssql.connect(
            server=server,
            user=user,
            password=password,
            database=database,
            tds_version="7.4",
            port=port,
        )
    except ImportError:
        pass
    # Fall back to pyodbc (requires ODBC Driver 17/18 for SQL Server)
    try:
        import pyodbc  # type: ignore
        return pyodbc.connect(conn_str)
    except (ImportError, Exception) as e:
        raise RuntimeError(
            f"Neither pymssql nor pyodbc works. pymssql not installed; "
            f"pyodbc error: {e}. Install pymssql (pure Python):\n"
            "  pip install pymssql\n"
            "Alternatively, use PowerShell + System.Data.SqlClient per spec §8.6.6."
        )


# ── Data models ──────────────────────────────────────────────────────────────

# P1-Precheck (harness-runtime-executability-precheck): TestCaseRunStatus.Blocked = 6.
# DEPRECATED (spec: repair-cases-only-pipeline-drop-gates, subtask 3.5): cases
# with precheck_result="failed" are NO LONGER imported with RunStatus=Blocked.
# Precheck is advisory in cases-only mode — a failed precheck only stamps
# PrecheckResult/PrecheckFailedStep/PrecheckFailedReason (the flag rides the
# existing per-case detail display) and emits a repair_queue entry; the case
# imports normally with the default RunStatus. The constant is kept only for
# backward compatibility with external references — never write it at import.
# See YiSha.Entity/Enum/AIMCPPlaywright/TestCaseRunStatus.cs.
_RUN_STATUS_BLOCKED = 6
# RunStatus for newly-imported cases (NoRun = 0). Precheck verdicts NEVER
# change RunStatus — executability is decided by real runtime runs, not by
# precheck gates (spec: repair-cases-only-pipeline-drop-gates).
_RUN_STATUS_DEFAULT = 0


def _load_precheck_results(output_dir: Optional[Path]) -> Dict[str, Dict[str, Any]]:
    """Load precheck_results.json from the project's harness output directory.

    P1-Precheck (Task 8.2): the _80_precheck pipeline stage writes
    ``precheck_results.json`` to ``notes/{project}/harness/``. This helper
    loads it and builds a ``{case_name: result_entry}`` map so insert_case /
    upsert_case can stamp ``PrecheckResult`` + ``PrecheckFailedStep`` +
    ``PrecheckFailedReason`` on each TestCaseEntity row.

    Returns an empty dict when:
      - ``output_dir`` is None (caller didn't pass it — legacy CLI mode)
      - ``precheck_results.json`` doesn't exist (precheck stage was skipped)
      - the file is malformed or has an unexpected schema

    Non-raising: missing/malformed file → empty dict → all cases get
    ``PrecheckResult='not_run'`` (legacy behavior). This ensures the
    importer never crashes due to a precheck artifact issue.
    """
    if output_dir is None:
        return {}
    precheck_path = Path(output_dir) / "precheck_results.json"
    if not precheck_path.exists():
        return {}
    try:
        raw = precheck_path.read_text(encoding="utf-8")
        parsed = json.loads(raw) if raw.strip() else {}
        if not isinstance(parsed, dict):
            logger.warning(
                "precheck_results.json is not a JSON object (got %s) — "
                "treating all cases as not_run",
                type(parsed).__name__,
            )
            return {}
        results = parsed.get("results", [])
        if not isinstance(results, list):
            logger.warning(
                "precheck_results.json 'results' is not a list (got %s) — "
                "treating all cases as not_run",
                type(results).__name__,
            )
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for entry in results:
            if not isinstance(entry, dict):
                continue
            case_name = entry.get("case_name", "")
            if case_name:
                out[str(case_name)] = entry
        logger.info(
            "Loaded precheck_results.json: %d case verdicts (passed=%d failed=%d skipped=%d)",
            len(out),
            sum(1 for e in out.values() if e.get("precheck_result") == "passed"),
            sum(1 for e in out.values() if e.get("precheck_result") == "failed"),
            sum(1 for e in out.values() if e.get("precheck_result") == "skipped"),
        )
        return out
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "Failed to read precheck_results.json (%s): %s — "
            "treating all cases as not_run (legacy)", precheck_path, exc,
        )
        return {}


def _resolve_precheck_fields(
    case_name: str, precheck_map: Dict[str, Dict[str, Any]],
) -> tuple:
    """Resolve (PrecheckResult, PrecheckFailedStep, PrecheckFailedReason, RunStatus) for a case.

    P1-Precheck (Task 8.2): looks up the case's precheck verdict and returns
    the DB-ready field values.

    Subtask 3.5 (spec: repair-cases-only-pipeline-drop-gates): precheck is
    ADVISORY — a ``precheck_result="failed"`` verdict stamps only the flag
    fields (PrecheckResult / PrecheckFailedStep / PrecheckFailedReason, which
    ride the existing per-case detail display) and the repair queue; the case
    imports normally with RunStatus=_RUN_STATUS_DEFAULT. The old
    RunStatus=Blocked interception was removed: executability is decided by
    real runtime runs, not by precheck gates.

    Args:
        case_name: Case name to look up in the precheck map.
        precheck_map: ``{case_name: result_entry}`` from _load_precheck_results.

    Returns:
        Tuple of ``(precheck_result, precheck_failed_step, precheck_failed_reason, run_status)``:
          - ``precheck_result``: "passed" / "failed" / "skipped" / "not_run"
          - ``precheck_failed_step``: int or None (None when not "failed")
          - ``precheck_failed_reason``: str or None (None when not "failed")
          - ``run_status``: always _RUN_STATUS_DEFAULT (0) — never Blocked.
    """
    entry = precheck_map.get(case_name)
    if not entry:
        # Case not in precheck_results.json → legacy behavior (not_run).
        return "not_run", None, None, _RUN_STATUS_DEFAULT
    verdict = entry.get("precheck_result", "not_run")
    if verdict not in ("passed", "failed", "skipped"):
        verdict = "not_run"
    if verdict == "failed":
        step = entry.get("precheck_failed_step")
        # Ensure step is int or None (defensive — JSON may have it as str)
        if step is not None:
            try:
                step = int(step)
            except (TypeError, ValueError):
                step = None
        reason = entry.get("precheck_failed_reason")
        if reason is not None:
            reason = str(reason)[:500]  # Match DB column width
        # Subtask 3.5: failed precheck is a FLAG, not an interception — the
        # case imports with the default RunStatus (no Blocked=6).
        return "failed", step, reason, _RUN_STATUS_DEFAULT
    # passed / skipped → no failure fields, default RunStatus.
    return verdict, None, None, _RUN_STATUS_DEFAULT


def _execute(cursor, sql: str, params: tuple = (), conn=None) -> None:
    """Execute SQL with params, adapting placeholder for the driver.

    pymssql uses %s (pyformat), pyodbc uses ? (qmark). This helper detects
    the driver and converts placeholders accordingly so SQL can be written
    with %s (pymssql style) and work with both drivers.
    """
    if conn is not None and "pymssql" in str(type(conn)):
        # pymssql: use %s directly (already in sql)
        cursor.execute(sql, params)
    else:
        # pyodbc: convert %s to ?
        cursor.execute(sql.replace("%s", "?"), params)


@dataclass
class ImportResult:
    """Per-case import result."""
    case_name: str
    case_id: str = ""
    action: str = ""  # "inserted" | "updated" | "skipped" | "deleted" | "error"
    reason: str = ""
    # Task 4: detailed error dict for summary.errors (SubTask 4.1/4.2).
    # Populated only when action == "error"; None otherwise. Kept out of
    # to_dict() so the per-case ``results`` array stays lean — the detail
    # is surfaced via summary.errors in save_import_report.
    error_detail: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_name": self.case_name,
            "case_id": self.case_id,
            "action": self.action,
            "reason": self.reason,
        }


# ── Project display name lookup ────────────────────────────────────────────
#
# Derives a human-readable project display name (e.g. "Testing Coworker") from
# a numeric project_id by reading _00_config/projects/<name>/config.yaml. The
# display name is the project_name converted to Title Case. Used in the
# project switch step's action/expectation text and in intent_hint.dna_params
# so the case reads as a human instruction, not an implementation trace
# (DNA id / params / fallback alias stay in intent_hint).
_PROJECT_DISPLAY_NAME_CACHE: Dict[int, str] = {}


def _project_display_name(project_id: int) -> str:
    """Return a human-readable display name for a project_id.

    Scans ``_00_config/projects/*/config.yaml`` once (cached at module level)
    and converts the matching ``project_name`` to Title Case (e.g.
    ``testing_coworker`` -> ``"Testing Coworker"``). Falls back to
    ``f"Project {project_id}"`` when the ID is not found in any config (e.g.
    test fixtures using arbitrary IDs like 100).
    """
    if not project_id:
        return ""
    if project_id in _PROJECT_DISPLAY_NAME_CACHE:
        return _PROJECT_DISPLAY_NAME_CACHE[project_id]
    try:
        projects_dir = (
            Path(__file__).resolve().parent.parent
            / "_00_config" / "projects"
        )
        if projects_dir.is_dir():
            import yaml  # type: ignore
            for cfg_path in projects_dir.glob("*/config.yaml"):
                raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
                pid = int(raw.get("project_id", 0) or 0)
                pname = str(raw.get("project_name", "") or "")
                if pid and pname:
                    display = pname.replace("_", " ").title()
                    _PROJECT_DISPLAY_NAME_CACHE[pid] = display
    except Exception:
        # Best-effort: fall back to generic label if config read fails.
        pass
    return _PROJECT_DISPLAY_NAME_CACHE.get(project_id, f"Project {project_id}")


# ── DNA ID Auto-Injection (contracted to passthrough) ──────────────────────

# Spec: dna-handshake-rescope-and-cascade-discovery
#
# DNA scope contracted from 9 entries to 1 (project_selector only). Per the
# admission gate, controls with stable labels (header buttons, form inputs,
# tabs, modals) are located by page_template.py.tpl / shared_ui_helpers.py
# via semantic_locator fields and MUST NOT go through DNA. DNA is reserved
# for dynamic-text controls that semantic_locator cannot find.
#
# _enrich_with_dna_id is now a passthrough: it preserves any dna_id already
# set by case_generator (future handshook controls) but does NOT inject
# dna_id based on action-text patterns. The only explicit DNA injection is
# project_selector, handled directly in build_test_step_complete (Step 0).


def _enrich_with_dna_id(intent_hint: Dict[str, Any], action: str) -> None:
    """Preserve existing dna_id in intent_hint (generic passthrough).

    Only 1 explicit pattern (project_selector) + generic passthrough. Other
    controls located by template via semantic_locator fields (label,
    menu_path, container_anchor, target.type).

    This function is a no-op: it does not inject or override dna_id. If
    intent_hint already has dna_id set by case_generator (future handshook
    controls), it is preserved as-is. If no dna_id is set, the action is
    handled by page_template.py.tpl / shared_ui_helpers.py at runtime.

    Args:
        intent_hint: Step's intent_hint dict (not modified).
        action: Step action text (unused — kept for API compatibility).
    """
    if not action or not isinstance(intent_hint, dict):
        return
    if intent_hint.get("dna_id"):
        return  # Preserve existing DNA reference (do not override)
    # No pattern-based injection — action is handled by template at runtime
    return


def _expected_dna_id_for_action(action: str) -> Optional[str]:
    """Return the expected dna_id if action matches a DNA injection pattern.

    Only 1 explicit pattern (project_selector) + generic passthrough. Other
    controls located by template via semantic_locator fields.

    project_selector is injected directly in build_test_step_complete (Step 0
    project switch), not via pattern matching here. Therefore this function
    always returns None — there are no action-text patterns that require
    DNA injection.

    Used by supervision_gate Check 21 to detect steps where DNA injection
    SHOULD have occurred but didn't. Since there are no patterns, Check 21
    is effectively a no-op (never warns).

    Args:
        action: Step action text.

    Returns:
        Always None — no pattern-based DNA injection.
    """
    return None


# ── Build TestStepComplete JSON ──────────────────────────────────────────────

def _is_platform_case(case: Dict[str, Any]) -> bool:
    """True when the case's SUT is the Testing Coworker platform itself.

    P-Fix-PlatformStepLeak (2026-09-01): the "Select '<project>' in project
    navigator" Step 1 is a Testing Coworker platform concept (the platform's
    own project-switch dropdown). For external SUT projects (e.g. dealforce)
    the step is invalid: the executor resolves "project navigator" against
    the platform UI (localhost:5173), navigating the browser away from the
    SUT — observed as "dealforce case opens testing coworker".

    Gate: case["project"] — harness generators stamp every case with its
    project name ("testing_coworker", "dealforce", ...). Empty/missing means
    legacy platform-only cases (pre-multi-project), which keep the step.

    adapt-appium-to-harness Task 7 — unified with :func:`is_app_case`: an
    app case (platform field or ``app://`` start_url) NEVER receives the
    Web project navigator step, even when its project is named
    "testing_coworker" or the project field is missing (legacy). The
    navigator step is a Web browser concept (localStorage + goto); an app
    case getting it would route the Appium executor onto the Web platform.
    Design doc §3.5 import 分支 defensive merge — see
    docs/appium-harness-adaptation-design.md.
    """
    if is_app_case(case):
        return False
    project = str(case.get("project") or "").strip().lower()
    return project in ("", "testing_coworker", "testing coworker")


def is_app_case(case: Dict[str, Any]) -> bool:
    """True when the case targets the mobile app (Appium execution channel).

    Spec adapt-appium-to-harness Task 3 — platform载体 case-level判定 helper,
    same field-driven branching pattern as :func:`_is_platform_case` above.
    Alias resolution goes through
    :func:`semantic_harness._00_config.project_config.resolve_platform_value`
    (unified platform alias contract): "app"/"android"/"mobile"/"ios" are all
    the app channel; an explicit "web" stamp short-circuits False; empty or
    unknown values fall through to the start_url fallback (mirrors the C#
    TestPlatformHelper switch fall-through).

    Two-channel judgment (mirrors the stamping in case_generator_v2.save_cases):
      1. case["platform"] — stamped at generation time ("web" default / "app");
         wins whenever present (alias set per resolve_platform_value).
      2. Fallback: start_url with the "app://" prefix — mobile cases keep
         their StartUrl app:// marker through import (written verbatim into
         the TestCaseEntity.StartUrl column, no urljoin), so legacy/regen
         case dicts that lost the platform field are still recognized.

    Anything else (missing field, http/https/relative start_url) → web.
    """
    resolved = resolve_platform_value(case.get("platform"))
    if resolved == "web":
        return False
    if resolved in ("app", "ios"):
        return True
    start_url = str(case.get("start_url") or "").strip().lower()
    return start_url.startswith("app://")


def _case_project_name(case: Dict[str, Any]) -> str:
    """Return the case's owning project name for intent_hint stamping.

    P-Fix-IntentProjectStamp: legacy platform cases (empty project) default
    to "testing_coworker"; external SUT cases return their stamped project
    name (e.g. "dealforce"). Empty string is NEVER returned — an empty value
    would make nl_tools_registry fall back to session-pool URL detection,
    which misroutes off-app sessions (see P-Fix-IntentProjectPriority).
    """
    project = str(case.get("project") or "").strip().lower()
    return project or "testing_coworker"


# P-Fix-StartUrlAbsolute (2026-09-01): per-project default environment
# TargetServerURL cache (avoids a DB round-trip per case).
_PROJECT_BASE_URL_CACHE: Dict[int, str] = {}


def _project_base_url(conn, project_id: int) -> str:
    """Return the project's default Environment.TargetServerURL ('' if unknown).

    The orchestrator's pre-step-1 navigation runs
    ``page.goto(StartUrl)`` via Playwright, and Playwright REJECTS relative
    URLs ("Cannot navigate to invalid URL" — verified against the installed
    playwright build). Generated case start_url values are app-relative
    ("/home", "?view=teams"), so they MUST be resolved to absolute URLs at
    import time. The Environment table is the same source of truth the
    orchestrator uses for login (OrchestratorEngine passes
    ``environment.TargetServerURL`` as the login url) — so resolving against
    it guarantees the StartUrl origin matches the logged-in session origin.
    """
    if project_id in _PROJECT_BASE_URL_CACHE:
        return _PROJECT_BASE_URL_CACHE[project_id]
    base = ""
    try:
        cursor = conn.cursor()
        _execute(
            cursor,
            "SELECT TOP 1 TargetServerURL FROM Environment "
            "WHERE ProjectId = %s AND BaseIsDelete = 0 "
            "ORDER BY IsDefault DESC, Id ASC",
            (project_id,),
            conn,
        )
        row = cursor.fetchone()
        if row and row[0]:
            base = str(row[0]).strip()
    except Exception as exc:  # noqa: BLE001 — best-effort resolution
        logger.warning("[StartUrl] base URL lookup failed for project %s: %s",
                       project_id, exc)
    _PROJECT_BASE_URL_CACHE[project_id] = base
    return base


def _absolute_start_url(conn, project_id: int, case: Dict[str, Any]) -> Optional[str]:
    """Resolve case start_url to an absolute URL against the project env URL.

    Rules:
      - No start_url → None (legacy: no pre-step-1 navigation).
      - Already absolute (http:// or https://) → unchanged.
      - Relative → urljoin(env.TargetServerURL, start_url). Query-relative
        values ("?view=teams") keep the env's app path; path-absolute values
        ("/home") resolve against the env origin.
      - Unknown env URL → return the raw value unchanged (best effort; the
        orchestrator logs a navigation failure and continues).
      - App case (adapt-appium-to-harness Task 7, design doc G5-A) → the
        ``app://`` value is returned VERBATIM, no urljoin and no Environment
        lookup: the ``app://`` prefix written into TestCaseEntity.StartUrl
        is the platform marker the C# AutoJob routes on (deep link or launch
        placeholder, e.g. "app://main") — it is an absolute custom scheme,
        not a browser URL. C# side interface: see
        docs/appium-harness-adaptation-design.md §附录 (backend repo).
    """
    start_url = str(case.get("start_url") or "").strip()
    if not start_url:
        return None
    if is_app_case(case):
        return start_url
    if start_url.lower().startswith(("http://", "https://")):
        return start_url
    base = _project_base_url(conn, project_id)
    if not base:
        return start_url
    from urllib.parse import urljoin
    return urljoin(base, start_url)


def build_test_step_complete(case: Dict[str, Any], project_id: int = 0) -> str:
    """Build TestStepComplete JSON string from case steps.

    TestStepComplete format (per TestCaseEntity.TestStepComplete + CheckTestStepCompleteIsStandardized):
      Stored as Base64-encoded JSON of {"steps": [{"step_no":1,"action":"...", ...}, ...]}.
      The orchestrator (OrchestratorEngine.CheckTestStepCompleteIsStandardized) accepts:
        - JArray with count > 0, OR
        - JObject with "steps" JArray with count > 0
      We use the {"steps": [...]} JObject form to match existing case convention.
      The JSON is Base64-encoded to match the storage format used by the backend.

    The ``meta`` field (spec §6.5 — search-aware verify step metadata) is
    preserved when present so the orchestrator can use it for search-aware
    verify execution (spec §2.2). Steps without ``meta`` are unaffected.

    Project switch step (2026-07-28): When ``project_id`` is provided, a
    Step 0 is prepended that switches the frontend's project selector to
    this project before any other step runs. The frontend persists the
    selected project in ``localStorage['selectedProject']`` (see
    ProjectSelector.tsx L263) and uses it for all subsequent page loads
    (e.g. ``/suite?projectId=<selectedProject>``). Without this step, the
    browser defaults to the first project in the list (e.g. oneforma),
    causing every page-scoped case to operate on the wrong project →
    "No row found" / "Element not found" errors.
    """
    import base64
    steps = case.get("steps", [])
    out = []

    # Step 1: Project switch (prepend when project_id is provided).
    #
    # Per spec v1.3: project switch uses a DNA (Domain Natural Anchor)
    # reference instead of a preset lockedStepScript / mcpToolCallName. The
    # harness only describes intent via intent_hint.dna_id; the orchestrator
    # resolves the DNA record (element_dna/global.yaml + {project}.yaml) at
    # runtime to pick the correct localization strategy + execution path.
    #
    # Why DNA reference (not locked script):
    #   - lockedStepScript is an execution-stage mechanism that bypasses LLM
    #     routing entirely and pins the harness to a specific implementation
    #     (localStorage + goto). That implementation cannot adapt to frontend
    #     changes (e.g. ProjectSelector.tsx rewriting its storage format).
    #   - mcpToolCallName / useMcpToolCall / mcpToolCallInput coupled the
    #     harness to a single project's dedicated MCP tool, making the step
    #     non-portable across projects.
    #   - DNA reference keeps the harness declarative: it says "select the
    #     project_selector element with these params" and lets the execution
    #     layer decide how (Ant Design dropdown click, localStorage set, etc.).
    #
    # Backward compatibility: steps WITHOUT intent_hint.dna_id are unchanged
    # (dna_id is optional). Supervision Check 20 validates that every dna_id
    # referenced here exists in the Element DNA Registry.
    #
    # NOTE: OrchestratorEngine L1156-1157 skips steps with step_no=0, so the
    # project switch step must use step_no=1 and all subsequent steps are
    # renumbered starting from 2.
    #
    # P-Fix-PlatformStepLeak: platform-only step — skipped for external SUT
    # projects (see _is_platform_case).
    _prepend_switch = bool(project_id) and _is_platform_case(case)
    if _prepend_switch:
        out.append({
            "step_no": 1,
            "action": f"Select '{_project_display_name(project_id)}' in project navigator",
            "expectation": (
                f"Project selector shows '{_project_display_name(project_id)}' "
                f"as the active project"
            ),
            # P-Fix-RootCause (2026-08-05): parameter must be a variable NAME
            # (letters/digits/underscores), NOT a variable VALUE. The project_id
            # value was previously written here as str(project_id), which caused
            # AutoGenerateVariableContracts to reject it ("not a valid variable
            # name") because it's a pure number. The value is already in
            # intent_hint.dna_params.project_id — parameter field should be empty
            # because this step has no {variable_name} placeholder in action text.
            "parameter": "",
            "contractType": 0,
            "originalValue": "",
            # No lockedStepScript: execution-stage mechanism, harness does not preset.
            # No mcpToolCallName / useMcpToolCall / mcpToolCallInput: replaced by
            # the dna_id reference below (spec v1.3).
            "intent_hint": {
                "action": "select",
                "dna_id": "project_selector",
                "dna_params": {
                    "project_name": _project_display_name(project_id),
                    "project_id": str(project_id),
                },
                "fallback_ead_alias": "project_navigator",
            },
        })

    for s in steps:
        # Field name fix: case data uses "expected", backend parser reads "expectation"
        expectation = s.get("expectation", "") or s.get("expected", "")
        # Renumber: if project switch step was prepended, shift all step_no by 1
        original_step_no = s.get("step_no", 1)
        shifted_step_no = original_step_no + 1 if _prepend_switch else original_step_no
        step_dict: Dict[str, Any] = {
            "step_no": shifted_step_no,
            "action": s.get("action", ""),
            "expectation": expectation,
            "parameter": s.get("parameter", ""),
            "contractType": s.get("contractType", 0),
            "originalValue": s.get("originalValue", ""),
            "lockedStepScript": s.get("lockedStepScript"),
        }
        # Preserve meta field (search-aware verify step metadata, spec §6.5)
        meta = s.get("meta")
        if isinstance(meta, dict):
            step_dict["meta"] = meta
        # Preserve intent_hint field (Phase 5E — pre-sediment IntentHint merge).
        # merge_intent_hints_into_cases adds intent_hint per step from
        # dry_run_report; build_test_step_complete must carry it through to
        # TestStepComplete so the LLM Router / FastPath can consume it.
        intent_hint = s.get("intent_hint")
        if isinstance(intent_hint, dict):
            step_dict["intent_hint"] = intent_hint
            # P-Fix-IntentProjectStamp: stamp the owning project into every
            # intent_hint. nl_tools_registry gives the intent's declared
            # "project" field PRIORITY over session-pool URL detection
            # (P-Fix-IntentProjectPriority). Without it, a DealForce case
            # whose session navigates off-app (e.g. the RFP Analyzer nav
            # button redirects to trustproxy.oneforma2.com/rfpanalyzer, which
            # detect_project() classifies as "oneforma") gets hijacked and all
            # subsequent steps are built with the WRONG project template
            # ("Menu item 'X' not found in path 'header menu->X'" errors).
            if not intent_hint.get("project"):
                intent_hint["project"] = _case_project_name(case)
            # Generic passthrough: preserves dna_id if already set by
            # case_generator. No pattern-based injection (DNA scope contracted
            # to project_selector only — spec: dna-handshake-rescope).
            _enrich_with_dna_id(step_dict["intent_hint"], s.get("action", ""))
        out.append(step_dict)
    # Task 2.1: Mark import-time TSC as prebuild placeholder so the C#
    # orchestrator (TriggerHarnessStandardizeAsync / FRESH-case check) knows
    # this TSC was built at import time without harness standardization and
    # must be re-standardized before execution. The harness standardize stage
    # (batch_standardizer._build_tsc_from_intent_hints) overwrites this with
    # source="harness_standardize" once the LLM has standardized IntentHints.
    payload = {"steps": out, "source": "import_prebuild"}
    raw_json = json.dumps(payload, ensure_ascii=False)
    return base64.b64encode(raw_json.encode("utf-8")).decode("ascii")


def build_test_case_detail(case: Dict[str, Any], project_id: int = 0) -> str:
    """Build TestCaseDetail string from case steps.

    TestCaseDetail is the human-readable step list shown in the Library table's
    "Test Steps" column. Format mirrors existing cases:
      "1.Click Account->View Profile\\n2.Click tab 'Security & Privacy'\\n..."

    Backend GetTestSteps() produces the same format from TestStepComplete, but
    Library's GetTestCasePageList reads TestCaseDetail directly (not TestStepComplete),
    so we must populate both fields.
    """
    steps = case.get("steps", [])
    lines = []
    # P-Fix-PlatformStepLeak: platform-only step — skipped for external SUT
    # projects (see _is_platform_case).
    _prepend_switch = bool(project_id) and _is_platform_case(case)
    if _prepend_switch:
        lines.append(f"1.Select '{_project_display_name(project_id)}' in project navigator")
    for s in steps:
        step_no = s.get("step_no", 1)
        # Renumber: if project switch step was prepended, shift step_no by 1
        shifted_step_no = step_no + 1 if _prepend_switch else step_no
        action = s.get("action", "")
        lines.append(f"{shifted_step_no}.{action}")
    return "\n".join(lines)


# ── Build IntentHints DB column (Task 7/8 contract) ──────────────────────────

# Task 6 contract lock: the EXACT set of envelope keys build_intent_hints_json
# writes into each IntentHints array entry. The C# reader (IntentHintLoader →
# JsonConvert.DeserializeObject<List<IntentHintEntry>>, DTO in
# OrchestratorModels.cs) binds JSON members to fixed IntentHintEntry properties
# and SILENTLY DROPS unknown members (Newtonsoft default) — this is the
# historical incident class ("expected:false" / assertion payloads lost).
# Any key added here without a matching C# DTO property is lost at runtime;
# any key removed here breaks the reader. Target content (the full intent_hint
# dict) is a passthrough JObject on the C# side and is intentionally NOT
# enumerated here — locked by test_intent_hints_contract.py sentinels instead.
# All five fields are unconditional (both the DNA project-switch Step-1 entry
# and the per-step entries write every key), so no OPTIONAL_FIELDS split exists.
INTENT_HINTS_SCHEMA_FIELDS = frozenset({
    "StepNo",
    "Action",
    "Target",
    "LlmFallbackEligible",
    "Source",
})

def build_intent_hints_json(case: Dict[str, Any], project_id: int = 0) -> str:
    """Build IntentHints JSON string for TestCaseEntity.IntentHints column.

    Contract (IntentHintLoader.cs + OrchestratorModels.cs IntentHintEntry):
        [
          {
            "StepNo": 1,
            "Action": "click",
            "Target": { ... full intent_hint object ... },
            "LlmFallbackEligible": true,
            "Source": "harness_standardize"
          },
          ...
        ]

    The C# IntentHintLoader reads this column at runtime (when
    Orchestrator:IntentHintSource=db) and overrides each TestStep.IntentHint
    with the per-step Target JSON. Without this column being populated,
    runtime falls back to legacy_file (TestStepComplete JSON's intent_hint
    field) or legacy_llm (re-invokes LLM standardize).

    Step numbering note: when project_id is provided, a Step 1 "project
    switch" step is prepended to TestStepComplete (see build_test_step_complete).
    That step carries dna_id/fallback_ead_alias in its intent_hint. This
    function MUST also emit an IntentHint entry for Step 1 so the backend
    IntentHintLoader can join it — otherwise Step 1 has no IntentHint,
    causing EAD skip → FastPath skip → LLM fallback → failure.

    The user-authored steps are renumbered to match TestStepComplete
    (shifted by +1 when project_id is set), and IntentHints StepNo must
    match the TestStepComplete step_no so IntentHintLoader can join them
    correctly.

    Args:
        case: Case dict with ``steps`` list. Each step should have an
            ``intent_hint`` dict (may be missing for legacy cases).
        project_id: When non-zero, a project-switch Step 1 is emitted from
            the Element DNA Registry (project_selector), and user-authored
            step numbers are shifted by +1.

    Returns:
        JSON string (empty array "[]" when no steps have intent_hint).
    """
    import json as _json
    steps = case.get("steps", []) or []
    if not isinstance(steps, list):
        return "[]"
    entries = []

    # P-Fix-DnaIntentHint: emit IntentHint for prepended project-switch Step 1.
    # build_test_step_complete prepends this step with dna_id/fallback_ead_alias;
    # this function must mirror that so IntentHintLoader finds Step 1 in the
    # IntentHints column. Without it, the backend has no IntentHint for Step 1
    # and every case fails at "Select '<project>' in project navigator".
    #
    # DNA handshake contract: the Target JSON only needs dna_id + dna_params +
    # fallback_ead_alias. The execution layer (structured_intent_executor path
    # 5a) sees dna_id → queries Element DNA Registry → gets localization_strategies
    # (L3_dropdown_chained / L1_container_anchor) → builds Playwright script with
    # the correct selectors from the DNA registry. No hardcoded target.type / label
    # / semantic_locator needed — those are for the normal path (5c), not DNA path.
    #
    # P-Fix-PlatformStepLeak: platform-only entry — skipped for external SUT
    # projects (see _is_platform_case).
    _prepend_switch = bool(project_id) and _is_platform_case(case)
    if _prepend_switch:
        _proj_name = _project_display_name(project_id)
        entries.append({
            "StepNo": 1,
            "Action": "select",
            "Target": {
                "action": "select",
                "dna_id": "project_selector",
                "dna_params": {
                    "project_name": _proj_name,
                    "project_id": str(project_id),
                },
                "fallback_ead_alias": "project_navigator",
            },
            "LlmFallbackEligible": False,
            "Source": "harness_dna",
        })

    for s in steps:
        if not isinstance(s, dict):
            continue
        intent_hint = s.get("intent_hint")
        if not isinstance(intent_hint, dict) or not intent_hint:
            continue
        step_no = int(s.get("step_no", 1) or 1)
        # Match TestStepComplete numbering: shift by +1 when project switch
        # step is prepended. IntentHintLoader joins by StepNo, so mismatched
        # numbers would cause entries to be silently dropped.
        if _prepend_switch:
            step_no = step_no + 1
        entries.append({
            "StepNo": step_no,
            "Action": intent_hint.get("action", ""),
            "Target": intent_hint,
            "LlmFallbackEligible": bool(intent_hint.get("llm_fallback_eligible", False)),
            "Source": "harness_standardize",
        })
    # Contract guard (Task 6): envelope keys written here must stay within
    # INTENT_HINTS_SCHEMA_FIELDS — the C# IntentHintEntry DTO silently drops
    # unknown members during deserialization. Fail loudly at import time
    # instead of losing fields silently in the DB column.
    for entry in entries:
        extra_fields = set(entry) - INTENT_HINTS_SCHEMA_FIELDS
        if extra_fields:
            raise ValueError(
                "IntentHints envelope field drift: %s written but not declared "
                "in INTENT_HINTS_SCHEMA_FIELDS (C# IntentHintEntry would "
                "silently drop them — update both sides)" % sorted(extra_fields)
            )
    return _json.dumps(entries, ensure_ascii=False)


def compute_case_level_llm_eligible(case: Dict[str, Any]) -> bool:
    """Compute case-level LlmFallbackEligible from step-level flags.

    Per spec: "case_level_llm_eligible = ANY(step.intent_hint.llm_fallback_eligible)".
    When ANY step is eligible for LLM fallback, the whole case is marked
    eligible so the orchestrator can route the failed step to LLM fallback
    (subject to LLM_RPM_QUOTA) instead of going directly to diagnostic SOP.

    Returns:
        True if ANY step has intent_hint.llm_fallback_eligible=True.
        False otherwise (including when case has no intent_hints).

    Task 16: also returns True when the case carries ``_stale_llm_fallback``
    (set by STALE detection in the import flow) so runtime may use LLM
    fallback to re-standardize stale steps.
    """
    steps = case.get("steps", []) or []
    if not isinstance(steps, list):
        # Still honor the stale flag even when steps is malformed.
        return bool(case.get("_stale_llm_fallback"))
    for s in steps:
        if not isinstance(s, dict):
            continue
        intent_hint = s.get("intent_hint")
        if isinstance(intent_hint, dict) and intent_hint.get("llm_fallback_eligible"):
            return True
    # Task 16: STALE detection marks cases whose IntentHints became stale
    # (steps modified after harness run) so runtime can re-standardize them.
    if case.get("_stale_llm_fallback"):
        return True
    return False


# ── Task 16: Variable contract protection (STALE detection) ─────────────────

def _coerce_datetime(value: Any) -> Optional[datetime]:
    """Coerce a value (str / datetime / None) to a naive datetime.

    Handles common string formats emitted by the harness and the DB layer:
      - "YYYY-MM-DD HH:MM:SS"      (DB BaseModifyTime / now format)
      - "YYYY-MM-DDTHH:MM:SS"      (ISO 8601 without timezone)
      - "YYYY-MM-DDTHH:MM:SSZ"     (ISO 8601 UTC)
      - "YYYY-MM-DDTHH:MM:SS+HH:MM"(ISO 8601 with offset)
      - datetime instances         (passed through)

    Returns None when the value cannot be parsed (caller should treat as
    "unknown modification time" → not stale).
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        # Try the common DB / harness formats first (fast path).
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(text[:len(fmt)], fmt)
            except ValueError:
                continue
        # Fall back to ISO 8601 (handles trailing Z / offset).
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _detect_stale_steps(cases: List[Dict[str, Any]]) -> List[tuple]:
    """Detect steps whose harness-generated IntentHints became stale.

    A step is STALE when it was modified after ``IntentHintObtainedAt`` —
    meaning the harness-standardized IntentHints no longer reflects the
    current step content and must be re-standardized at runtime.

    Per-case fields inspected:
      - ``IntentHintObtainedAt``: timestamp of the last harness run that
        stamped IntentHints. When absent / unparseable the case is treated
        as "never harnessed" and skipped (cannot be stale).
      - ``steps``: list of step dicts. Each step's modification time is read
        from the first present field among ``modified_at``,
        ``BaseModifyTime``, ``updated_at``.

    Args:
        cases: List of case dicts (the same list passed to ``import_cases``).

    Returns:
        List of ``(case_name, step_index, reason)`` tuples for stale steps.
        ``step_index`` is the 0-based position in ``case["steps"]``.
    """
    stale: List[tuple] = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        case_name = case.get("case_name", "")
        obtained_raw = case.get("IntentHintObtainedAt")
        obtained_dt = _coerce_datetime(obtained_raw)
        if obtained_dt is None:
            # Never harnessed (or unparseable timestamp) — cannot be stale.
            continue
        steps = case.get("steps", []) or []
        if not isinstance(steps, list):
            continue
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            step_modified_raw = (
                step.get("modified_at")
                or step.get("BaseModifyTime")
                or step.get("updated_at")
            )
            step_dt = _coerce_datetime(step_modified_raw)
            if step_dt is None:
                continue
            if step_dt > obtained_dt:
                stale.append((case_name, idx, "modified_after_intenthint"))
    return stale


# ── Insert / Update / Delete ─────────────────────────────────────────────────

def _escape_sql_string(s: str) -> str:
    """Escape single quotes for SQL string literal."""
    return s.replace("'", "''")


def find_existing_case_id(conn, project_id: int, test_name: str) -> Optional[int]:
    """Find existing case Id by (ProjectId, TestName, BaseIsDelete=0)."""
    cursor = conn.cursor()
    sql = (
        "SELECT TOP 1 Id FROM TestCaseEntity "
        "WHERE ProjectId = %s AND TestName = %s AND BaseIsDelete = 0"
    )
    _execute(cursor, sql, (project_id, test_name), conn)
    row = cursor.fetchone()
    return int(row[0]) if row else None


def _resolve_default_library_id(conn, project_id: int) -> int:
    """Resolve the project's default library ID for case assignment.

    Auto-detects the project's "ALL Test Cases" library by querying
    LibraryEntity. If not found, falls back to the most recent library for
    the project. If no library exists, returns 0 (legacy behavior — caller
    should pass --library-id explicitly). Cases inserted with LibraryId=0
    are invisible in the frontend library page (which filters by LibraryId).

    Args:
        conn: DB connection.
        project_id: Project ID to query libraries for.

    Returns:
        Library ID (int64). Returns 0 when no library is found.
    """
    cursor = conn.cursor()
    # Try exact "ALL Test Cases" library first (project default)
    _execute(
        cursor,
        "SELECT TOP 1 Id FROM LibraryEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 AND Name = 'ALL Test Cases'",
        (project_id,),
        conn,
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])
    # Fall back to the most recently created library for the project
    _execute(
        cursor,
        "SELECT TOP 1 Id FROM LibraryEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 "
        "ORDER BY Id DESC",
        (project_id,),
        conn,
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])
    return 0  # No library found — caller should pass --library-id explicitly


def _resolve_or_create_module_library_id(
    conn,
    project_id: int,
    module_name: str,
    account_id: int = 0,
    cache: Optional[Dict[str, int]] = None,
) -> int:
    """Resolve (or create) a per-module LibraryEntity for the project.

    Per user mandate: "library 的导入要按模块导入" — library imports must be
    grouped by module so the frontend Library page sidebar shows one entry
    per module, and clicking a module shows only that module's cases.

    Behavior:
      - Lookup LibraryEntity WHERE ProjectId=? AND Name=? AND BaseIsDelete=0.
      - If found, return its Id (cached for the run).
      - If not found, INSERT a new LibraryEntity with Name=module_name,
        Description="Module: <module_name>", ProjectId, AccountId, and
        BaseCreateTime/BaseModifyTime=now. Return the new Id.

    Args:
        conn: DB connection.
        project_id: Project ID for the library.
        module_name: Module name (== Library Name). When empty, returns 0
            (caller falls back to the project's "ALL Test Cases" library).
        account_id: AccountId for the new library row (defaults 0).
        cache: Optional dict to memoize results across cases. When None,
            a fresh dict is created per call (no caching).

    Returns:
        Library ID (int64). Returns 0 when module_name is empty/None.
    """
    if not module_name:
        return 0
    if cache is None:
        cache = {}
    cache_key = f"{project_id}:{module_name}"
    if cache_key in cache:
        return cache[cache_key]

    cursor = conn.cursor()
    # Lookup existing library with this exact Name for the project
    _execute(
        cursor,
        "SELECT TOP 1 Id FROM LibraryEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 AND Name = %s",
        (project_id, module_name),
        conn,
    )
    row = cursor.fetchone()
    if row:
        lib_id = int(row[0])
        cache[cache_key] = lib_id
        return lib_id

    # Create new per-module library entry
    new_id = generate_id()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    description = f"Module: {module_name}"
    _execute(
        cursor,
        "INSERT INTO LibraryEntity "
        "(Id, ProjectId, AccountId, Name, Description, "
        " BaseCreateTime, BaseCreatorId, BaseModifyTime, BaseModifierId, "
        " BaseVersion, BaseIsDelete) "
        "VALUES (%s, %s, %s, %s, %s, %s, 0, %s, 0, 0, 0)",
        (
            new_id, project_id, account_id,
            module_name[:200], description[:500],
            now, now,
        ),
        conn,
    )
    conn.commit()
    logger.info(
        "[PerModuleLibrary] created new library for project_id=%d module='%s' "
        "library_id=%d",
        project_id, module_name, new_id,
    )
    cache[cache_key] = new_id
    return new_id


def _build_module_library_map(
    conn,
    project_id: int,
    cases: List[Dict[str, Any]],
    default_library_id: int,
    account_id: int = 0,
) -> Dict[str, int]:
    """Build a {module_name: library_id} map for all unique modules in cases.

    Pre-creates/looks-up per-module LibraryEntity rows for every distinct
    module found in ``cases``. Cases with no module fall back to
    ``default_library_id`` (the project's "ALL Test Cases" library).

    Args:
        conn: DB connection.
        project_id: Project ID.
        cases: List of case dicts (each may have ``module`` or ``page_name``).
        default_library_id: Fallback library ID for cases without a module.
        account_id: AccountId for newly created library rows.
    Returns:
        Dict mapping module_name → library_id. The empty-string key ("")
        maps to default_library_id for safe lookup.
    """
    cache: Dict[str, int] = {}
    module_to_lib: Dict[str, int] = {"": default_library_id}

    # Collect unique modules first to avoid hitting DB per-case in the loop
    unique_modules: List[str] = []
    seen: set = set()
    for c in cases:
        if not isinstance(c, dict):
            continue
        mod = c.get("module", "") or c.get("page_name", "") or ""
        if mod and mod not in seen:
            seen.add(mod)
            unique_modules.append(mod)

    for mod in unique_modules:
        try:
            lib_id = _resolve_or_create_module_library_id(
                conn, project_id, mod, account_id=account_id, cache=cache,
            )
            module_to_lib[mod] = lib_id if lib_id else default_library_id
        except Exception as e:
            logger.error(
                "[PerModuleLibrary] failed to resolve/create library for "
                "module='%s' (project_id=%d): %s — falling back to default "
                "library_id=%d",
                mod, project_id, e, default_library_id,
            )
            module_to_lib[mod] = default_library_id

    if unique_modules:
        logger.info(
            "[PerModuleLibrary] resolved %d module library entries for "
            "project_id=%d: %s",
            len(unique_modules), project_id,
            ", ".join(f"{m}→{module_to_lib[m]}" for m in unique_modules),
        )
    return module_to_lib


def resolve_default_suite_id(conn, project_id: int) -> int:
    """Resolve the project's default suite ID for auto_execute enqueue.

    Auto-detects the suite to associate with enqueued RunHistory records by
    querying SuiteEntity. Returns the first non-deleted suite for the
    project (suite memberships are user-curated and NOT rewritten by
    reconcile_suite_and_runhistory — P-Fix-SuiteCurationPreserve). If no
    suite exists, returns 0 (legacy behavior — RunHistory rows get
    SuiteId=0 and won't appear on any Suite page).

    Args:
        conn: DB connection.
        project_id: Project ID to query suites for.

    Returns:
        Suite ID (int64). Returns 0 when no suite is found.
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT TOP 1 Id FROM SuiteEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 "
        "ORDER BY Id DESC",
        (project_id,),
        conn,
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])
    return 0  # No suite found — caller should pass --suite-id explicitly


def resolve_project_environment_id(conn, project_id: int) -> int:
    """Resolve the project's OWN environment ID for enqueue/run payloads.

    P-Fix-ProjectScopedEnvironment (2026-09-02): environment resolution must
    be PROJECT-SCOPED. The Environment table is the second isolation layer
    (Project → Environment — every row belongs to exactly one project, see
    ``EnvironmentEntity.ProjectId``). Previously the pipeline sent the
    ``--env-id`` CLI default — the platform (testing_coworker) "Local Dev"
    environment 1001196424391565312 — for EVERY project, so DealForce
    RunHistory rows were bound to the platform environment instead of
    DealForce's own DEV environment 1013449654450266112 (cross-project
    leak, same class as the AccountId fix in
    ``_resolve_default_account_id``).

    Args:
        conn: DB connection.
        project_id: Project ID the environment must belong to.

    Returns:
        Environment.Id (int64), preferring IsDefault then lowest Id.
        Returns 0 when the project has NO environment of its own — callers
        MUST fail loudly; falling back to a global default leaks execution
        across projects.
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT TOP 1 Id FROM Environment "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 "
        "ORDER BY IsDefault DESC, Id ASC",
        (project_id,),
        conn,
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])
    return 0


def environment_owner_project_id(conn, environment_id: int) -> int:
    """Return the ProjectId that owns the given Environment row (0 if unknown).

    Guard for explicitly-passed ``--env-id`` values: callers refuse to
    enqueue when the environment row is missing or belongs to a different
    project (cross-project environment leak).
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT TOP 1 ProjectId FROM Environment "
        "WHERE Id = %s AND BaseIsDelete = 0",
        (environment_id,),
        conn,
    )
    row = cursor.fetchone()
    if row and row[0] is not None:
        return int(row[0])
    return 0


def _resolve_default_account_id(conn, project_id: int = 0) -> int:
    """Resolve a valid (non-placeholder) AgentAccountSecret ID for execution.

    Background: the harness pipeline generates cases that AutoJob executes
    by loading credentials from AgentAccountSecret. Previously AccountId was
    hardcoded to 0 in INSERT statements, which caused AutoJob's fallback
    lookup (``GetAgentAccountSecretByTestCaseRunHistoryEntity``) to return a
    default account — and one of the IsDefault=True records is the literal
    placeholder ``INVALID!@#$``. CredentialValidator then rejected 92% of
    cases with "Username is a placeholder value", collapsing the pass rate
    to ~8% (2026-08-17 batch run: 331/360 failures).

    P-Fix-ProjectScopedAccount (2026-09-01): account resolution is now
    PROJECT-SCOPED. The old global resolution picked any IsDefault account
    regardless of project — for DealForce it returned the platform "Local
    Dev" admin account (localhost:5173). OrchestratorEngine then built the
    login config from agentSecret.EnvironmentId (the platform env), so every
    DealForce case logged into Testing Coworker instead of the SUT
    (observed: "dealforce case opens testing coworker", suite
    1013451009919295488, all 121 cases). Same unified per-project switching
    principle as the login strategy router.

    Preference order (project-scoped when the project has environments):
      1. ``HARNESS_LOGIN_USER`` env var matching an account under one of the
         project's environments (IsDefault = 1, case-insensitive).
      2. Any IsDefault=True non-placeholder account under the project's
         environments (most recent first).
      3. Any non-placeholder account under the project's environments.
    Legacy global fallback (project has NO environments, e.g. platform-only
    setups): HARNESS_LOGIN_USER → ai_test@centific.com → any global
    non-placeholder IsDefault=True account.

    The placeholder list MUST match ``CredentialValidator.PlaceholderExact``
    in ``YiSha.Business/AIMCPPlaywright/CredentialValidator.cs`` so the
    resolver and the validator agree on what is a placeholder.

    Args:
        conn: DB connection.
        project_id: Owning project of the imported cases. When > 0 and the
            project has environments, resolution is scoped to those envs.

    Returns:
        AgentAccountSecret.Id (int64). Returns 0 when no valid account found.
    """
    # Placeholder list MUST mirror C# CredentialValidator.PlaceholderExact
    # (case-insensitive exact match). Keep in sync when that list changes.
    placeholder_names = (
        "INVALID!@#$", "test", "test123", "password", "<placeholder>",
        "TODO", "TBD", "changeme", "your_password_here", "xxx", "yyy",
    )
    placeholders_sql = ",".join(["%s"] * len(placeholder_names))
    cursor = conn.cursor()
    harness_login_user = (
        os.environ.get("HARNESS_LOGIN_USER", "").strip().lower()
    )

    # ── Project-scoped resolution ─────────────────────────────────────────
    project_env_ids: List[int] = []
    if project_id:
        _execute(
            cursor,
            "SELECT Id FROM Environment "
            "WHERE ProjectId = %s AND BaseIsDelete = 0",
            (project_id,),
            conn,
        )
        project_env_ids = [int(r[0]) for r in cursor.fetchall()]

    if project_env_ids:
        env_sql = ",".join(["%s"] * len(project_env_ids))
        # 1. HARNESS_LOGIN_USER under a project environment
        if harness_login_user:
            _execute(
                cursor,
                "SELECT TOP 1 Id FROM AgentAccountSecret "
                "WHERE BaseIsDelete = 0 AND IsDefault = 1 "
                "AND LOWER(AccountName) = %s "
                "AND EnvironmentId IN (" + env_sql + ")",
                (harness_login_user, *project_env_ids),
                conn,
            )
            row = cursor.fetchone()
            if row:
                logger.info(
                    "[case_importer] resolved project-scoped account by "
                    "HARNESS_LOGIN_USER=%s, project_id=%d → "
                    "AgentAccountSecret.Id=%s",
                    harness_login_user, project_id, int(row[0]),
                )
                return int(row[0])
        # 2. IsDefault non-placeholder account under a project environment
        _execute(
            cursor,
            "SELECT TOP 1 Id FROM AgentAccountSecret "
            "WHERE BaseIsDelete = 0 AND IsDefault = 1 "
            "AND AccountName NOT IN (" + placeholders_sql + ") "
            "AND EnvironmentId IN (" + env_sql + ") "
            "ORDER BY BaseModifyTime DESC",
            (*placeholder_names, *project_env_ids),
            conn,
        )
        row = cursor.fetchone()
        if row:
            logger.info(
                "[case_importer] resolved project-scoped default account "
                "(project_id=%d, envs=%s) → AgentAccountSecret.Id=%s",
                project_id, project_env_ids, int(row[0]),
            )
            return int(row[0])
        # 3. Any non-placeholder account under a project environment
        _execute(
            cursor,
            "SELECT TOP 1 Id FROM AgentAccountSecret "
            "WHERE BaseIsDelete = 0 "
            "AND AccountName NOT IN (" + placeholders_sql + ") "
            "AND EnvironmentId IN (" + env_sql + ") "
            "ORDER BY BaseModifyTime DESC",
            (*placeholder_names, *project_env_ids),
            conn,
        )
        row = cursor.fetchone()
        if row:
            logger.info(
                "[case_importer] resolved project-scoped fallback account "
                "(project_id=%d, envs=%s) → AgentAccountSecret.Id=%s",
                project_id, project_env_ids, int(row[0]),
            )
            return int(row[0])
        logger.warning(
            "[case_importer] project_id=%d has environments %s but no "
            "non-placeholder AgentAccountSecret — falling back to global "
            "resolution (risk of cross-project account leak)",
            project_id, project_env_ids,
        )

    # ── Legacy global fallback (platform-only projects / no project envs) ──
    # 1. Spec v1.3 Phase 2.6: Prefer HARNESS_LOGIN_USER env var (source of
    # truth for which account matches the actual frontend login). This closes
    # the disconnect between env vars and AgentAccountSecret that caused the
    # 2026-08-18 batch run to fail login on all 84 cases (ai_test@centific.com
    # has Secret=Aa@1234567, not 123456, but case_importer was hardcoding it).
    if harness_login_user:
        _execute(
            cursor,
            "SELECT TOP 1 Id FROM AgentAccountSecret "
            "WHERE BaseIsDelete = 0 AND IsDefault = 1 "
            "AND LOWER(AccountName) = %s",
            (harness_login_user,),
            conn,
        )
        row = cursor.fetchone()
        if row:
            logger.info(
                "[case_importer] resolved default account by "
                "HARNESS_LOGIN_USER=%s → AgentAccountSecret.Id=%s",
                harness_login_user, int(row[0]),
            )
            return int(row[0])
        logger.warning(
            "[case_importer] HARNESS_LOGIN_USER=%s set but no matching "
            "AgentAccountSecret (IsDefault=1, AccountName=%s); falling back "
            "to ai_test@centific.com then any non-placeholder default",
            harness_login_user, harness_login_user,
        )

    # 2. Legacy fallback: ai_test@centific.com (standard admin test account).
    _execute(
        cursor,
        "SELECT TOP 1 Id FROM AgentAccountSecret "
        "WHERE BaseIsDelete = 0 AND IsDefault = 1 "
        "AND AccountName = 'ai_test@centific.com'",
        (),
        conn,
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])
    # 3. Fall back to any non-placeholder IsDefault=True account (most recent).
    _execute(
        cursor,
        "SELECT TOP 1 Id FROM AgentAccountSecret "
        "WHERE BaseIsDelete = 0 AND IsDefault = 1 "
        "AND AccountName NOT IN (" + placeholders_sql + ") "
        "ORDER BY BaseModifyTime DESC",
        placeholder_names,
        conn,
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])
    return 0  # No valid account found — caller should pass --account-id explicitly


def insert_case(
    conn, case: Dict[str, Any], project_id: int, library_id: int = 0,
    account_id: int = 0,
    precheck_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> ImportResult:
    """Insert a single case into TestCaseEntity.

    Args:
        library_id: Library ID to assign. When 0, the case is invisible
            in the frontend library page. Callers should pass the project's
            "ALL Test Cases" library ID (auto-resolved by import_cases when
            --library-id is not specified).
        account_id: AgentAccountSecret.Id to link for credential lookup at
            execution time. When 0, AutoJob's fallback may pick a placeholder
            account (e.g. ``INVALID!@#$``) and CredentialValidator rejects it
            (92% failure rate observed 2026-08-17). Auto-resolved by
            import_cases via _resolve_default_account_id when None.
        precheck_map: P1-Precheck — ``{case_name: result_entry}`` from
            _load_precheck_results. When provided, stamps ``PrecheckResult``
            + ``PrecheckFailedStep`` + ``PrecheckFailedReason`` on the row
            (flag only — failed precheck no longer sets RunStatus=Blocked,
            spec: repair-cases-only-pipeline-drop-gates subtask 3.5). When
            None or case not in map, ``PrecheckResult='not_run'`` (legacy).
    """
    case_name = case.get("case_name", "")
    if not case_name:
        return ImportResult(case_name=case_name, action="error", reason="Missing case_name")

    # Check for existing
    existing_id = find_existing_case_id(conn, project_id, case_name)
    if existing_id is not None:
        return ImportResult(
            case_name=case_name,
            case_id=str(existing_id),
            action="skipped",
            reason="TestName already exists for this ProjectId",
        )

    # Generate Snowflake ID
    new_id = generate_id()

    # P-Fix-ContractTypeDirection (2026-09-03): assign suite-unique valid
    # Out variable names BEFORE building the TSC (see upsert_case).
    var_suite_id = resolve_default_suite_id(conn, project_id) if project_id else 0
    assign_suite_unique_var_names(conn, case, var_suite_id, exclude_case_id=None)

    test_step_complete = build_test_step_complete(case, project_id=project_id)
    test_case_detail = build_test_case_detail(case, project_id=project_id)
    # Wave 2 Task 5: read canonical ``page_name`` only — no defensive
    # fallback to legacy ``page`` field (producers must emit page_name).
    module = case.get("module", "") or case.get("page_name", "")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # P1-Precheck (Task 8.2): resolve precheck verdict → stamp fields + RunStatus.
    precheck_map = precheck_map or {}
    precheck_result, precheck_failed_step, precheck_failed_reason, run_status = (
        _resolve_precheck_fields(case_name, precheck_map)
    )

    # Task 7/8: populate IntentHints + LlmFallbackEligible + IntentHintObtainedAt.
    # IntentHints is the JSON array of IntentHintEntry consumed by IntentHintLoader
    # at runtime (when Orchestrator:IntentHintSource=db). Without this column,
    # runtime falls back to legacy_llm (re-invokes LLM standardize).
    # LlmFallbackEligible = ANY(step.intent_hint.llm_fallback_eligible) — gates
    # whether IntentDirect failure may trigger LLM fallback at runtime.
    # IntentHintObtainedAt = import timestamp (= harness run time, sortable).
    intent_hints_json = build_intent_hints_json(case, project_id=project_id)
    case_level_llm_eligible = compute_case_level_llm_eligible(case)
    # P-MultiUserRole (2026-09-07): per-case persona → TestCaseEntity.RoleId.
    # OrchestratorEngine/AgentAccountSecretService priority-2 matches RoleId
    # against AgentAccountSecret.RoleId (per environment) to pick the login
    # account — but generated cases left RoleId NULL, so every case degraded
    # to the environment default account (single-user execution, e.g. all
    # dealforce cases ran as the Admin account → Dictionary writes 403).
    # Topics may emit case["role"] (e.g. "SuperAdmin" / "Admin" / "PM").
    case_role = str(case.get("role") or "").strip()[:50]
    # role-aware-case-execution-matrix-v2 (Task 6): dualization markers →
    # TestCaseEntity.RoleHandleStatus / RoleHandleDetail. The Library
    # Role Handling stats (RoleHandleBLL.GetRoleHandleSummary) bucket by
    # these columns. Empty role_handle → '' (no marker, default account):
    # the column is NOT NULL DEFAULT '' in DB, so INSERT must never pass NULL.
    case_role_handle = str(case.get("role_handle") or "").strip()[:50]
    case_role_detail = str(case.get("role_handle_detail") or "").strip()[:200]

    cursor = conn.cursor()
    # Build INSERT — TestId = str(Id) per spec §8.5 bug fix #2
    # NOT NULL columns without defaults: IsLockQuery, AccountId, LibraryId,
    # FileUploadId, RunResult, RunStatus — all set to 0 per existing case convention
    # EXCEPT LibraryId which is set from --library-id (auto-resolved by import_cases)
    # EXCEPT AccountId which is set from --account-id (auto-resolved by import_cases
    #   via _resolve_default_account_id — was hardcoded 0, which caused AutoJob to
    #   fall back to placeholder account INVALID!@#$ and CredentialValidator
    #   rejected 92% of cases. Fix: 2026-08-17.)
    # EXCEPT RunStatus — always _RUN_STATUS_DEFAULT: precheck is advisory and
    #   never sets Blocked (spec: repair-cases-only-pipeline-drop-gates 3.5).
    # P1-Precheck: PrecheckResult (NOT NULL DEFAULT 'not_run') +
    # PrecheckFailedStep (INT NULL) + PrecheckFailedReason (NVARCHAR(500) NULL).
    # TestCaseDetail: human-readable step list for Library table "Test Steps" column
    # Module: page/module name for Library table "Module" column
    # Tag: optional case tag from case["tag"] (e.g. 'ui-drift' review marker
    # for drift-generated smoke cases — spec auto-ui-drift-detection Task 5).
    # Only INSERT sets it; the UPDATE paths never touch Tag so manually
    # tagged cases survive re-imports.
    # Task 7/8: IntentHints (NVARCHAR NULL) + IntentHintObtainedAt (DATETIME2 NULL)
    # + LlmFallbackEligible (BIT NOT NULL DEFAULT 0).
    sql = (
        "INSERT INTO TestCaseEntity "
        "(Id, ProjectId, TestId, TestName, TestStepComplete, TestCaseDetail, Module, Tag, "
        " BaseCreateTime, BaseCreatorId, BaseModifyTime, BaseModifierId, "
        " BaseVersion, BaseIsDelete, IsAutomation, NewCreate, IsWriteBackCompleted, "
        " AutoStepLock, Priority, IsLockQuery, AccountId, LibraryId, FileUploadId, "
        " RunResult, RunStatus, PrecheckResult, PrecheckFailedStep, PrecheckFailedReason, "
        " IntentHints, IntentHintObtainedAt, LlmFallbackEligible, StartUrl, RoleId, "
        " RoleHandleStatus, RoleHandleDetail) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        " 0, %s, %s, 0, 0, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    )
    params = (
        new_id, project_id, generate_meaningful_test_id(case_name), case_name[:500], test_step_complete,
        test_case_detail, module[:200], str(case.get("tag") or "")[:200],
        now, 0, now, 0,
        0, 0, 1, 1, 0,  # IsAutomation=1, NewCreate=1, IsWriteBackCompleted=0
        1, 0,  # AutoStepLock=1 (default true), Priority=0
        account_id,  # AccountId (was hardcoded 0 — auto-resolved by import_cases)
        library_id,  # Library ID (auto-resolved by import_cases)
        run_status,  # RunStatus (always default — precheck never Blocks, subtask 3.5)
        precheck_result,  # PrecheckResult ('passed'/'failed'/'skipped'/'not_run')
        precheck_failed_step,  # PrecheckFailedStep (int or None)
        precheck_failed_reason,  # PrecheckFailedReason (str or None)
        intent_hints_json,  # IntentHints JSON (Task 7/8 — IntentHintLoader source)
        now,  # IntentHintObtainedAt = import timestamp (harness run time)
        1 if case_level_llm_eligible else 0,  # LlmFallbackEligible (bit)
        # StartUrl (orchestrator pre-step-1 goto) — resolved ABSOLUTE:
        # Playwright goto rejects relative URLs (P-Fix-StartUrlAbsolute).
        _absolute_start_url(conn, project_id, case),
        case_role or None,  # RoleId (P-MultiUserRole — backend priority-2 account match)
        case_role_handle or "",  # RoleHandleStatus (v2 dualization marker; column is NOT NULL DEFAULT '' — NULL violates the constraint, err 515)
        case_role_detail or None,  # RoleHandleDetail (empty ⇒ pending for privileged)
    )
    _execute(cursor, sql, params, conn)
    conn.commit()
    # Task 5.5: upsert TestCaseVariable entries (builtin variables like {timestamp})
    upsert_test_case_variables(conn, new_id, case, project_id)
    return ImportResult(case_name=case_name, case_id=str(new_id), action="inserted")


# ── Task 5.5: TestCaseVariable entity creation ─────────────────────────────
#
# Per spec Task 5.5: case generation uses builtin variables like {timestamp}
# in step values (e.g. "AutoTest-{timestamp}"), but the TestCaseVariableEntity
# table was never populated by upsert_case(). This caused the backend's
# "user variable" section to be empty, so UnifiedExecutionVariableReplacer
# received an empty variable list.
#
# The fix: extract builtin variables from case steps and INSERT them into
# TestCaseVariableEntity with ContainsBuiltin=true + BuiltinExpression.

# Builtin variable patterns recognized by C# BuiltinVariableManager
# (see BuiltinVariableManager.cs ReplaceBuiltinVariables).
# Matches {word} where word starts with a letter/underscore.
_BUILTIN_VAR_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

# Known builtin variable names (must match C# BuiltinVariableManager dictionary).
_KNOWN_BUILTINS = {
    "timestamp", "timestamp_ms", "guid", "uuid",
    "random", "date", "datetime", "now",
}


def _sanitize_var_name(text: str) -> str:
    """Sanitize a label into a valid variable name (letters, digits, underscores)."""
    name = re.sub(r"[^a-zA-Z0-9_]", "_", text)
    name = re.sub(r"_+", "_", name).strip("_").lower()
    return name or "var"


def _case_variant_token(case_name: str) -> str:
    """Extract a short disambiguation token from the case name.

    DealForce case names follow "{Page} - {Scenario} ({Sid}) - {Variant}"
    (e.g. "Quote Analyzer - Create Entity (P1) - Next" → "next"). The
    variant token distinguishes sibling cases that share the same
    scenario + form field (and therefore the same base variable name).
    """
    parts = [p.strip() for p in str(case_name or "").split(" - ")]
    token = parts[-1] if len(parts) > 1 else ""
    return _sanitize_var_name(token)[:24]


def assign_suite_unique_var_names(
    conn, case: Dict[str, Any], suite_id: int,
    exclude_case_id: Optional[int] = None,
) -> None:
    """Rewrite Out-variable step ``parameter`` fields to names that are
    UNIQUE within the suite and valid per TestCaseVariableManager.IsValidVariableName.

    P-Fix-ContractTypeDirection (2026-09-03): fill steps are Out producers
    (contractType=2). CreateTestCaseRunBatch rejects the whole batch via
    ValidateSuiteOutVariableUniquenessAsync when two Out variables share a
    UserVarName in one suite. The generator's ``{sid}_{label}`` parameters
    collide across variant cases (e.g. "P1_Strategic Context" in
    P1-Next/P1-Prev/P1-Review siblings) and also contain spaces/asterisks
    (invalid per IsValidVariableName — C# WriteBackBLL skips them).

    Assignment strategy (deterministic, stable across re-imports as long
    as case set/order is stable):
      1. base  = sanitize(parameter)            (e.g. p1_strategic_context)
      2. if taken → base + "_" + case variant   (e.g. ..._next)
      3. if taken → base + "_" + variant + "_" + step_no
      4. if taken → base + "_" + running counter (last resort)

    The same name is written into BOTH the TSC step.parameter and the
    TestCaseVariableEntity.UserVarName (via extract_variables_from_case),
    so the C# runtime write-back (which matches on step.parameter) stays
    consistent and can persist actual run values.

    Args:
        conn: DB connection.
        case: Case dict (mutated in place — steps' ``parameter`` updated).
        suite_id: Suite scoping the uniqueness check. When 0 (no suite),
            names only get sanitized + in-case dedup (suite check skipped).
        exclude_case_id: TestCaseId whose OWN rows are excluded from the
            "used names" set (they are deleted and re-inserted by
            upsert_test_case_variables right after).
    """
    steps = case.get("steps") or []
    producer_steps = [
        s for s in steps
        if s.get("contractType") == 2 or (
            s.get("parameter") and str(s.get("action", "")).startswith("Fill")
        )
    ]
    if not producer_steps:
        return

    # Names already used by OTHER cases' Out variables in this suite.
    used: set = set()
    if suite_id > 0:
        cursor = conn.cursor()
        sql = (
            "SELECT DISTINCT UserVarName FROM TestCaseVariableEntity "
            "WHERE SuiteId = %s AND ContractType = 2"
        )
        params: list = [suite_id]
        if exclude_case_id:
            sql += " AND TestCaseId != %s"
            params.append(exclude_case_id)
        _execute(cursor, sql, tuple(params), conn)
        for row in cursor.fetchall():
            if row and row[0]:
                used.add(str(row[0]).lower())

    variant = _case_variant_token(case.get("case_name", ""))

    def _claim(base: str, step_no: int) -> str:
        name = base[:64]
        if name in used:
            if variant:
                name = f"{base}_{variant}"[:64]
            if name in used:
                name = f"{base}_{variant}_{step_no}"[:64]
            counter = 2
            while name in used:
                name = f"{base}_{counter}"[:64]
                counter += 1
        used.add(name.lower())
        return name

    for step in producer_steps:
        step_no = int(step.get("step_no", 0) or 0)
        base = _sanitize_var_name(str(step.get("parameter", "") or "").strip())
        if not base or base == "var":
            ih = step.get("intent_hint") or {}
            base = _sanitize_var_name(ih.get("label", "") or f"var_{step_no}")
        step["parameter"] = _claim(base, step_no)


def extract_variables_from_case(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract builtin variable definitions from case steps.

    Scans ``intent_hint.value`` for builtin variable patterns like
    ``{timestamp}``. Returns a list of variable dicts suitable for
    INSERT into TestCaseVariableEntity.

    P-Fix-VerifyStepVariables (2026-09-03): only PRODUCER steps (a
    ``parameter`` is declared, or contractType == 2) may define
    variables. Verify steps are CONSUMERS — their ``intent_hint.value``
    carries the SAME literal as the fill step (e.g. "AutoTest-{timestamp}")
    purely for assertion. Creating Out variable entities from them:
      1. collides across variant cases (no parameter → label/value-derived
         names like 'autotest_timestamp', 'project_name', 'total_projects',
         even 's' from a mis-parsed "row's" label) → the suite-level Out
         uniqueness check in CreateTestCaseRunBatch rejects the WHOLE batch;
      2. is redundant at runtime — the fill step's variable entity carries
         the same original_value pattern, so composite replacement covers
         the verify step's occurrence script-wide.
    Same predicate as ``assign_suite_unique_var_names`` producer_steps.

    Each dict has:
      - step_no: int
      - user_var_name: str (sanitized label or derived name)
      - original_value: str (the full value containing {builtin})
      - builtin_expr: str (the builtin expression, e.g. "{timestamp}")
    """
    variables: List[Dict[str, Any]] = []
    steps = case.get("steps", [])
    seen: set = set()  # deduplicate by (step_no, original_value)

    for step in steps:
        is_producer = bool(
            step.get("parameter")
            or step.get("contractType") == 2
            or str(step.get("action", "")).startswith("Fill")
        )
        if not is_producer:
            continue
        step_no = step.get("step_no", 0)
        ih = step.get("intent_hint") or {}
        value = ih.get("value", "")
        # P-Fix-WorkflowListValue (2026-08-28): intent_hint.value may be a list
        # (e.g. ['username', 'password'] from DomainO workflow templates).
        # re.findall expects a string — coerce lists to comma-joined string.
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        if not value:
            continue

        # Find all {builtin} patterns in the value
        matches = _BUILTIN_VAR_RE.findall(value)
        builtin_matches = [m for m in matches if m.lower() in _KNOWN_BUILTINS]
        if not builtin_matches:
            continue

        # Use the first builtin as the primary expression
        builtin_expr = "{" + builtin_matches[0] + "}"

        # P-Fix-ContractTypeDirection (2026-09-03): prefer the step's
        # ``parameter`` (the declared Out variable name, e.g. "P10_Volume")
        # over the field label. Label-derived names (e.g. "client_quote")
        # collide across variant cases and trip the suite-level Out
        # uniqueness check in CreateTestCaseRunBatch
        # (ValidateSuiteOutVariableUniquenessAsync rejects the whole batch:
        # "Duplicate Out variables in Suite"). ``assign_suite_unique_var_names``
        # rewrites ``parameter`` to a suite-unique valid name before the TSC
        # is built, so this read sees the final name.
        parameter = str(step.get("parameter", "") or "").strip()
        label = ih.get("label", "") or ih.get("target_type", "")
        if parameter:
            var_name = _sanitize_var_name(parameter)
        elif label:
            var_name = _sanitize_var_name(label)
        else:
            var_name = f"var_{step_no}"

        dedup_key = (step_no, value)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        variables.append({
            "step_no": step_no,
            "user_var_name": var_name[:200],  # MaxLength(200)
            "original_value": value,
            "builtin_expr": builtin_expr,
        })

    return variables


def resolve_case_suite_id(conn, project_id: int, test_case_id: int) -> int:
    """Resolve the SuiteId that owns the given test case.

    P-Fix-VariableSuiteId (2026-09-02): TestCaseVariableEntity rows were
    inserted with SuiteId=0, but the suite detail page queries contracts
    with the REAL suite id (GET /TestCaseVariable/GetContracts filters
    ``SuiteId == suiteId`` when suiteId>0) — so step 2's variable definition
    existed in the DB but the page's variable table showed empty.

    Resolution order:
      1. Suite whose TestCaseIds already contains this case (re-import /
         update path — the case is a suite member).
      2. Project's latest suite (fresh insert path — the case is not a
         suite member; suite memberships are user-curated and reconcile
         no longer auto-adds new cases — P-Fix-SuiteCurationPreserve).
      3. 0 (no suite for the project — legacy behavior).
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT Id FROM SuiteEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 "
        "AND TestCaseIds LIKE %s",
        (project_id, f"%{test_case_id}%"),
        conn,
    )
    row = cursor.fetchone()
    if row:
        return int(row[0])
    return resolve_default_suite_id(conn, project_id)


def upsert_test_case_variables(
    conn, test_case_id: int, case: Dict[str, Any], project_id: int = 0,
    suite_id: int = 0,
) -> int:
    """Upsert TestCaseVariableEntity entries for a case.

    Per Task 5.5: the case generation uses builtin variables like
    ``{timestamp}`` in step values (e.g. ``"AutoTest-{timestamp}"``), but the
    TestCaseVariableEntity table was never populated. This function:
      1. Extracts builtin variables from case steps
      2. DELETEs old variable entries for this TestCaseId (upsert semantics)
      3. INSERTs new entries with ContainsBuiltin=true

    Column mapping (TestCaseVariableEntity):
      - ContractType=2 (Out), VariableState=2 (AutoAssigned),
        Source=1 (TestCaseOut), ContainsBuiltin=1 (true)

      P-Fix-ContractTypeDirection (2026-09-03): previously
      ContractType=1 (In) + Source=2 (UserTemp) — inverted semantics
      (VariableContractTypeEnum: 1=In consumer, 2=Out producer;
      VariableSourceEnum: 1=TestCaseOut, 2=UserTemp). These variables are
      the Out parameters PRODUCED by the case's fill steps (e.g.
      P10_Volume from "Fill 'AutoTest-{timestamp}' into Volume"), so
      PreprocessScopeResolver must find them as Out providers for
      suite-level cascade (Evidence: 2026-09-03 suite 1013451009919295488
      — 311/311 variables were In/UserTemp, zero Out providers, every
      cross-case {var} lookup unresolved).

    P-Fix-VariableSuiteId (2026-09-02): ``suite_id`` must be the REAL suite
    id (see resolve_case_suite_id). The hardcoded 0 broke the suite detail
    page's variable table — GetContracts filters by the real suite id.

    Args:
        test_case_id: The TestCaseEntity.Id (Snowflake ID)
        case: The case dict from generated_cases_v2_resolved.json
        project_id: Project ID (used to auto-resolve suite_id)
        suite_id: Real SuiteId owning the case. When 0 (callers don't
            pass it), it is auto-resolved via resolve_case_suite_id so
            every call site gets correctly-scoped rows.

    Returns:
        Number of variable entries inserted (0 if none found)
    """
    variables = extract_variables_from_case(case)

    # P-Fix-VariableSuiteId: auto-resolve the real SuiteId so rows are
    # visible to GetContracts (which filters by the real suite id).
    if suite_id <= 0 and project_id:
        suite_id = resolve_case_suite_id(conn, project_id, test_case_id)

    cursor = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Step 1: DELETE old variable entries (upsert semantics — avoid
    # unique index IX_TestCaseVariableEntity_UniqueContract conflicts).
    # P-Fix-VerifyStepVariables (2026-09-03): the DELETE must run even when
    # ``variables`` is empty. With the producer-step filter, cases whose only
    # builtin variables lived in Verify (consumer) steps now extract to an
    # empty list — returning early here would leave the stale duplicate rows
    # in place and keep rejecting the whole batch at suite Out-uniqueness
    # validation.
    _execute(
        cursor,
        "DELETE FROM TestCaseVariableEntity WHERE TestCaseId = %s",
        (test_case_id,),
        conn,
    )
    if not variables:
        conn.commit()
        return 0

    # Step 2: INSERT new entries
    for var in variables:
        var_id = generate_id()
        sql = (
            "INSERT INTO TestCaseVariableEntity "
            "(Id, TestCaseId, SuiteId, ContractType, UserVarName, "
            " OriginalValue, ContainsBuiltin, BuiltinExpression, "
            " VariableState, Source, step_no, "
            " BaseCreateTime, BaseCreatorId, BaseModifyTime, BaseModifierId, "
            " BaseVersion, BaseIsDelete) "
            "VALUES (%s, %s, %s, 2, %s, %s, 1, %s, 2, 1, %s, %s, 0, %s, 0, 0, 0)"
        )
        _execute(cursor, sql, (
            var_id, test_case_id, suite_id,
            var["user_var_name"],
            var["original_value"],
            var["builtin_expr"],
            var["step_no"],
            now, now,
        ), conn)

    conn.commit()
    logger.info(
        "TestCaseVariable upsert: case_id=%s, project=%s, suite_id=%d, "
        "entries=%d",
        test_case_id, project_id, suite_id, len(variables),
    )
    return len(variables)


def upsert_case(
    conn, case: Dict[str, Any], project_id: int, library_id: int = 0,
    account_id: int = 0,
    precheck_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> ImportResult:
    """Update existing case by TestName, else insert.

    Args:
        library_id: Library ID for new inserts. Existing cases retain their
            LibraryId (UPDATE doesn't touch it).
        account_id: AgentAccountSecret.Id for new inserts. Existing cases
            retain their AccountId (UPDATE doesn't touch it). See insert_case
            docstring for the placeholder-account rationale.
        precheck_map: P1-Precheck — ``{case_name: result_entry}`` from
            _load_precheck_results. When provided, stamps ``PrecheckResult``
            + ``PrecheckFailedStep`` + ``PrecheckFailedReason`` on the row
            (both INSERT and UPDATE paths; flag only — failed precheck no
            longer sets RunStatus=Blocked, spec:
            repair-cases-only-pipeline-drop-gates subtask 3.5). When None or
            case not in map, ``PrecheckResult='not_run'`` (legacy).
    """
    case_name = case.get("case_name", "")
    if not case_name:
        return ImportResult(case_name=case_name, action="error", reason="Missing case_name")

    existing_id = find_existing_case_id(conn, project_id, case_name)

    # P-Fix-ContractTypeDirection (2026-09-03): assign suite-unique valid
    # Out variable names BEFORE building the TSC, so step.parameter,
    # TestCaseVariableEntity.UserVarName, and the C# runtime write-back
    # (which matches on step.parameter) all agree. Must run before
    # build_test_step_complete and before upsert_test_case_variables.
    var_suite_id = 0
    if existing_id is not None:
        var_suite_id = resolve_case_suite_id(conn, project_id, existing_id)
    elif project_id:
        var_suite_id = resolve_default_suite_id(conn, project_id)
    assign_suite_unique_var_names(
        conn, case, var_suite_id, exclude_case_id=existing_id,
    )

    test_step_complete = build_test_step_complete(case, project_id=project_id)
    test_case_detail = build_test_case_detail(case, project_id=project_id)
    # Wave 2 Task 5: read canonical ``page_name`` only — no defensive
    # fallback to legacy ``page`` field (producers must emit page_name).
    module = case.get("module", "") or case.get("page_name", "")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # P1-Precheck (Task 8.2): resolve precheck verdict → stamp fields + RunStatus.
    precheck_map = precheck_map or {}
    precheck_result, precheck_failed_step, precheck_failed_reason, run_status = (
        _resolve_precheck_fields(case_name, precheck_map)
    )

    # Task 7/8: compute IntentHints + LlmFallbackEligible for both INSERT
    # and UPDATE paths (re-imports after a harness re-run MUST refresh the
    # IntentHints column — otherwise runtime reads stale data).
    intent_hints_json = build_intent_hints_json(case, project_id=project_id)
    case_level_llm_eligible = compute_case_level_llm_eligible(case)
    # P-MultiUserRole (2026-09-07): see import_case insert path — case["role"]
    # feeds TestCaseEntity.RoleId so backend priority-2 role→account selection
    # engages (per-environment AgentAccountSecret.RoleId exact match).
    case_role = str(case.get("role") or "").strip()[:50]
    # role-aware-case-execution-matrix-v2 (Task 6): dualization markers —
    # see import_case insert path. Empty role_handle ⇒ no marker.
    case_role_handle = str(case.get("role_handle") or "").strip()[:50]
    case_role_detail = str(case.get("role_handle_detail") or "").strip()[:200]

    if existing_id is not None:
        cursor = conn.cursor()
        # P1-Precheck: UPDATE also stamps PrecheckResult + failure fields so
        # re-imports after a re-precheck flip the flag correctly. RunStatus
        # (subtask 3.5): precheck is advisory — the UPDATE writes
        # _RUN_STATUS_DEFAULT (0), never Blocked=6. This also clears legacy
        # Blocked stamps from pre-spec runs on the next re-import.
        # Task 7/8: UPDATE also refreshes IntentHints + LlmFallbackEligible +
        # IntentHintObtainedAt so runtime reads the latest harness output.
        # StartUrl: refresh on re-import so the orchestrator navigates the
        # browser to the case's target page before step 1 (P-Fix-StartUrl).
        # P-MultiUserRole: refresh RoleId only when the topic defines a role —
        # an empty case["role"] never clobbers a manually assigned RoleId.
        # v2 (Task 6): same rule for RoleHandleStatus/RoleHandleDetail —
        # refreshed only when the generator defines a role_handle; empty
        # never clobbers backend/human state (confirmed, wall_broken, …).
        if case_role:
            sql = (
                "UPDATE TestCaseEntity SET TestStepComplete = %s, TestCaseDetail = %s, "
                "Module = %s, BaseModifyTime = %s, "
                "TestId = %s, "
                "RunStatus = %s, "
                "PrecheckResult = %s, PrecheckFailedStep = %s, PrecheckFailedReason = %s, "
                "IntentHints = %s, IntentHintObtainedAt = %s, LlmFallbackEligible = %s, "
                "StartUrl = %s, RoleId = %s "
                "WHERE Id = %s"
            )
            _execute(cursor, sql, (test_step_complete, test_case_detail, module[:200],
                                   now, generate_meaningful_test_id(case_name),
                                   run_status,
                                   precheck_result, precheck_failed_step, precheck_failed_reason,
                                   intent_hints_json, now,
                                   1 if case_level_llm_eligible else 0,
                                   # StartUrl — resolved ABSOLUTE (P-Fix-StartUrlAbsolute)
                                   _absolute_start_url(conn, project_id, case),
                                   case_role,
                                   existing_id), conn)
        else:
            sql = (
                "UPDATE TestCaseEntity SET TestStepComplete = %s, TestCaseDetail = %s, "
                "Module = %s, BaseModifyTime = %s, "
                "TestId = %s, "
                "RunStatus = %s, "
                "PrecheckResult = %s, PrecheckFailedStep = %s, PrecheckFailedReason = %s, "
                "IntentHints = %s, IntentHintObtainedAt = %s, LlmFallbackEligible = %s, "
                "StartUrl = %s "
                "WHERE Id = %s"
            )
            _execute(cursor, sql, (test_step_complete, test_case_detail, module[:200],
                                   now, generate_meaningful_test_id(case_name),
                                   run_status,
                                   precheck_result, precheck_failed_step, precheck_failed_reason,
                                   intent_hints_json, now,
                                   1 if case_level_llm_eligible else 0,
                                   # StartUrl — resolved ABSOLUTE (P-Fix-StartUrlAbsolute)
                                   _absolute_start_url(conn, project_id, case),
                                   existing_id), conn)
        if case_role_handle:
            # v2 (Task 6): generator-defined marker refresh (independent of
            # the RoleId branch — a wall case carries role_handle='role_wall'
            # with an empty role = default account).
            # Task 8: RoleHandleDetail preserves runtime evidence — the
            # generator does NOT produce detail (None), so an unconditional
            # write would clobber backend-written states ('confirmed' via
            # ConfirmRoleHandle/Task 7, 'wall_broken' alarm) on every
            # re-import. Same preservation philosophy as Tag above: empty
            # incoming detail keeps the existing DB value.
            sql = (
                "UPDATE TestCaseEntity SET RoleHandleStatus = %s, "
                "RoleHandleDetail = CASE WHEN %s IS NULL OR %s = '' "
                "THEN RoleHandleDetail ELSE %s END, "
                "BaseModifyTime = %s WHERE Id = %s"
            )
            _execute(cursor, sql, (case_role_handle, case_role_detail,
                                   case_role_detail, case_role_detail or None,
                                   now, existing_id), conn)
        conn.commit()
        # Task 5.5: upsert TestCaseVariable entries (builtin variables like {timestamp})
        # P-Fix-ContractTypeDirection: pass the suite id resolved above so the
        # variable rows land in the same suite the unique names were scoped to.
        upsert_test_case_variables(conn, existing_id, case, project_id, suite_id=var_suite_id)
        return ImportResult(
            case_name=case_name, case_id=str(existing_id), action="updated"
        )

    new_id = generate_id()
    cursor = conn.cursor()
    # Tag: optional case tag from case["tag"] (INSERT only — the UPDATE path
    # above never touches Tag so manually tagged cases survive re-imports).
    sql = (
        "INSERT INTO TestCaseEntity "
        "(Id, ProjectId, TestId, TestName, TestStepComplete, TestCaseDetail, Module, Tag, "
        " BaseCreateTime, BaseCreatorId, BaseModifyTime, BaseModifierId, "
        " BaseVersion, BaseIsDelete, IsAutomation, NewCreate, IsWriteBackCompleted, "
        " AutoStepLock, Priority, IsLockQuery, AccountId, LibraryId, FileUploadId, "
        " RunResult, RunStatus, PrecheckResult, PrecheckFailedStep, PrecheckFailedReason, "
        " IntentHints, IntentHintObtainedAt, LlmFallbackEligible, StartUrl, RoleId, "
        " RoleHandleStatus, RoleHandleDetail) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        " 0, %s, %s, 0, 0, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    )
    params = (
        new_id, project_id, generate_meaningful_test_id(case_name), case_name[:500], test_step_complete,
        test_case_detail, module[:200], str(case.get("tag") or "")[:200],
        now, 0, now, 0,
        0, 0, 1, 1, 0,
        1, 0,
        account_id,  # AccountId (was hardcoded 0 — auto-resolved by import_cases)
        library_id,  # Library ID (auto-resolved by import_cases)
        run_status,  # RunStatus (always default — precheck never Blocks, subtask 3.5)
        precheck_result,  # PrecheckResult ('passed'/'failed'/'skipped'/'not_run')
        precheck_failed_step,  # PrecheckFailedStep (int or None)
        precheck_failed_reason,  # PrecheckFailedReason (str or None)
        intent_hints_json,  # IntentHints JSON (Task 7/8 — IntentHintLoader source)
        now,  # IntentHintObtainedAt = import timestamp (harness run time)
        1 if case_level_llm_eligible else 0,  # LlmFallbackEligible (bit)
        # StartUrl (orchestrator pre-step-1 goto) — resolved ABSOLUTE:
        # Playwright goto rejects relative URLs (P-Fix-StartUrlAbsolute).
        _absolute_start_url(conn, project_id, case),
        case_role or None,  # RoleId (P-MultiUserRole — backend priority-2 account match)
        case_role_handle or "",  # RoleHandleStatus (v2 dualization marker; column is NOT NULL DEFAULT '' — NULL violates the constraint, err 515)
        case_role_detail or None,  # RoleHandleDetail (empty ⇒ pending for privileged)
    )
    _execute(cursor, sql, params, conn)
    conn.commit()
    # Task 5.5: upsert TestCaseVariable entries (builtin variables like {timestamp})
    upsert_test_case_variables(conn, new_id, case, project_id)
    return ImportResult(case_name=case_name, case_id=str(new_id), action="inserted")


def delete_all_cases(conn, project_id: int) -> int:
    """Hard-delete ALL cases for a project (used by rollback).

    Per spec §8.6.2: soft-delete ineffective (LockStatusProvider didn't filter
    BaseIsDelete=0). Use hard-delete.

    Per spec §8.6.3: large records (locked scripts) can't be batch-deleted.
    But TestCaseEntity records are small (~50KB each for TestStepComplete JSON),
    so batch delete is OK.

    Returns: number of rows deleted.
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT COUNT(*) FROM TestCaseEntity WHERE ProjectId = %s",
        (project_id,),
        conn,
    )
    count = int(cursor.fetchone()[0])
    if count == 0:
        return 0
    # Task 5.5: delete TestCaseVariable entries BEFORE TestCaseEntity
    # (avoids orphaned variable records referencing deleted cases).
    _execute(
        cursor,
        "DELETE FROM TestCaseVariableEntity WHERE TestCaseId IN "
        "(SELECT Id FROM TestCaseEntity WHERE ProjectId = %s)",
        (project_id,),
        conn,
    )
    _execute(
        cursor,
        "DELETE FROM TestCaseEntity WHERE ProjectId = %s",
        (project_id,),
        conn,
    )
    conn.commit()
    return count


def delete_cases_by_ids(conn, case_ids: List[int]) -> int:
    """Hard-delete specific cases by their Id (used by incremental mode).

    Per spec §10 incremental mode: only cases listed in
    ``change_impact_report.affected_case_ids`` are deleted + regenerated;
    all other cases (and their run history) are preserved.

    Mirrors ``delete_all_cases`` cleanup pattern: deletes TestCaseVariable
    entries BEFORE TestCaseEntity to avoid orphaned variable records.

    Args:
        conn: DB connection.
        case_ids: List of TestCaseEntity.Id values to hard-delete.

    Returns:
        Number of rows deleted.
    """
    if not case_ids:
        return 0
    cursor = conn.cursor()
    # Normalize to int (defensive: change_impact_report may carry strings)
    int_ids: List[int] = []
    for cid in case_ids:
        try:
            int_ids.append(int(cid))
        except (ValueError, TypeError):
            logger.warning("delete_cases_by_ids — skipping non-numeric case_id: %r", cid)
    if not int_ids:
        return 0

    # Build parameterized IN clause: (id1, id2, ...)
    placeholders = ",".join(["%s"] * len(int_ids))
    # Delete TestCaseVariable entries first (avoid orphaned references)
    _execute(
        cursor,
        f"DELETE FROM TestCaseVariableEntity WHERE TestCaseId IN ({placeholders})",
        tuple(int_ids),
        conn,
    )
    _execute(
        cursor,
        f"DELETE FROM TestCaseEntity WHERE Id IN ({placeholders})",
        tuple(int_ids),
        conn,
    )
    conn.commit()
    # rowcount may be -1 on some drivers; use a COUNT query for accuracy
    _execute(
        cursor,
        f"SELECT COUNT(*) FROM TestCaseEntity WHERE Id IN ({placeholders})",
        tuple(int_ids),
        conn,
    )
    remaining = int(cursor.fetchone()[0])
    deleted = len(int_ids) - remaining
    logger.info(
        "delete_cases_by_ids — deleted %d/%d affected cases (remaining in set: %d)",
        deleted, len(int_ids), remaining,
    )
    return deleted


def stale_cleanup_blocked_by_profile(generation_profile: Optional[str]) -> bool:
    """P-Fix-ProfileAwareStaleGuard (2026-09-12): should upsert stale cleanup
    be BLOCKED for this run?

    Partial generation profiles ("debug" / "standard") intentionally generate
    a SUBSET of the full-profile case families (no LLM augmentation, no
    fault-injection / journey cases). Hard-deleting DB cases that are merely
    absent from such a partial batch would destroy families this run never
    generated (2026-09-12 DealForce: a reduced-set verification rerun would
    have hard-deleted 36 LLM-enhanced cases incl. the P56-P59 fault-injection
    family). Only the "full" profile — or legacy callers that don't pass a
    profile at all (None) — is authoritative for "this case no longer exists".

    Args:
        generation_profile: GenerationProfile of the producing run
            ("debug" | "standard" | "full" | None = legacy caller).

    Returns:
        True when stale cleanup must be skipped (partial profile).
    """
    if generation_profile is None:
        return False
    return str(generation_profile).strip().lower() in ("debug", "standard")


def _list_stale_case_names(
    conn, project_id: int, keep_case_names: set,
) -> set:
    """Return live TestNames NOT in ``keep_case_names`` (report only — NO delete).

    Read-only companion to ``delete_stale_cases`` used by the
    P-Fix-ProfileAwareStaleGuard branch: partial profiles skip the delete but
    still REPORT what would have been removed, so the import record and logs
    show exactly which families were preserved.
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT TestName FROM TestCaseEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0",
        (project_id,),
        conn,
    )
    return {
        (row[0] or "")
        for row in cursor.fetchall()
        if (row[0] or "") not in keep_case_names
    }


def delete_stale_cases(conn, project_id: int, keep_case_names: set) -> int:
    """Hard-delete cases whose TestName is NOT in ``keep_case_names``.

    P-Fix-UpsertKeepIds (2026-09-02): upsert mode no longer blanket-deletes
    all project cases before import (that orphaned TestCaseRunHistoryEntity
    records — 2026-09-02 DealForce re-import orphaned all 251 run-history
    rows of the 13:47 batch). Instead, incoming cases are upserted by
    TestName (existing rows keep their snowflake Id), and only cases that
    are no longer generated (stale) are hard-deleted via this helper.

    Mirrors ``delete_cases_by_ids`` cleanup: deletes TestCaseVariable
    entries BEFORE TestCaseEntity to avoid orphaned variable records.

    Args:
        conn: DB connection.
        project_id: Project whose cases are checked for staleness.
        keep_case_names: Set of TestName values from the incoming batch.
            Cases with a TestName outside this set are deleted.

    Returns:
        Number of stale rows deleted.
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT Id, TestName FROM TestCaseEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0",
        (project_id,),
        conn,
    )
    stale_ids: List[int] = []
    for row in cursor.fetchall():
        case_id, test_name = int(row[0]), (row[1] or "")
        if test_name not in keep_case_names:
            stale_ids.append(case_id)
    if not stale_ids:
        return 0
    logger.info(
        "delete_stale_cases — %d stale case(s) not in incoming batch "
        "(keeping %d named case(s))",
        len(stale_ids), len(keep_case_names),
    )
    return delete_cases_by_ids(conn, stale_ids)


def _capture_case_names(conn, project_id: int) -> Dict[str, str]:
    """Capture alive TestCaseId -> TestName before a replace-flow delete.

    P-Fix-SuiteCurationPreserve: ``reconcile_suite_and_runhistory`` uses this
    snapshot to remap suite memberships onto the re-inserted cases by name
    (old IDs are hard-deleted by ``delete_all_cases``, so the snapshot is the
    only place the old id -> name relation still exists).
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT Id, TestName FROM TestCaseEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0",
        (project_id,),
        conn,
    )
    return {str(r[0]): str(r[1] or "") for r in cursor.fetchall()}


def reconcile_suite_and_runhistory(
    conn,
    project_id: int,
    pre_delete_case_names: Optional[Dict[str, str]] = None,
) -> Dict[str, int]:
    """Surgically reconcile Suite.TestCaseIds and stale RunHistory.

    P-Fix-SuiteCurationPreserve (2026-09-22): the previous implementation
    blanket-overwrote every suite's TestCaseIds with the FULL project case
    list. In upsert mode existing cases keep their Ids, so curated suite
    memberships were still valid — yet every suite got rewritten to contain
    every case, and users saw the same N cases in all suites.

    Current behavior:
      - Suite members referencing ALIVE cases are preserved as-is.
      - Members referencing deleted cases are remapped via ``id_map``
        (built from ``pre_delete_case_names``: old case id -> old case
        name, matched against the alive case with the same name — replace
        flow) or dropped when no mapping exists (stale cleanup).
      - Newly imported cases are NOT auto-added to any suite; suite
        curation stays exactly as the user left it.
      - Pending RunHistory rows (RunStatus 1=NoStart, 2=Running, 4=Deferred)
        are invalidated ONLY when their TestCaseId no longer exists, so
        AutoJob stops picking up rows that would fail with "TestCase not
        found" while pending runs of kept cases remain schedulable.

    Args:
        conn: DB connection (pyodbc / psycopg2-like cursor interface).
        project_id: Project ID whose cases were just imported.
        pre_delete_case_names: Optional map of OLD TestCaseId -> OLD
            TestName captured before ``delete_all_cases`` (replace flow).
            Enables name-based membership remapping; None/empty skips it.

    Returns:
        Dict with keys: ``new_case_count``, ``suites_updated``,
        ``runhistory_invalidated``, ``suite_members_dropped``.
    """
    cursor = conn.cursor()

    # 1. Load alive cases (id + name) for membership validation / remapping.
    _execute(
        cursor,
        "SELECT Id, TestName FROM TestCaseEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0 ORDER BY Id",
        (project_id,),
        conn,
    )
    alive_rows = cursor.fetchall()
    alive_ids = {str(r[0]) for r in alive_rows}
    alive_by_name: Dict[str, str] = {}
    for r in alive_rows:
        name = str(r[1] or "").strip()
        if name and name not in alive_by_name:
            alive_by_name[name] = str(r[0])

    # 2. Build old-id -> new-id mapping for the replace flow.
    id_map: Dict[str, str] = {}
    for old_id, old_name in (pre_delete_case_names or {}).items():
        new_id = alive_by_name.get(str(old_name or "").strip())
        if new_id and new_id != str(old_id):
            id_map[str(old_id)] = new_id

    # 3. Surgical suite membership reconciliation: keep alive members,
    #    remap/drop dead ones, never add cases the user did not curate.
    _execute(
        cursor,
        "SELECT Id, TestCaseIds FROM SuiteEntity "
        "WHERE ProjectId = %s AND BaseIsDelete = 0",
        (project_id,),
        conn,
    )
    suite_rows = cursor.fetchall()
    suites_updated = 0
    members_dropped = 0
    for suite_id, raw_ids in suite_rows:
        members = [m.strip() for m in str(raw_ids or "").split(",") if m.strip()]
        new_members: List[str] = []
        seen = set()
        for m in members:
            if m in alive_ids:
                mapped = m
            elif m in id_map:
                mapped = id_map[m]
            else:
                members_dropped += 1
                continue
            if mapped not in seen:
                seen.add(mapped)
                new_members.append(mapped)
        if new_members != members:
            _execute(
                cursor,
                "UPDATE SuiteEntity SET TestCaseIds = %s WHERE Id = %s",
                (",".join(new_members), suite_id),
                conn,
            )
            suites_updated += 1
    if suites_updated:
        conn.commit()
        logger.info(
            "Surgically reconciled %d/%d SuiteEntity record(s) for project_id=%d "
            "(%d dead member(s) dropped/remapped; curated memberships preserved)",
            suites_updated, len(suite_rows), project_id, members_dropped,
        )

    # 4. Invalidate stale RunHistory rows whose TestCaseId no longer exists.
    _execute(
        cursor,
        "SELECT Id, TestCaseId FROM TestCaseRunHistoryEntity "
        "WHERE ProjectId = %s AND RunStatus IN (1, 2, 4)",
        (project_id,),
        conn,
    )
    pending_rows = cursor.fetchall()
    dead_history_ids = [
        str(r[0]) for r in pending_rows if str(r[1]) not in alive_ids
    ]
    invalidated = 0
    if dead_history_ids:
        id_list = ",".join(str(int(i)) for i in dead_history_ids)
        _execute(
            cursor,
            "UPDATE TestCaseRunHistoryEntity SET RunStatus = 3, RunResult = 2, "
            "EndRunTime = GETDATE() WHERE Id IN (%s)" % id_list,
            (),
            conn,
        )
        invalidated = cursor.rowcount
        conn.commit()
        logger.info(
            "Invalidated %d stale RunHistory records for project_id=%d "
            "(marked as Finished+Failure to prevent AutoJob 'TestCase not found' errors)",
            invalidated, project_id,
        )

    return {
        "new_case_count": len(alive_ids),
        "suites_updated": suites_updated,
        "runhistory_invalidated": invalidated,
        "suite_members_dropped": members_dropped,
    }


def clean_stale_capabilities(conn, project_name: str) -> Dict[str, int]:
    """Hard-delete stale/orphan capability records for a project (clean restart).

    Called from ``import_cases`` AFTER ``reconcile_suite_and_runhistory``. At
    this point old TestCase records are already hard-deleted and new ones
    inserted, so the two project-scoped tables below may hold records that no
    longer correspond to any TestCase. Both tables key by ``Project`` (string
    slug, NOT ProjectId FK), so they accumulate across reruns without automatic
    cleanup.

    Cleanup targets (only project-scoped stale/broken records; valid learning
    and historical "resolved" records are preserved):

    1. ``CapabilityLearnedEntity`` WHERE ``Project=? AND Status='stale'``
       These are confirmed broken selectors (Confidence < 0.3). FastPath
       queries filter ``Status='active'`` so stale rows are never used —
       keeping them is pure waste. Active records are preserved (still valid
       learned selectors that may hit in the new run).

    2. ``CapabilityGapEntity`` WHERE ``Project=? AND Status='open'``
       These are unresolved gaps from previous runs. If the gap still exists
       it will be re-detected during subsequent test execution (CapabilityGap
       is fire-and-forget upsert by Project+Context+Action). ``resolved``
       records are preserved (historical "we fixed this" audit trail).

    Non-fatal: any DB error is caught and logged so it never crashes the
    import (cases are already inserted at this point). Returns 0 counts on
    failure so the caller can log without branching.

    Args:
        conn: DB connection (pymssql / pyodbc-like cursor interface).
        project_name: Project slug (e.g. "testing_coworker") — matches the
            ``Project`` column in both capability tables.

    Returns:
        Dict with keys ``stale_learned_deleted``, ``open_gaps_deleted``,
        and ``orphan_gaps_deleted``.
    """
    result = {"stale_learned_deleted": 0, "open_gaps_deleted": 0, "orphan_gaps_deleted": 0}
    if not project_name:
        logger.warning(
            "clean_stale_capabilities: project_name empty — skipping cleanup"
        )
        return result

    cursor = conn.cursor()

    # 1. Hard-delete stale CapabilityLearned records (confirmed broken selectors)
    try:
        _execute(
            cursor,
            "DELETE FROM CapabilityLearnedEntity WHERE Project = %s AND Status = 'stale'",
            (project_name,),
            conn,
        )
        result["stale_learned_deleted"] = cursor.rowcount
        conn.commit()
        if result["stale_learned_deleted"] > 0:
            logger.info(
                "Cleaned %d stale CapabilityLearned records for project '%s' "
                "(Status='stale' = Confidence < 0.3, no longer used by FastPath)",
                result["stale_learned_deleted"], project_name,
            )
    except Exception as e:
        # Non-fatal: stale cleanup failure must not crash the import.
        logger.error(
            "clean_stale_capabilities: failed to delete stale CapabilityLearned "
            "for project '%s': %s (non-fatal)", project_name, e,
        )
        try:
            conn.rollback()
        except Exception:
            pass

    # 2. Hard-delete open CapabilityGap records (will be re-detected if still relevant)
    try:
        _execute(
            cursor,
            "DELETE FROM CapabilityGapEntity WHERE Project = %s AND Status = 'open'",
            (project_name,),
            conn,
        )
        result["open_gaps_deleted"] = cursor.rowcount
        conn.commit()
        if result["open_gaps_deleted"] > 0:
            logger.info(
                "Cleaned %d open CapabilityGap records for project '%s' "
                "(Status='open' from previous runs; will be re-detected during "
                "test execution if the gap still exists)",
                result["open_gaps_deleted"], project_name,
            )
    except Exception as e:
        logger.error(
            "clean_stale_capabilities: failed to delete open CapabilityGap "
            "for project '%s': %s (non-fatal)", project_name, e,
        )
        try:
            conn.rollback()
        except Exception:
            pass

    # 3. Hard-delete orphaned gaps with Project='unknown'/empty/NULL.
    # These are from an action_codegen bug where the project name wasn't passed
    # through (logs show "project=(missing)"), so gaps were recorded with
    # Project='unknown' instead of the real project slug. Such records can't be
    # filtered by project in the developer dashboard and accumulate as orphans.
    # Legitimate gaps should have a proper project name; 'unknown' is always a bug.
    try:
        _execute(
            cursor,
            "DELETE FROM CapabilityGapEntity WHERE Status = 'open' AND "
            "(Project = 'unknown' OR Project = '' OR Project IS NULL)",
            (),
            conn,
        )
        orphan_gaps = cursor.rowcount
        result["orphan_gaps_deleted"] = orphan_gaps
        conn.commit()
        if orphan_gaps > 0:
            logger.info(
                "Cleaned %d orphaned CapabilityGap records (Project='unknown'/empty "
                "— from action_codegen project-name-missing bug; will be re-detected "
                "with correct project name if the gap still exists)",
                orphan_gaps,
            )
    except Exception as e:
        logger.error(
            "clean_stale_capabilities: failed to delete orphaned CapabilityGap: "
            "%s (non-fatal)", e,
        )
        try:
            conn.rollback()
        except Exception:
            pass

    return result


# ── Error detail helpers (Task 4) + DB comparison (Task 5) ──────────────────


def _extract_sql_state(exc: Exception) -> str:
    """Extract ODBC/pymssql SQLSTATE from an exception, if available.

    pyodbc: ``exc.args[0]`` is a tuple ``(sqlstate, native_error, message)``.
    pymssql: ``exc.args[0]`` is typically the message string (no sqlstate).

    Returns "" when no SQLSTATE can be located.
    """
    try:
        args = getattr(exc, "args", None) or []
        if args and isinstance(args[0], tuple) and len(args[0]) >= 1:
            return str(args[0][0]) or ""
    except Exception:
        pass
    return ""


def _build_case_error_detail(
    conn, project_id: int, case_name: str, mode: str, exc: Exception,
) -> Dict[str, Any]:
    """Build a detailed error dict for a single-case import failure (SubTask 4.2).

    Determines which operation (``insert`` vs ``update``) failed by re-checking
    case existence for upsert mode. The existence lookup is best-effort: when
    the DB connection itself is failing, the lookup also fails and we default
    to ``update`` (the more common upsert path for already-imported projects).
    """
    sql_state = _extract_sql_state(exc)
    existing_id_str = ""
    if mode == "upsert":
        try:
            existing = find_existing_case_id(conn, project_id, case_name)
            if existing is not None:
                operation = "update"
                existing_id_str = str(existing)
            else:
                operation = "insert"
        except Exception:
            # Lookup also failed (e.g. connection dropped) — best-effort default.
            operation = "update"
    else:
        operation = "insert"
    return {
        "case_id": existing_id_str,
        "case_name": case_name,
        "error": f"{type(exc).__name__}: {exc}",
        "sql_state": sql_state,
        "operation": operation,
    }


def _query_db_case_count(conn, project_id: int) -> int:
    """Query ``TestCaseEntity`` count for a project (Task 5.1).

    Returns the row count for ``ProjectId = project_id`` (regardless of
    ``BaseIsDelete`` — mirrors what the operator sees in the DB).
    """
    cursor = conn.cursor()
    _execute(
        cursor,
        "SELECT COUNT(*) FROM TestCaseEntity WHERE ProjectId = %s",
        (project_id,),
        conn,
    )
    row = cursor.fetchone()
    return int(row[0]) if row else 0


def _record_db_comparison_safe(
    conn, project_id: int, cases_count: int,
    results: "List[ImportResult]", expected_to_db: Optional[int],
) -> None:
    """Query DB count + record db_comparison in PipelineRunReport (Task 5).

    Non-blocking: catches all exceptions so observability never crashes the
    import (per spec §13.8). When ``conn`` is None (DB unreachable), records
    ``actual_to_db=0`` and ``actual_import=0`` so the report still reflects
    the failure.

    Args:
        conn: DB connection (None when connection failed).
        project_id: Project ID whose cases were imported.
        cases_count: Number of cases sent to the importer (expected_import).
        results: Per-case ImportResult list (used to compute actual_import).
        expected_to_db: Generated case count for db_comparison. When None,
            falls back to ``cases_count`` (best available in this scope — the
            true generated count lives in generated_cases_v2.json and should
            be passed by the caller for precision).
    """
    # Query actual DB count (Task 5.1)
    if conn is not None:
        try:
            actual_to_db = _query_db_case_count(conn, project_id)
        except Exception as exc:
            logger.warning(
                "DB count query failed: %s — recording actual_to_db=0", exc,
            )
            actual_to_db = 0
    else:
        actual_to_db = 0
        logger.warning(
            "DB connection unavailable — recording actual_to_db=0, "
            "actual_import=0 (HARNESS_DB_CONN_STR may be unset)",
        )
    # Compute actual_import = inserted + updated (cases that reached DB).
    inserted_n = sum(1 for r in results if r.action == "inserted")
    updated_n = sum(1 for r in results if r.action == "updated")
    actual_import = inserted_n + updated_n
    exp_to_db = expected_to_db if expected_to_db is not None else cases_count
    try:
        # Local import to avoid any module-load-order issues.
        from semantic_harness._90_pipeline.pipeline_run_report import (
            PipelineRunReport,
        )
        PipelineRunReport.instance().record_db_comparison(
            expected_to_db=exp_to_db,
            actual_to_db=actual_to_db,
            expected_import=cases_count,
            actual_import=actual_import,
        )
        logger.info(
            "DB comparison: expected_to_db=%d actual_to_db=%d "
            "expected_import=%d actual_import=%d",
            exp_to_db, actual_to_db, cases_count, actual_import,
        )
    except Exception as exc:  # noqa: BLE001 — observability must not raise
        logger.warning(
            "record_db_comparison failed: %s — non-blocking", exc,
        )


# ── Stable-ID upsert + duplicate protection (spec: repair-cases-only-pipeline-drop-gates 4.1/4.2) ──
#
# The importer historically upserted by TestName, so same-name cases in one
# batch collapsed last-writer-wins (flow_tms 2026-09-21: 3 duplicate groups,
# 4 collapsed rows, 3 unique step sequences lost). The upsert key is now a
# STABLE BUSINESS ID, and duplicate-name groups are NEVER collapsed: every
# occurrence is kept as its own row (occurrences 2..N get a "[variant i]"
# disambiguated TestName so the name-based find_existing_case_id dedup cannot
# merge them), and a duplicate manifest with a per-group step-sequence diff is
# written for human adjudication ("true duplicate" vs "same-name different
# content").

def _action_sequence_signature(steps: List[Any]) -> str:
    """Stable md5 signature of a case's (step_no, action) sequence."""
    import hashlib
    seq = [
        (int(s.get("step_no", 0) or 0), str(s.get("action", "")))
        for s in (steps or []) if isinstance(s, dict)
    ]
    return hashlib.md5(json.dumps(seq, ensure_ascii=False).encode("utf-8")).hexdigest()


def _step_content_signature(steps: List[Any]) -> str:
    """Stable md5 signature of a case's full step content (action + expectation + parameter + originalValue)."""
    import hashlib
    seq = [
        {
            "step_no": int(s.get("step_no", 0) or 0),
            "action": str(s.get("action", "")),
            "expectation": str(s.get("expectation", "") or s.get("expected", "")),
            "parameter": str(s.get("parameter", "")),
            "originalValue": str(s.get("originalValue", "")),
        }
        for s in (steps or []) if isinstance(s, dict)
    ]
    return hashlib.md5(json.dumps(seq, ensure_ascii=False).encode("utf-8")).hexdigest()


def _stable_case_key(case: Dict[str, Any], occurrence_index: int) -> str:
    """Return the stable business ID used as the upsert key (subtask 4.1).

    Prefers an existing business ID on the case payload (test_id / TestId /
    case_id / CaseId, in that order). When none is present, derives a stable
    key from the case name + its 1-based occurrence index within this batch
    — deterministic for a stable input ordering, and NEVER a bare case name
    (bare names are what caused the last-writer-wins collapse).
    """
    for key in ("test_id", "TestId", "case_id", "CaseId"):
        val = case.get(key)
        if val:
            return str(val)
    name = str(case.get("case_name", "") or "")
    return f"{name}#{occurrence_index}"


def build_duplicate_manifest(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build the duplicate manifest with a per-group step-sequence diff (subtask 4.2).

    Groups same-name cases (name = case_name). For each group with >1
    variant the manifest records: variant count, per-variant step count +
    action-sequence signature + content signature, whether ALL variants
    share one action sequence, how many DISTINCT step signatures exist, how
    many rows the old name-based upsert would have collapsed, and how many
    unique step sequences it would have lost.
    """
    by_name: Dict[str, List[Dict[str, Any]]] = {}
    for case in cases or []:
        if not isinstance(case, dict):
            continue
        by_name.setdefault(str(case.get("case_name", "") or ""), []).append(case)

    groups: List[Dict[str, Any]] = []
    collapsed_rows_prevented = 0
    unique_contents_recovered = 0
    for name, variants in by_name.items():
        if len(variants) < 2:
            continue
        variant_rows: List[Dict[str, Any]] = []
        action_sigs: List[str] = []
        content_sigs: List[str] = []
        for occ, case in enumerate(variants, 1):
            steps = case.get("steps") or []
            a_sig = _action_sequence_signature(steps)
            c_sig = _step_content_signature(steps)
            action_sigs.append(a_sig)
            content_sigs.append(c_sig)
            variant_rows.append({
                "variant": occ,
                "stable_key": _stable_case_key(case, occ),
                "step_count": len(steps),
                "action_sequence_signature": a_sig,
                "step_content_signature": c_sig,
                "db_case_name": name if occ == 1 else f"{name} [variant {occ}]",
            })
        distinct_content_sigs = len(set(content_sigs))
        distinct_action_sigs = len(set(action_sigs))
        collapsed_rows_prevented += len(variants) - 1
        unique_contents_recovered += max(distinct_content_sigs - 1, 0)
        groups.append({
            "case_name": name,
            "variant_count": len(variants),
            "distinct_step_signatures": distinct_content_sigs,
            "distinct_action_sequences": distinct_action_sigs,
            "identical_action_sequences": distinct_action_sigs == 1,
            "identical_content": distinct_content_sigs == 1,
            "rows_collapsed_by_old_upsert": len(variants) - 1,
            "unique_contents_lost_by_old_upsert": max(distinct_content_sigs - 1, 0),
            "variants": variant_rows,
        })

    return {
        "generated_at": datetime.now().isoformat(),
        "spec": "repair-cases-only-pipeline-drop-gates (subtask 4.2)",
        "upsert_key": "stable business ID (test_id/TestId/case_id, else name#occurrence)",
        "resolution": "kept_all — duplicate-name variants are never last-writer-wins collapsed",
        "duplicate_group_count": len(groups),
        "collapsed_rows_prevented": collapsed_rows_prevented,
        "unique_contents_recovered": unique_contents_recovered,
        "groups": groups,
    }


def write_duplicate_manifest(manifest: Dict[str, Any], output_path: Path) -> Optional[Path]:
    """Write duplicate_manifest.json (best-effort — returns the path or None)."""
    try:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8",
        )
        logger.info(
            "Duplicate manifest written to %s (%d group(s), %d collapsed row(s) prevented)",
            output_path, manifest.get("duplicate_group_count", 0),
            manifest.get("collapsed_rows_prevented", 0),
        )
        return output_path
    except OSError as exc:
        logger.warning("Failed to write duplicate manifest %s: %s", output_path, exc)
        return None


def _prepare_import_batch(
    cases: List[Dict[str, Any]],
) -> tuple:
    """Prepare the import batch for stable-ID upsert + duplicate protection.

    Returns ``(prepared_cases, duplicate_manifest)``:

    - ``prepared_cases``: same order/length as ``cases``. Occurrences 2..N of
      a duplicate name are SHALLOW COPIES with a disambiguated
      ``case_name`` ("{name} [variant {i}]") so the name-based
      ``find_existing_case_id`` lookup cannot merge them into the first
      occurrence — all records are kept (subtask 4.2: never overwrite).
      First occurrences are the ORIGINAL dicts (identity preserved, so
      in-place mutation by stale detection still works).
    - ``duplicate_manifest``: see :func:`build_duplicate_manifest`.
    """
    manifest = build_duplicate_manifest(cases)
    dup_names = {g["case_name"] for g in manifest.get("groups", [])}
    occurrence: Dict[str, int] = {}
    prepared: List[Dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            prepared.append(case)
            continue
        name = str(case.get("case_name", "") or "")
        occ = occurrence.get(name, 0) + 1
        occurrence[name] = occ
        if name in dup_names and occ > 1:
            copy = dict(case)
            copy["case_name"] = f"{name} [variant {occ}]"
            copy["_duplicate_variant_of"] = name
            prepared.append(copy)
        else:
            prepared.append(case)
    return prepared, manifest


# ── Main ─────────────────────────────────────────────────────────────────────

def import_cases(
    cases: List[Dict[str, Any]],
    project_id: int,
    mode: str,
    conn_str: str,
    library_id: Optional[int] = None,
    account_id: Optional[int] = None,
    skip_delete: bool = False,
    expected_to_db: Optional[int] = None,
    precheck_map: Optional[Dict[str, Dict[str, Any]]] = None,
    project_name: Optional[str] = None,
    change_impact_report: Optional[Dict[str, Any]] = None,
    generation_profile: Optional[str] = None,
    report_dir: Optional[Path] = None,
) -> List[ImportResult]:
    """Import cases to DB. Returns list of per-case results.

    Modes:
      - insert: Hard-deletes ALL old cases for the project BEFORE importing
        new ones (clean slate; per user mandate: boldly delete broken cases).
        Uses ``DELETE FROM`` (hard-delete), NOT soft-delete. Run history for
        the project is orphaned by design.
      - upsert: P-Fix-UpsertKeepIds (2026-09-02) — does NOT blanket-delete.
        Incoming cases are upserted by TestName: existing rows are UPDATED
        in place (keeping their snowflake Id, so TestCaseRunHistoryEntity
        references stay valid), new cases are INSERTED. After upserting,
        only STALE cases (in DB but not in the incoming batch) are
        hard-deleted. Suites are re-pointed to the current case set.
      - incremental: Preserves existing cases; only deletes cases listed in
        ``change_impact_report.affected_case_ids``, then upserts the new
        cases passed in. Unaffected cases retain their run history. Per
        spec §10. Requires ``change_impact_report`` parameter.
      - delete: Hard-deletes ALL cases for the project (rollback only).

    Per-case failures are logged and skipped — they do NOT crash the
    import. DB connection failure is also non-fatal: returns a single
    error result so the caller can generate a report explaining DB is
    unavailable. Progress is logged every 100 cases.

    Task 4: detailed error dicts (DB conn failure / per-case failure) are
    attached to each error ``ImportResult`` via ``error_detail`` and
    surfaced in ``summary.errors`` by ``save_import_report``.
    Task 5: after import (success or failure), queries the DB case count
    and records ``db_comparison`` in the ``PipelineRunReport`` singleton.

    Args:
        library_id: Optional Library ID to assign to imported cases. When
            None, auto-detects the project's "ALL Test Cases" library via
            _resolve_default_library_id. When 0, cases are invisible in
            the frontend library page.
        skip_delete: When True, skip the hard-delete step. Used by
            self_verify_runner to insert typical cases WITHOUT deleting
            the main cases already imported in Step 7a. Without this,
            self_verify would wipe out the 21 main cases and leave only
            3 typical cases in DB (the "3 cases" bug, 2026-08-04).
        expected_to_db: Generated case count (from generated_cases_v2.json)
            for the db_comparison block. When None, falls back to
            ``len(cases)`` (best available in this scope — the true
            generated count is filtered by the quality gate before
            reaching the importer, so pass it from the caller for precision).
        precheck_map: P1-Precheck (Task 8.2) — ``{case_name: result_entry}``
            from ``_load_precheck_results``. When provided, stamps
            ``PrecheckResult`` + ``PrecheckFailedStep`` +
            ``PrecheckFailedReason`` on each row (advisory flag only — failed
            precheck NO LONGER sets RunStatus=Blocked, spec:
            repair-cases-only-pipeline-drop-gates subtask 3.5). When None or
            case not in map, ``PrecheckResult='not_run'`` (legacy). The caller
            (run_pipeline._run_import_postprocess) loads this via
            ``_load_precheck_results(config.output_dir)`` before calling.
        change_impact_report: Per spec §10 incremental mode — output of
            ``change_detector.detect_changes()``. When present AND
            mode=="incremental", only cases in ``affected_case_ids`` are
            deleted; all other existing cases are preserved. Ignored for
            non-incremental modes.
        generation_profile: P-Fix-ProfileAwareStaleGuard (2026-09-12) —
            GenerationProfile of the run that produced this batch
            ("debug" | "standard" | "full"; None = legacy caller). Partial
            profiles (debug/standard) intentionally generate a SUBSET of the
            full families, so upsert-mode stale cleanup is SKIPPED: DB cases
            absent from the batch are PRESERVED and reported as a skipped
            entry. Only "full" (or legacy None) is authoritative for
            retiring cases.
        report_dir: When given and duplicate-name groups exist, the
            duplicate manifest (with per-group step-sequence diff) is written
            to ``<report_dir>/duplicate_manifest.json`` (subtask 4.2).
    """
    results: List[ImportResult] = []
    # Subtask 4.1/4.2 (stable-ID upsert + duplicate protection): disambiguate
    # duplicate-name occurrences BEFORE any name-based dedup can collapse
    # them, and build the duplicate manifest with the step-sequence diff.
    cases, duplicate_manifest = _prepare_import_batch(cases)
    if (
        duplicate_manifest.get("duplicate_group_count", 0) > 0
        and report_dir is not None
    ):
        write_duplicate_manifest(duplicate_manifest, report_dir / "duplicate_manifest.json")
    try:
        conn = _get_connection(conn_str)
    except Exception as e:
        logger.error("DB connection failed: %s — generating error report", e)
        # SubTask 4.1: record detailed DB connection failure error so the
        # report explains WHY the connection failed (env var unset vs
        # wrong credentials vs network) instead of a bare exception string.
        conn_str_preview = conn_str[:50] if conn_str else ""
        conn_error_detail = {
            "error": "DB connection failed",
            "env_var": "HARNESS_DB_CONN_STR",
            "env_var_set": bool(conn_str),
            "conn_str_preview": conn_str_preview,
            "hint": "Set $env:HARNESS_DB_CONN_STR from appsettings.json DBConnectionString",
        }
        results.append(ImportResult(
            case_name=f"<ALL {len(cases)} cases>",
            action="error",
            reason=f"DB connection failed: {type(e).__name__}: {e}",
            error_detail=conn_error_detail,
        ))
        # Task 5: DB unreachable — record actual_to_db=0, actual_import=0
        # so the report still reflects the failure (per SubTask 5.2).
        _record_db_comparison_safe(None, project_id, len(cases), results, expected_to_db)
        return results
    try:
        # Auto-detect project's "ALL Test Cases" library when --library-id
        # is not specified. Cases need a real LibraryId to be visible in
        # the frontend library page.
        if library_id is None:
            library_id = _resolve_default_library_id(conn, project_id)
            if library_id:
                logger.info(
                    "Auto-detected project library ID: %d (ALL Test Cases or most recent)",
                    library_id,
                )
            else:
                logger.warning(
                    "No library found for project_id=%d — cases will be inserted "
                    "with LibraryId=0 (invisible in frontend library page). "
                    "Pass --library-id explicitly to assign cases to a library.",
                    project_id,
                )

        # Auto-detect a non-placeholder AgentAccountSecret when --account-id
        # is not specified. Cases need a real AccountId so AutoJob can load
        # valid credentials; AccountId=0 causes AutoJob fallback to pick a
        # placeholder account (e.g. INVALID!@#$) which CredentialValidator
        # rejects (92% failure rate observed 2026-08-17).
        # P-Fix-ProjectScopedAccount: resolution is scoped to the project's
        # environments so an external SUT project (dealforce) never picks the
        # platform's Local Dev admin account.
        if account_id is None:
            account_id = _resolve_default_account_id(conn, project_id=project_id)
            if account_id:
                logger.info(
                    "Auto-detected AgentAccountSecret ID: %d (project-scoped: "
                    "project_id=%d envs first, then legacy global fallback)",
                    account_id, project_id,
                )
            else:
                logger.warning(
                    "No non-placeholder AgentAccountSecret found — cases will be "
                    "inserted with AccountId=0 (AutoJob will fail with "
                    "'Credential validation failed: Username is a placeholder value'). "
                    "Pass --account-id explicitly to link a valid account.",
                )

        # ── Per-module library import (user mandate: "library 的导入要按模块
        # 导入") ────────────────────────────────────────────────────────────
        # Build a {module_name: library_id} map so cases are assigned to the
        # library entry matching their Module field, instead of dumping all
        # cases into the project's "ALL Test Cases" library. The frontend
        # Library page sidebar shows one entry per module; clicking a module
        # shows only that module's cases. Cases without a module fall back
        # to library_id (the project default / ALL Test Cases).
        module_library_map = _build_module_library_map(
            conn, project_id, cases,
            default_library_id=library_id,
            account_id=account_id,
        )

        if mode == "delete":
            n = delete_all_cases(conn, project_id)
            results.append(ImportResult(
                case_name=f"<ALL ProjectId={project_id}>",
                action="deleted",
                reason=f"{n} rows hard-deleted",
            ))
            return results

        # ── Task 16: Variable contract protection (STALE detection) ────
        # Detect steps whose harness-generated IntentHints became stale
        # (modified after IntentHintObtainedAt). For each stale step:
        #   1. Log the STALE event for traceability.
        #   2. Clear the step's intent_hint so build_intent_hints_json omits
        #      it from the IntentHints DB column — runtime sees a missing
        #      IntentHint entry and re-standardizes that step.
        #   3. Set _stale_llm_fallback=True on the case so
        #      compute_case_level_llm_eligible returns True, enabling LLM
        #      fallback at runtime for the stale step.
        stale_steps = _detect_stale_steps(cases)
        if stale_steps:
            stale_case_names: set = set()
            for case_name, step_idx, reason in stale_steps:
                logger.info(
                    "[CaseImporter-STALE] case=%s step=%d reason=%s",
                    case_name, step_idx, reason,
                )
                stale_case_names.add(case_name)
            # Mutate case dicts in-place so downstream insert_case /
            # upsert_case read the cleared intent_hint and the stale flag.
            for case in cases:
                if not isinstance(case, dict):
                    continue
                cn = case.get("case_name", "")
                if cn not in stale_case_names:
                    continue
                steps = case.get("steps", []) or []
                if not isinstance(steps, list):
                    continue
                for case_name, step_idx, reason in stale_steps:
                    if case_name != cn:
                        continue
                    if 0 <= step_idx < len(steps) and isinstance(steps[step_idx], dict):
                        # Clear IntentHints for the stale step so runtime
                        # knows to re-standardize it.
                        steps[step_idx]["intent_hint"] = None
                # Mark the case as LLM-fallback-eligible so runtime can
                # use LLM fallback for the stale step(s).
                case["_stale_llm_fallback"] = True
            logger.info(
                "STALE detection: %d stale step(s) across %d case(s) — "
                "cleared IntentHints and enabled LLM fallback for affected cases",
                len(stale_steps), len(stale_case_names),
            )

        # ── Incremental mode (spec §10) ────────────────────────────────
        # Only delete cases listed in change_impact_report.affected_case_ids;
        # preserve all other existing cases (and their run history).
        # Then upsert the new cases passed in.
        project_display = _project_display_name(project_id)
        if mode == "incremental":
            affected_ids: List[int] = []
            if change_impact_report:
                affected_ids = list(change_impact_report.get("affected_case_ids", []))
            if not affected_ids:
                logger.info(
                    "Incremental mode for project '%s' — no affected_case_ids in "
                    "change_impact_report; upserting %d new cases without deleting any",
                    project_display, len(cases),
                )
            else:
                try:
                    deleted_count = delete_cases_by_ids(conn, affected_ids)
                    logger.info(
                        "Incremental mode for project '%s' — deleted %d/%d affected "
                        "cases (preserving all others)",
                        project_display, deleted_count, len(affected_ids),
                    )
                    results.append(ImportResult(
                        case_name=f"<{len(affected_ids)} affected cases>",
                        action="deleted",
                        reason=f"{deleted_count} affected cases hard-deleted (incremental)",
                    ))
                except Exception as e:
                    logger.error(
                        "Incremental mode — failed to delete affected cases for "
                        "project '%s': %s — aborting to avoid corrupting state",
                        project_display, e,
                    )
                    return [ImportResult(
                        case_name=f"<ALL {len(cases)} cases>",
                        action="error",
                        reason=f"Incremental delete failed: {type(e).__name__}: {e}",
                    )]
            # In incremental mode, always use upsert for the new cases
            # (find_existing_case_id by TestName; since affected cases were
            # deleted, these will typically be inserts).
            total = len(cases)
            for i, case in enumerate(cases, 1):
                case_name = case.get("case_name", f"<unknown #{i}>")
                try:
                    case_module = case.get("module", "") or case.get("page_name", "") or ""
                    case_library_id = module_library_map.get(
                        case_module, module_library_map.get("", library_id),
                    )
                    r = upsert_case(conn, case, project_id, library_id=case_library_id,
                                    account_id=account_id,
                                    precheck_map=precheck_map)
                    results.append(r)
                    logger.info("[%d/%d] %s: %s (id=%s) %s",
                                i, total, r.case_name, r.action, r.case_id, r.reason)
                except Exception as e:
                    logger.error("[%d/%d] FAILED to upsert '%s': %s", i, total, case_name, e)
                    case_error_detail = _build_case_error_detail(
                        conn, project_id, case_name, "upsert", e,
                    )
                    results.append(ImportResult(
                        case_name=case_name,
                        action="error",
                        reason=f"{type(e).__name__}: {e}",
                        error_detail=case_error_detail,
                    ))
                if i % 100 == 0 and i < total:
                    inserted = sum(1 for r in results if r.action == "inserted")
                    updated = sum(1 for r in results if r.action == "updated")
                    errors = sum(1 for r in results if r.action == "error")
                    logger.info(
                        "=== Incremental Progress: %d/%d (%.0f%%) | inserted=%d "
                        "updated=%d errors=%d ===",
                        i, total, i * 100.0 / total, inserted, updated, errors,
                    )
            inserted_count = sum(1 for r in results if r.action == "inserted")
            logger.info(
                "Incremental import complete for project '%s': %d inserted, %d updated",
                project_display, inserted_count,
                sum(1 for r in results if r.action == "updated"),
            )
            # Incremental mode: skip suite/runhistory reconciliation (only
            # affected cases were deleted, not the whole project — stale-ref
            # risk is limited to the affected subset, which the upserted
            # cases replace by TestName).
            return results

        # ── Pre-import cleanup, per mode ───────────────────────────────
        #
        # insert: Hard-delete ALL old cases for the project before importing
        # new ones. Per user mandate: "对于之前生成的case 不要软删除大胆的删了"
        # — boldly delete the 182 broken P30-P47 cases so the new high-quality
        # cases don't conflict with stale entries. Uses `DELETE FROM`
        # (hard-delete), NOT `UPDATE ... SET BaseIsDelete = 1` (soft-delete).
        #
        # upsert (P-Fix-UpsertKeepIds 2026-09-02): NO blanket delete. The old
        # delete-all-before-upsert made every upsert a fresh INSERT with a new
        # snowflake Id — orphaning ALL TestCaseRunHistoryEntity references
        # (2026-09-02 DealForce: the 13:47 batch's 251 run-history rows all
        # pointed at deleted TestCaseIds after the 19:06 re-import). Instead:
        #   1. Upsert incoming cases by TestName (upsert_case UPDATEs in place,
        #      keeping the Id; INSERTs only what's genuinely new).
        #   2. AFTER upserting, hard-delete stale cases (in DB but no longer
        #      generated) via delete_stale_cases.
        #
        # skip_delete=True: skip cleanup entirely. Used by self_verify_runner
        # which only inserts 3 typical cases and must NOT delete the main
        # cases already imported in Step 7a.
        stale_deleted = 0
        pre_delete_case_names: Dict[str, str] = {}
        if skip_delete:
            logger.info("Skipping pre-import cleanup (skip_delete=True) for project '%s'",
                        project_display)
        elif mode == "upsert":
            logger.info(
                "Upsert mode for project '%s' — no blanket delete; %d incoming "
                "case(s) will keep existing Ids (stale cleanup runs AFTER upsert)",
                project_display, len(cases),
            )
        else:  # insert (and any legacy mode string): clean slate
            try:
                # P-Fix-SuiteCurationPreserve: snapshot old id -> name BEFORE
                # the hard-delete so suite memberships can be remapped onto
                # the re-inserted cases by name after the import.
                pre_delete_case_names = _capture_case_names(conn, project_id)
                deleted_count = delete_all_cases(conn, project_id)
                logger.info("Hard-deleted %d old cases for project '%s'",
                            deleted_count, project_display)
            except Exception as e:
                logger.error("Failed to hard-delete old cases for project '%s': %s — "
                             "aborting import to avoid conflicts", project_display, e)
                return [ImportResult(
                    case_name=f"<ALL {len(cases)} cases>",
                    action="error",
                    reason=f"Hard-delete failed: {type(e).__name__}: {e}",
                )]

        total = len(cases)
        for i, case in enumerate(cases, 1):
            case_name = case.get("case_name", f"<unknown #{i}>")
            try:
                case_module = case.get("module", "") or case.get("page_name", "") or ""
                case_library_id = module_library_map.get(
                    case_module, module_library_map.get("", library_id),
                )
                if mode == "upsert":
                    r = upsert_case(conn, case, project_id, library_id=case_library_id,
                                    account_id=account_id,
                                    precheck_map=precheck_map)
                else:  # insert
                    r = insert_case(conn, case, project_id, library_id=case_library_id,
                                    account_id=account_id,
                                    precheck_map=precheck_map)
                results.append(r)
                logger.info("[%d/%d] %s: %s (id=%s) %s",
                            i, total, r.case_name, r.action, r.case_id, r.reason)
            except Exception as e:
                # Single case failure: log error + continue (do NOT crash)
                logger.error("[%d/%d] FAILED to import '%s': %s", i, total, case_name, e)
                # SubTask 4.2: record detailed per-case failure error with
                # operation (insert/update) + sql_state for diagnosis.
                case_error_detail = _build_case_error_detail(
                    conn, project_id, case_name, mode, e,
                )
                results.append(ImportResult(
                    case_name=case_name,
                    action="error",
                    reason=f"{type(e).__name__}: {e}",
                    error_detail=case_error_detail,
                ))
            # Progress report every 100 cases
            if i % 100 == 0 and i < total:
                inserted = sum(1 for r in results if r.action == "inserted")
                updated = sum(1 for r in results if r.action == "updated")
                skipped = sum(1 for r in results if r.action == "skipped")
                errors = sum(1 for r in results if r.action == "error")
                logger.info("=== Progress: %d/%d (%.0f%%) | inserted=%d updated=%d skipped=%d errors=%d ===",
                            i, total, i * 100.0 / total, inserted, updated, skipped, errors)

        inserted_count = sum(1 for r in results if r.action == "inserted")
        updated_count = sum(1 for r in results if r.action == "updated")
        logger.info(
            "Import complete for project '%s': %d inserted, %d updated",
            project_display, inserted_count, updated_count,
        )

        # P-Fix-UpsertKeepIds (2026-09-02): upsert mode — AFTER upserting,
        # hard-delete stale cases (in DB but not in the incoming batch) so
        # removed/renamed cases don't linger. Run history of kept cases is
        # untouched (their TestCaseIds still exist).
        if not skip_delete and mode == "upsert":
            try:
                keep_names = {
                    c.get("case_name", "") for c in cases if isinstance(c, dict)
                }
                # P-Fix-ProfileAwareStaleGuard (2026-09-12): a partial
                # generation profile (debug/standard) produces a SUBSET of the
                # full-profile families by design. Deleting DB cases that are
                # merely absent from this batch would destroy families this
                # run never generated (2026-09-12 DealForce: a reduced-set
                # verification rerun would have hard-deleted 36 LLM-enhanced
                # cases incl. the P56-P59 fault-injection family). Preserve
                # them and report; only a "full"-profile regeneration is
                # authoritative for retiring cases.
                if stale_cleanup_blocked_by_profile(generation_profile):
                    _preserved = _list_stale_case_names(
                        conn, project_id, keep_names,
                    )
                    logger.warning(
                        "[ProfileAwareStaleGuard] generation_profile=%r is a "
                        "partial profile — stale cleanup SKIPPED, %d DB "
                        "case(s) absent from this batch are PRESERVED "
                        "(sample: %s). Only a 'full'-profile regeneration "
                        "may retire stale cases.",
                        generation_profile, len(_preserved),
                        sorted(_preserved)[:5],
                    )
                    results.append(ImportResult(
                        case_name=f"<{len(_preserved)} would-be stale cases>",
                        action="skipped",
                        reason=(
                            "stale cleanup skipped — partial generation "
                            f"profile {generation_profile!r} "
                            "(P-Fix-ProfileAwareStaleGuard); run a "
                            "'full'-profile regeneration to retire stale cases"
                        ),
                    ))
                else:
                    stale_deleted = delete_stale_cases(conn, project_id, keep_names)
                    if stale_deleted:
                        results.append(ImportResult(
                            case_name=f"<{stale_deleted} stale cases>",
                            action="deleted",
                            reason="stale cases not in incoming batch (upsert mode)",
                        ))
                        logger.info(
                            "Upsert stale cleanup for project '%s': %d stale case(s) "
                            "hard-deleted (%d kept by name)",
                            project_display, stale_deleted, len(keep_names),
                        )
            except Exception as e:
                # Non-fatal: stale cases lingering is cosmetic; kept-case run
                # history is already preserved. Log loudly for manual cleanup.
                logger.error(
                    "Upsert stale cleanup FAILED for project '%s': %s — stale "
                    "cases may linger (non-fatal; run history of kept cases "
                    "is preserved)",
                    project_display, e,
                )

        # P-Fix-StaleRefs (2026-08-05): after hard-deleting old cases and
        # inserting new ones, Suite.TestCaseIds and RunHistory records may
        # reference OLD (deleted) TestCaseIds. This causes:
        #   - Batch run from Suite page → "TestCase not found"
        #   - AutoJob picks stale RunHistory → "TestCase not found" loop
        # P-Fix-SuiteCurationPreserve (2026-09-22): reconciliation is now
        # SURGICAL — alive suite members are preserved (upsert mode keeps
        # case Ids, so curated memberships stay valid), dead members are
        # name-remapped (replace flow, via pre_delete_case_names) or
        # dropped, and newly imported cases are NOT auto-added to suites.
        # The previous blanket "every suite = every case" overwrite
        # destroyed hand-curated suite assignments.
        if not skip_delete and (inserted_count > 0 or stale_deleted > 0):
            try:
                rec = reconcile_suite_and_runhistory(
                    conn, project_id,
                    pre_delete_case_names=pre_delete_case_names,
                )
                logger.info(
                    "Post-import reconciliation: %d new cases, %d suites updated, "
                    "%d stale RunHistory invalidated",
                    rec["new_case_count"], rec["suites_updated"],
                    rec["runhistory_invalidated"],
                )
            except Exception as e:
                # Non-fatal: reconciliation failure should NOT crash the import
                # (cases are already inserted). But log loudly so operator can
                # manually fix Suite.TestCaseIds / RunHistory.
                logger.error(
                    "Post-import reconciliation FAILED for project '%s': %s — "
                    "Suite.TestCaseIds and RunHistory may still reference OLD "
                    "TestCaseIds. Manual fix required.",
                    project_display, e,
                )

            # Clean stale/orphan capability records that accumulate across
            # reruns without automatic cleanup. Both CapabilityLearned (stale
            # selectors, Confidence<0.3) and CapabilityGap (open gaps from
            # previous runs) are project-scoped tables with no TestCaseId FK,
            # so they never get cleaned when TestCase records are hard-deleted.
            # Only runs when skip_delete=False (same guard as reconcile) and
            # project_name is provided (non-None). Non-fatal on error.
            if project_name:
                try:
                    cleaned = clean_stale_capabilities(conn, project_name)
                    if cleaned["stale_learned_deleted"] or cleaned["open_gaps_deleted"]:
                        logger.info(
                            "Post-import capability cleanup for project '%s': "
                            "%d stale CapabilityLearned + %d open CapabilityGap deleted",
                            project_name,
                            cleaned["stale_learned_deleted"],
                            cleaned["open_gaps_deleted"],
                        )
                except Exception as e:
                    logger.error(
                        "Post-import capability cleanup FAILED for project '%s': "
                        "%s (non-fatal — stale records will accumulate but won't "
                        "affect correctness)",
                        project_name, e,
                    )
    finally:
        # Task 5: Query DB count + record db_comparison (best-effort,
        # non-blocking). Runs on every exit path (success, per-case errors,
        # hard-delete failure, delete mode) so the report always reflects
        # the actual DB state after the importer finished.
        _record_db_comparison_safe(conn, project_id, len(cases), results, expected_to_db)
        conn.close()
    return results


def save_import_report(
    results: List[ImportResult],
    output_path: Path,
    project_name: str,
    mode: str,
) -> None:
    """Save import report to JSON.

    Per Task 4: ``summary.errors`` is a LIST of detailed error dicts (not a
    count) carrying the diagnostic context from SubTask 4.1/4.2. Per SubTask
    4.4, an audit invariant ``inserted + updated + skipped + len(errors) ==
    total`` is checked; when violated, a ``warnings`` array is added to the
    report so the operator can investigate the discrepancy.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    inserted = sum(1 for r in results if r.action == "inserted")
    updated = sum(1 for r in results if r.action == "updated")
    skipped = sum(1 for r in results if r.action == "skipped")
    # SubTask 4.3: errors is a list of detailed error dicts (SubTask 4.1/4.2).
    errors_list: List[Dict[str, Any]] = []
    for r in results:
        if r.action != "error":
            continue
        if r.error_detail:
            errors_list.append(r.error_detail)
        else:
            # Fallback for errors without a detailed dict (e.g. "Missing
            # case_name" returned directly by insert_case/upsert_case).
            errors_list.append({
                "case_name": r.case_name,
                "case_id": r.case_id,
                "error": r.reason,
            })
    total = len(results)
    # SubTask 4.4: audit invariant — inserted + updated + skipped + len(errors)
    # must equal total; otherwise add a warning to the report.
    warnings: List[str] = []
    accounted = inserted + updated + skipped + len(errors_list)
    if accounted != total:
        warnings.append(
            f"Audit invariant violated: inserted({inserted}) + updated({updated}) "
            f"+ skipped({skipped}) + errors({len(errors_list)}) = {accounted} "
            f"!= total({total})"
        )
    report: Dict[str, Any] = {
        "project": project_name,
        "mode": mode,
        "summary": {
            "total": total,
            "inserted": inserted,
            "updated": updated,
            "skipped": skipped,
            "errors": errors_list,
        },
        "results": [r.to_dict() for r in results],
    }
    if warnings:
        report["warnings"] = warnings
        logger.warning("Import report audit warnings: %s", warnings)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Import report saved to %s", output_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="W6: Case importer")
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument(
        "--mode",
        choices=["insert", "upsert", "delete", "incremental"],
        default="insert",
        help="insert=hard-delete then insert, upsert=hard-delete then insert, "
             "delete=hard-delete all, incremental=preserve existing + only "
             "regenerate affected_case_ids (requires --change-impact-report)",
    )
    parser.add_argument(
        "--cases",
        default=None,
        help="Path to cases JSON file. Default: <output_dir>/cases_master.json "
             "(merged + deduped cases from both generators). Use "
             "generated_cases_v2.json to import only the D1 source cases.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output report path (default: <output_dir>/case_import_report.json)",
    )
    parser.add_argument(
        "--conn-str",
        default=DEFAULT_CONN_STR,
        help="SQL Server connection string",
    )
    parser.add_argument(
        "--library-id",
        type=int,
        default=None,
        help="Library ID to assign to imported cases. When omitted, "
             "auto-detects the project's 'ALL Test Cases' library. Pass 0 "
             "to keep legacy LibraryId=0 behavior.",
    )
    parser.add_argument(
        "--account-id",
        type=int,
        default=None,
        help="AgentAccountSecret.Id to link for credential lookup at "
             "execution time. When omitted, auto-detects the first "
             "non-placeholder IsDefault=True account (preferentially "
             "ai_test@centific.com). Pass 0 to keep legacy AccountId=0 "
             "behavior (NOT recommended — triggers CredentialValidator "
             "failures when AutoJob falls back to a placeholder account).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print actions without executing DB writes",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass supervision gate check (NOT RECOMMENDED — imports cases "
             "that failed quality checks)",
    )
    parser.add_argument(
        "--skip-audit-failed",
        action="store_true",
        default=True,
        help="Skip cases that failed case_semantic_audit.json or dry_run_report.json "
             "(default: True). Use --no-skip-audit-failed to import all cases.",
    )
    parser.add_argument(
        "--change-impact-report",
        default=None,
        help="Path to change_impact_report.json (required for --mode incremental). "
             "Default: <output_dir>/change_impact_report.json",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    if args.mode == "delete":
        if args.dry_run:
            print(f"[DRY-RUN] Would delete all cases for ProjectId={config.project_id}")
            return
        results = import_cases([], config.project_id, "delete", args.conn_str)
    else:
        cases_path = Path(args.cases) if args.cases else config.output_dir / "cases_master.json"
        if not cases_path.exists():
            raise FileNotFoundError(f"Cases file not found: {cases_path}")

        # Check supervision_report.json before importing. If supervision
        # BLOCKED delivery, refuse to import — the cases failed quality
        # checks and must not reach the library (spec §13.5).
        supervision_path = config.output_dir / "supervision_report.json"
        if supervision_path.exists() and not args.force:
            try:
                sup_data = json.loads(supervision_path.read_text(encoding="utf-8"))
                if sup_data.get("blocked", False):
                    failed_checks = [
                        c.get("check_name", f"Check {c.get('check_id')}")
                        for c in sup_data.get("checks", [])
                        if not c.get("passed", True)
                    ]
                    print(f"[BLOCKED] Supervision gate BLOCKED delivery — "
                          f"failed checks: {failed_checks}")
                    print(f"  Cases file: {cases_path}")
                    print(f"  Supervision report: {supervision_path}")
                    print(f"  Use --force to import anyway (NOT RECOMMENDED).")
                    return
                else:
                    print(f"[OK] Supervision gate passed — proceeding with import.")
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Failed to read supervision report %s: %s — "
                               "proceeding without gate check", supervision_path, exc)
        elif not supervision_path.exists():
            logger.warning("supervision_report.json not found at %s — "
                           "importing WITHOUT supervision gate check", supervision_path)

        cases_data = json.loads(cases_path.read_text(encoding="utf-8"))
        cases = cases_data.get("cases", [])

        # Quality gate: skip cases that failed audit (spec §13.8)
        if args.skip_audit_failed:
            failed_names: set = set()
            # Report 1: case_semantic_audit.json
            audit_path = config.output_dir / "case_semantic_audit.json"
            if audit_path.exists():
                audit_report = json.loads(audit_path.read_text(encoding="utf-8"))
                for a in audit_report.get("case_audits", []):
                    if not a.get("passed", False):
                        failed_names.add(a.get("case_name", ""))
                logger.info("case_semantic_audit.json: %d cases failed (will be skipped)",
                            len(failed_names))
            # Report 2: dry_run_report.json
            dry_run_path = config.output_dir / "dry_run_report.json"
            if dry_run_path.exists():
                dry_run_report = json.loads(dry_run_path.read_text(encoding="utf-8"))
                pre_count = len(failed_names)
                for case_result in dry_run_report.get("case_results", []):
                    if not case_result.get("passed", False):
                        failed_names.add(case_result.get("case_name", ""))
                logger.info("dry_run_report.json: %d additional cases failed",
                            len(failed_names) - pre_count)
            if failed_names:
                cases = [c for c in cases if c.get("case_name", "") not in failed_names]
                logger.info("Quality gate: %d cases passed (will import), %d skipped (failed audit)",
                            len(cases), len(failed_names))
                # Save skipped cases for review
                skipped_path = config.output_dir / "failed_cases_pending_review.json"
                skipped_path.write_text(
                    json.dumps({
                        "total_skipped": len(failed_names),
                        "skipped_case_names": sorted(failed_names),
                    }, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )

        if args.dry_run:
            print(f"[DRY-RUN] Would {args.mode} {len(cases)} cases for ProjectId={config.project_id}")
            for c in cases:
                print(f"  - {c.get('case_name', '')}")
            return

        # Load change_impact_report for incremental mode (spec §10)
        change_impact_report: Optional[Dict[str, Any]] = None
        if args.mode == "incremental":
            cir_path = (
                Path(args.change_impact_report)
                if args.change_impact_report
                else config.output_dir / "change_impact_report.json"
            )
            if cir_path.exists():
                change_impact_report = json.loads(cir_path.read_text(encoding="utf-8"))
                logger.info(
                    "Loaded change_impact_report from %s — affected_case_ids: %d",
                    cir_path, len(change_impact_report.get("affected_case_ids", [])),
                )
            else:
                logger.warning(
                    "Incremental mode but change_impact_report not found at %s — "
                    "will upsert all cases without deleting any (no-op delete)",
                    cir_path,
                )

        results = import_cases(
            cases, config.project_id, args.mode, args.conn_str,
            library_id=args.library_id,
            account_id=args.account_id,
            project_name=config.project_name,
            change_impact_report=change_impact_report,
            report_dir=config.output_dir,
        )

    output_path = (
        Path(args.output) if args.output
        else config.output_dir / "case_import_report.json"
    )
    save_import_report(results, output_path, config.project_name, args.mode)

    # Print summary
    print(f"\n=== Case Import for {config.project_name} (mode={args.mode}) ===")
    for r in results:
        print(f"  {r.action:10s} | id={r.case_id:20s} | {r.case_name} {r.reason}")
    print(f"\n  Output: {output_path}")


if __name__ == "__main__":
    main()
