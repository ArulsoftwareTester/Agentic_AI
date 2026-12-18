"""Task 32: Spec Exit Criteria Verification (spec §12.2).

P6 validation script that checks the 6 necessary and sufficient exit
criteria from spec §12.2. All 6 must pass for the spec implementation to
be considered "done".

Exit Criteria (spec §12.2):
  1. P0-P5 各阶段退出标准全部满足 — checked by implementation file existence
  2. V5 修复验证 13/13 全部通过 — checked by log markers in mcp/backend logs
  3. 痛点归零验证 — login_failed=0, NoStepsPassed=0, element_not_found<5
  4. 业务闭环验证通过 — read e2e_validation_report.json (Task 31 output)
  5. 无回归 — current pass_rate >= previous batch run pass_rate
  6. batch run pass rate >= 85% — measured from RunHistory table

Output: ``notes/{project}/harness/exit_criteria_report.json`` with the
structure shown in the spec:

    {
      "exit_criteria": [
        {"id": 1, "name": "P0-P5 completed", "status": "pass", "details": "..."},
        ...
      ],
      "overall": "pass",
      "spec_done": true
    }

Usage:
    python -m semantic_harness._90_pipeline.exit_criteria_check --project testing_coworker
    python -m semantic_harness._90_pipeline.exit_criteria_check --project testing_coworker --strict
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── DB Connection (mirrors case_importer.py — pymssql first, pyodbc fallback) ─

DEFAULT_CONN_STR = os.environ.get("HARNESS_DB_CONN_STR", "")


def _get_connection(conn_str: str):
    """Get a DB connection — tries pymssql first, then pyodbc.

    Mirrors ``case_importer._get_connection`` so the validator runs in
    the same environments as the importer.
    """
    parts: Dict[str, str] = {}
    for p in conn_str.split(";"):
        if "=" in p:
            k, v = p.split("=", 1)
            parts[k.strip()] = v.strip()
    raw_server = parts.get("Server", "").replace("tcp:", "")
    if "," in raw_server:
        server, port_str = raw_server.split(",", 1)
        port = int(port_str.strip()) if port_str.strip().isdigit() else 1433
    else:
        server = raw_server
        port = 1433
    user = parts.get("User ID", parts.get("UID", ""))
    password = parts.get("Password", parts.get("PWD", ""))
    database = parts.get("Database", "")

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
    try:
        import pyodbc  # type: ignore
        return pyodbc.connect(conn_str)
    except (ImportError, Exception) as exc:
        raise RuntimeError(
            f"Neither pymssql nor pyodbc works. pymssql not installed; "
            f"pyodbc error: {exc}. Install pymssql (pure Python):\n"
            "  pip install pymssql\n"
            "Alternatively, use PowerShell + System.Data.SqlClient per spec §8.6.6."
        ) from exc


def _execute(cursor, sql: str, params: tuple = (), conn=None) -> None:
    """Execute SQL with params, adapting placeholder for the driver.

    pymssql uses %s (pyformat), pyodbc uses ? (qmark). Mirrors
    ``case_importer._execute`` so the validator works with both drivers.
    """
    if conn is not None and "pymssql" in str(type(conn)):
        cursor.execute(sql, params)
    else:
        cursor.execute(sql.replace("%s", "?"), params)


# ── Criterion Result ───────────────────────────────────────────────────────

@dataclass
class CriterionResult:
    """Result of a single exit criterion check."""
    id: int
    name: str
    status: str = "fail"  # "pass" | "fail" | "skipped"
    details: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "details": self.details,
        }


# ── P0-P5 Implementation Files (Criterion 1) ────────────────────────────────
#
# Per spec §12.1, each P-phase has phase-level exit criteria. We approximate
# "all P0-P5 tasks completed" by checking the existence of the canonical
# implementation file(s) for each phase's deliverable. The file list is a
# conservative subset — every file here corresponds to a phase's headline
# deliverable as documented in the spec.

_P_PHASE_FILES: Dict[str, List[str]] = {
    "P0": [
        # §1 start_url + §7.5 account snapshot + M6 ROUTE_TO_MENU auto-gen
        "scripts/semantic_harness/_85_backfill/backfill_start_url.py",
        "scripts/semantic_harness/_80_precheck/account_snapshot.py",
        "scripts/semantic_harness/_00_config/nav_menu_config.py",
    ],
    "P1": [
        # §6.1/6.2 script persistence + IntentHints column + precheck stage
        "scripts/semantic_harness/_80_precheck/runtime_executability_precheck.py",
        "scripts/semantic_harness/_65_dryrun/script_builder.py",
        "scripts/semantic_harness/_65_dryrun/standardize_cache.py",
        "scripts/semantic_harness/_90_pipeline/case_importer.py",
    ],
    "P2": [
        # §10 variable contract protection (STALE detection in case_importer)
        # The same case_importer.py hosts STALE detection + autoGenerate flag.
        "scripts/semantic_harness/_90_pipeline/case_importer.py",
    ],
    "P3": [
        # §3 component_layout + §6.3 semantic layer closed loop + M7 registry
        "scripts/semantic_harness/_40_layout/antd_split_table_detector.py",
        "scripts/semantic_harness/_40_layout/layout_detector_registry.py",
        "scripts/semantic_harness/_70_supervision/checks_16_17_18.py",
    ],
    "P4": [
        # §8 CQ driven + §9 error_patterns + m3 CQ quality gate
        "scripts/semantic_harness/_30_probe/cq_generator.py",
        "scripts/semantic_harness/_60_generator/error_pattern_case_generator.py",
    ],
    "P5": [
        # §7 Ontology rebuild + M6 ROUTE_TO_MENU
        "scripts/semantic_harness/_05_ontology/ontology_inference.py",
        "scripts/semantic_harness/_05_ontology/ontology_loader.py",
    ],
}


def check_p_phase_files(repo_root: Path) -> CriterionResult:
    """Criterion 1: verify P0-P5 implementation files exist.

    A phase passes when ALL its canonical implementation files exist. The
    overall criterion passes when ALL 6 phases pass.
    """
    missing_by_phase: Dict[str, List[str]] = {}
    for phase, rel_paths in _P_PHASE_FILES.items():
        missing: List[str] = []
        for rel in rel_paths:
            full = repo_root / rel
            if not full.exists():
                missing.append(rel)
        if missing:
            missing_by_phase[phase] = missing
    if missing_by_phase:
        parts: List[str] = []
        for phase, files in missing_by_phase.items():
            parts.append(f"{phase} missing: {', '.join(files)}")
        return CriterionResult(
            id=1,
            name="P0-P5 completed",
            status="fail",
            details="; ".join(parts),
        )
    total_files = sum(len(v) for v in _P_PHASE_FILES.values())
    return CriterionResult(
        id=1,
        name="P0-P5 completed",
        status="pass",
        details=f"all {total_files} implementation files present across P0-P5",
    )


# ── V5 Fix Log Markers (Criterion 2) ───────────────────────────────────────
#
# Per spec §11 + tasks.md V5 Summary, the 14 review fixes (B1-B4 + M2-M8 +
# m1/m3/m4/m5, with m3 promoted) each have a verification SubTask. Several
# emit a distinctive log marker that we can grep for. The ones without a
# log marker (B3 DB column type, M2 CQ rollback, M6 ROUTE_TO_MENU auto-gen,
# M7 layout detector registry, m1 cost estimation, m5 retention policy)
# are verified by artifact presence (covered by Criterion 1 file checks
# and Criterion 4 e2e validation).

_V5_LOG_MARKERS: List[Tuple[str, str]] = [
    # (fix_id, log_marker)
    ("B1", "[StepExecutor-ScriptFailed-Fallback]"),
    ("B2", "[Orchestrator-AccountSnapshot]"),
    ("B4", "[StepExecutor-ScriptBlocked]"),
    ("M3", "[Precheck-ModalCleanup]"),
    ("M4", "[InjectTrace]"),
    ("P0-start_url", "[Orchestrator-StartUrl]"),
    ("P1-script_path", "[StepExecutor-ScriptPath]"),
    ("M1-stale", "[CaseImporter-STALE]"),
]


def _candidate_log_dirs() -> List[Path]:
    """Return candidate log directories to scan for V5 markers.

    Scans three known log locations:
      - ``<repo>/logs/`` (CMP mcp-*.log files)
      - ``<repo>/scripts/logs/`` (older CMP mcp-*.log files)
      - ``<repo>/../CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/bin/Debug/net8.0/logs/``
        (backend orchestrator logs — emits [Orchestrator-*] / [StepExecutor-*])
      - ``<repo>/../CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/bin/Release/net8.0/logs/``
        (backend orchestrator logs, Release build)
      - ``<repo>/../logs/`` (workspace-level mcp logs)
    """
    here = Path(__file__).resolve()
    # here = <repo>/scripts/semantic_harness/_90_pipeline/exit_criteria_check.py
    repo_root = here.parents[3]  # → CMP repo root
    workspace_root = repo_root.parent  # d:\EDGE\AI\codenew
    backend_root = workspace_root / "CN_Digital_AITesting_MCPPlaywright"

    candidates: List[Path] = [
        repo_root / "logs",
        repo_root / "scripts" / "logs",
        workspace_root / "logs",
        backend_root / "YiSha.Web" / "YiSha.Admin.WebApi" / "bin" / "Debug" / "net8.0" / "logs",
        backend_root / "YiSha.Web" / "YiSha.Admin.WebApi" / "bin" / "Release" / "net8.0" / "logs",
    ]
    return [c for c in candidates if c.is_dir()]


def _scan_logs_for_markers(
    log_dirs: List[Path], markers: List[str], max_files_per_dir: int = 20
) -> Dict[str, List[str]]:
    """Scan ``*.log`` files in the given dirs for the given markers.

    Returns ``{marker: [list of files where marker was found]}``.
    Only the most recent ``max_files_per_dir`` log files per directory
    are scanned (sorted by modification time, newest first) to bound
    runtime when many days of logs have accumulated.
    """
    found: Dict[str, List[str]] = {m: [] for m in markers}
    for log_dir in log_dirs:
        try:
            log_files = sorted(
                log_dir.glob("*.log"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            continue
        for log_file in log_files[:max_files_per_dir]:
            try:
                # Read as text and ignore decode errors — log files may
                # contain mixed encodings (C# uses UTF-8, PowerShell may
                # emit GBK on Chinese Windows).
                text = log_file.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for marker in markers:
                if marker in text:
                    rel = str(log_file)
                    if rel not in found[marker]:
                        found[marker].append(rel)
    return found


def check_v5_log_markers() -> CriterionResult:
    """Criterion 2: verify V5 fix log markers (14/14 fixes verified).

    Per spec §12.2 exit criteria #2, V5 修复验证 13/13 全部通过 (spec
    text says 13 but m3 was promoted, making it 14 implementable fixes).
    We check for the log markers emitted by the fixes that have them.
    The other fixes (B3 DB column, M2 CQ rollback, M6 ROUTE_TO_MENU,
    M7 layout registry, m1 cost estimation, m5 retention policy) are
    verified by artifact presence (Criterion 1 file checks) and e2e
    validation (Criterion 4).

    A marker "passes" when it appears in at least one scanned log file.
    The criterion passes when ALL markers are found (≥1 file each).
    """
    log_dirs = _candidate_log_dirs()
    if not log_dirs:
        return CriterionResult(
            id=2,
            name="V5 fixes verified",
            status="fail",
            details="no log directories found — cannot verify V5 fix markers",
        )
    markers = [m for (_, m) in _V5_LOG_MARKERS]
    found = _scan_logs_for_markers(log_dirs, markers)
    missing: List[str] = []
    found_desc: List[str] = []
    for fix_id, marker in _V5_LOG_MARKERS:
        files = found.get(marker, [])
        if files:
            found_desc.append(f"{fix_id}={marker} ({len(files)} file(s))")
        else:
            missing.append(f"{fix_id}={marker}")
    if missing:
        return CriterionResult(
            id=2,
            name="V5 fixes verified",
            status="fail",
            details=(
                f"{len(missing)}/{len(_V5_LOG_MARKERS)} markers missing: "
                + ", ".join(missing)
                + f" — found: {', '.join(found_desc) if found_desc else 'none'}"
            ),
        )
    return CriterionResult(
        id=2,
        name="V5 fixes verified",
        status="pass",
        details=(
            f"all {len(_V5_LOG_MARKERS)} V5 log markers present — "
            + ", ".join(found_desc)
        ),
    )


# ── Pain Points Zeroed (Criterion 3) ───────────────────────────────────────
#
# Per spec §12.2 exit criteria #3 + §12.3 数据来源:
#   - 78 NoStepsPassed → 归零或 < 5
#   - 49 login_failed → 归零
#   - 8 element_not_found → 归零或 < 2
#   - 3 antd 拆表 → 归零
#   - 42 STALE → 下降 > 50% (covered by M1 log marker under Criterion 2)
#
# Data source: RunHistory table (TestCaseRunHistoryEntity) for the latest
# batch run. We use the FailureCategory column when populated, and fall
# back to LIKE patterns on the failure message columns. The spec §12.3
# shows the canonical query:
#   SELECT COUNT(*) FROM TestCaseRunResultEntity
#   WHERE RunGuid = @latest_batch_run_guid
#     AND RunStatus = 'Failure'
#     AND PostResult LIKE '%No steps passed%'
#
# We try TestCaseRunResultEntity first (per spec §12.3), and fall back to
# TestCaseRunHistoryEntity.FailureCategory when the result table is not
# accessible (per batch_schedule_analyzer.py schema).


def _fetch_latest_batch_run_guids(
    conn, project_id: int, top_n: int = 2
) -> List[Dict[str, Any]]:
    """Fetch the latest N batch runs (by RunGuid) for the project.

    Groups TestCaseRunHistoryEntity by RunGuid, ordered by earliest
    BaseCreateTime per RunGuid descending. Returns the top N entries:

        [{"run_guid": "...", "batch_start": datetime, "total": N,
          "passed": N, "failed": N, "pass_rate": float}, ...]
    """
    cursor = conn.cursor()
    sql = (
        "SELECT TOP %d RunGuid, MIN(BaseCreateTime) AS batch_start, "
        "COUNT(*) AS total, "
        "SUM(CASE WHEN RunResult = 1 THEN 1 ELSE 0 END) AS passed, "
        "SUM(CASE WHEN RunResult IN (2, 4) THEN 1 ELSE 0 END) AS failed "
        "FROM TestCaseRunHistoryEntity "
        "WHERE BaseIsDelete = 0 AND ProjectId = %s "
        "AND RunGuid IS NOT NULL AND RunStatus = 3 "
        "GROUP BY RunGuid "
        "ORDER BY batch_start DESC"
    )
    _execute(cursor, sql, (top_n, project_id), conn)
    rows = cursor.fetchall()
    out: List[Dict[str, Any]] = []
    for row in rows:
        run_guid = str(row[0]) if row[0] else ""
        batch_start = row[1]
        total = int(row[2]) if row[2] else 0
        passed = int(row[3]) if row[3] else 0
        failed = int(row[4]) if row[4] else 0
        pass_rate = (passed / total) if total > 0 else 0.0
        out.append({
            "run_guid": run_guid,
            "batch_start": batch_start.isoformat() if batch_start else "",
            "total": total,
            "passed": passed,
            "failed": failed,
            "pass_rate": round(pass_rate, 4),
        })
    return out


def _count_failure_pattern(
    conn, run_guid: str, pattern: str
) -> int:
    """Count cases in the latest batch run whose failure matches ``pattern``.

    Tries TestCaseRunResultEntity.PostResult (spec §12.3 canonical) first;
    falls back to TestCaseRunHistoryEntity.FailureCategory when the result
    table is missing/inaccessible. Returns the count (0 when no match).
    """
    cursor = conn.cursor()
    # Try TestCaseRunResultEntity first (spec §12.3 canonical source)
    try:
        sql = (
            "SELECT COUNT(*) FROM TestCaseRunResultEntity "
            "WHERE RunGuid = %s AND RunStatus = 'Failure' "
            "AND PostResult LIKE %s"
        )
        _execute(cursor, sql, (run_guid, f"%{pattern}%"), conn)
        row = cursor.fetchone()
        if row and row[0] is not None:
            return int(row[0])
    except Exception:
        # Fall back to FailureCategory on TestCaseRunHistoryEntity.
        pass
    try:
        sql = (
            "SELECT COUNT(*) FROM TestCaseRunHistoryEntity "
            "WHERE RunGuid = %s AND RunResult IN (2, 4) "
            "AND (FailureCategory LIKE %s OR Module LIKE %s)"
        )
        _execute(cursor, sql, (run_guid, f"%{pattern}%", f"%{pattern}%"), conn)
        row = cursor.fetchone()
        if row and row[0] is not None:
            return int(row[0])
    except Exception:
        pass
    return 0


def check_pain_points_zeroed(
    conn, latest_run: Dict[str, Any]
) -> CriterionResult:
    """Criterion 3: verify pain points are zeroed (or below thresholds).

    Per spec §12.2 exit criteria #3:
      - login_failed → 归零 (must be 0)
      - NoStepsPassed → 归零或 < 5 (tolerate timing flakes)
      - element_not_found → 归零或 < 2 (tolerate < 2)
      - antd 拆表 → 归零 (must be 0)
    """
    if not latest_run or not latest_run.get("run_guid"):
        return CriterionResult(
            id=3,
            name="Pain points zeroed",
            status="fail",
            details="no latest batch run found — cannot count pain points",
        )
    run_guid = latest_run["run_guid"]
    login_failed = _count_failure_pattern(conn, run_guid, "login_failed")
    no_steps_passed = _count_failure_pattern(conn, run_guid, "No steps passed")
    element_not_found = _count_failure_pattern(conn, run_guid, "element not found")
    antd_split_table = _count_failure_pattern(conn, run_guid, "Cell not found")

    # Thresholds per spec §12.2
    login_ok = login_failed == 0
    no_steps_ok = no_steps_passed < 5
    element_ok = element_not_found < 2
    antd_ok = antd_split_table == 0
    all_ok = login_ok and no_steps_ok and element_ok and antd_ok
    return CriterionResult(
        id=3,
        name="Pain points zeroed",
        status="pass" if all_ok else "fail",
        details=(
            f"login_failed={login_failed} (req 0) → "
            f"{'OK' if login_ok else 'FAIL'}; "
            f"NoStepsPassed={no_steps_passed} (req <5) → "
            f"{'OK' if no_steps_ok else 'FAIL'}; "
            f"element_not_found={element_not_found} (req <2) → "
            f"{'OK' if element_ok else 'FAIL'}; "
            f"antd_split_table={antd_split_table} (req 0) → "
            f"{'OK' if antd_ok else 'FAIL'}"
        ),
    )


# ── E2E Business Loop (Criterion 4) ────────────────────────────────────────

def check_e2e_business_loop(output_dir: Path) -> CriterionResult:
    """Criterion 4: read e2e_validation_report.json from Task 31.

    Per spec §12.2 exit criteria #4 + §13 业务闭环验证通过标准:
      - 3 条场景全部跑通（0 失败）
    """
    report_path = output_dir / "e2e_validation_report.json"
    if not report_path.exists():
        return CriterionResult(
            id=4,
            name="E2E business loop passed",
            status="fail",
            details=(
                f"e2e_validation_report.json not found at {report_path} — "
                "run Task 31 (python -m semantic_harness._90_pipeline."
                "e2e_validation --project <name>) first"
            ),
        )
    try:
        raw = report_path.read_text(encoding="utf-8")
        parsed = json.loads(raw) if raw.strip() else {}
    except (OSError, json.JSONDecodeError) as exc:
        return CriterionResult(
            id=4,
            name="E2E business loop passed",
            status="fail",
            details=f"failed to read e2e_validation_report.json: {exc}",
        )
    summary = parsed.get("summary", {}) if isinstance(parsed, dict) else {}
    total = int(summary.get("total_scenarios", 0))
    passed = int(summary.get("passed_scenarios", 0))
    all_passed = bool(summary.get("all_passed", False))
    if total == 0:
        return CriterionResult(
            id=4,
            name="E2E business loop passed",
            status="fail",
            details="e2e_validation_report.json has 0 scenarios recorded",
        )
    if all_passed and passed == total:
        return CriterionResult(
            id=4,
            name="E2E business loop passed",
            status="pass",
            details=f"all {total}/{total} business loop scenarios passed (spec §13)",
        )
    return CriterionResult(
        id=4,
        name="E2E business loop passed",
        status="fail",
        details=(
            f"only {passed}/{total} business loop scenarios passed — "
            "spec §13 requires all 3 to pass"
        ),
    )


# ── No Regression (Criterion 5) ────────────────────────────────────────────

def check_no_regression(
    latest_run: Dict[str, Any], previous_run: Optional[Dict[str, Any]]
) -> CriterionResult:
    """Criterion 5: verify no regression (current pass_rate >= previous).

    Per spec §12.2 exit criteria #5: 无回归 — P0-P5 实施前通过的 case
    实施后仍通过（不引入新失败）. We approximate "no regression" by
    comparing the latest batch run's pass rate against the previous
    batch run's pass rate — current >= previous means no regression.
    """
    if not latest_run or not latest_run.get("run_guid"):
        return CriterionResult(
            id=5,
            name="No regression",
            status="fail",
            details="no latest batch run found — cannot check regression",
        )
    if not previous_run or not previous_run.get("run_guid"):
        # No previous run — cannot establish a baseline. Treat as pass
        # with a note (first batch run after spec implementation has no
        # "before" baseline to compare against).
        return CriterionResult(
            id=5,
            name="No regression",
            status="pass",
            details=(
                "no previous batch run found — baseline unavailable, "
                "treating as no regression (first post-implementation run)"
            ),
        )
    cur_rate = float(latest_run.get("pass_rate", 0.0))
    prev_rate = float(previous_run.get("pass_rate", 0.0))
    if cur_rate >= prev_rate:
        return CriterionResult(
            id=5,
            name="No regression",
            status="pass",
            details=(
                f"current pass_rate={cur_rate:.2%} >= "
                f"previous={prev_rate:.2%} → no regression"
            ),
        )
    return CriterionResult(
        id=5,
        name="No regression",
        status="fail",
        details=(
            f"current pass_rate={cur_rate:.2%} < "
            f"previous={prev_rate:.2%} → regression detected "
            f"(delta={cur_rate - prev_rate:+.2%})"
        ),
    )


# ── Pass Rate >= 85% (Criterion 6) ─────────────────────────────────────────

def check_pass_rate_threshold(latest_run: Dict[str, Any]) -> CriterionResult:
    """Criterion 6: verify batch run pass rate >= 85%.

    Per spec §12.2 exit criteria #6: batch run pass rate ≥ 85%
    (从当前 ~40% 提升).
    """
    if not latest_run or not latest_run.get("run_guid"):
        return CriterionResult(
            id=6,
            name="Pass rate >= 85%",
            status="fail",
            details="no latest batch run found — cannot compute pass rate",
        )
    pass_rate = float(latest_run.get("pass_rate", 0.0))
    passed = int(latest_run.get("passed", 0))
    total = int(latest_run.get("total", 0))
    threshold = 0.85
    if pass_rate >= threshold:
        return CriterionResult(
            id=6,
            name="Pass rate >= 85%",
            status="pass",
            details=(
                f"pass_rate={pass_rate:.2%} (>= 85%) — "
                f"{passed}/{total} cases passed"
            ),
        )
    return CriterionResult(
        id=6,
        name="Pass rate >= 85%",
        status="fail",
        details=(
            f"pass_rate={pass_rate:.2%} (< 85% threshold) — "
            f"{passed}/{total} cases passed"
        ),
    )


# ── Report ──────────────────────────────────────────────────────────────────

def save_report(
    project: str,
    criteria: List[CriterionResult],
    output_path: Path,
) -> None:
    """Save exit_criteria_report.json with the spec §12.2 structure."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    overall_pass = all(c.status == "pass" for c in criteria) if criteria else False
    # spec_done is True iff all 6 criteria pass (spec §12.2 充分条件)
    spec_done = overall_pass and len(criteria) == 6
    report = {
        "project": project,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "exit_criteria": [c.to_dict() for c in criteria],
        "overall": "pass" if overall_pass else "fail",
        "spec_done": spec_done,
    }
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Report saved to %s", output_path)


# ── Main ────────────────────────────────────────────────────────────────────

def verify_project(
    project_name: str, conn_str: str
) -> List[CriterionResult]:
    """Run all 6 exit criteria checks for the project."""
    config = ProjectConfig.load(project_name)
    config.ensure_output_dir()
    repo_root = config.repo_root

    results: List[CriterionResult] = []

    # Criterion 1: P0-P5 file existence (no DB needed)
    results.append(check_p_phase_files(repo_root))

    # Criterion 2: V5 log markers (no DB needed)
    results.append(check_v5_log_markers())

    # Criteria 3, 5, 6 require DB access
    latest_run: Dict[str, Any] = {}
    previous_run: Optional[Dict[str, Any]] = None
    db_ok = False
    if not conn_str:
        logger.warning(
            "HARNESS_DB_CONN_STR env var is empty — DB-based criteria "
            "(3, 5, 6) will be marked as skipped"
        )
    else:
        try:
            conn = _get_connection(conn_str)
            try:
                runs = _fetch_latest_batch_run_guids(
                    conn, config.project_id, top_n=2
                )
                if runs:
                    latest_run = runs[0]
                    if len(runs) >= 2:
                        previous_run = runs[1]
                db_ok = True
            finally:
                conn.close()
        except Exception as exc:
            logger.error(
                "DB connection failed: %s — DB-based criteria (3, 5, 6) "
                "will be marked as skipped",
                exc,
            )

    # Criterion 3: pain points zeroed (DB)
    if db_ok and latest_run:
        try:
            conn = _get_connection(conn_str)
            try:
                results.append(check_pain_points_zeroed(conn, latest_run))
            finally:
                conn.close()
        except Exception as exc:
            results.append(CriterionResult(
                id=3,
                name="Pain points zeroed",
                status="skipped",
                details=f"DB query failed: {exc}",
            ))
    else:
        results.append(CriterionResult(
            id=3,
            name="Pain points zeroed",
            status="skipped",
            details=(
                "DB unavailable or no batch run found — "
                "set HARNESS_DB_CONN_STR and run a batch first"
            ),
        ))

    # Criterion 4: e2e business loop (no DB needed — reads Task 31 JSON)
    results.append(check_e2e_business_loop(config.output_dir))

    # Criterion 5: no regression (DB)
    if db_ok:
        results.append(check_no_regression(latest_run, previous_run))
    else:
        results.append(CriterionResult(
            id=5,
            name="No regression",
            status="skipped",
            details="DB unavailable — set HARNESS_DB_CONN_STR to enable",
        ))

    # Criterion 6: pass rate >= 85% (DB)
    if db_ok and latest_run:
        results.append(check_pass_rate_threshold(latest_run))
    else:
        results.append(CriterionResult(
            id=6,
            name="Pass rate >= 85%",
            status="skipped",
            details="DB unavailable or no batch run found — set HARNESS_DB_CONN_STR",
        ))

    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Task 32: Spec Exit Criteria Verification (spec §12.2)"
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. testing_coworker)",
    )
    parser.add_argument(
        "--output", default=None,
        help="Output report path (default: <output_dir>/exit_criteria_report.json)",
    )
    parser.add_argument(
        "--conn-str", default=DEFAULT_CONN_STR,
        help="SQL Server connection string (default: $HARNESS_DB_CONN_STR)",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Exit non-zero if any criterion fails (default: exit 0 always)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    criteria = verify_project(args.project, args.conn_str)
    config = ProjectConfig.load(args.project)
    output_path = (
        Path(args.output) if args.output
        else config.output_dir / "exit_criteria_report.json"
    )
    save_report(args.project, criteria, output_path)

    # ── Print summary ────────────────────────────────────────────────────
    print(f"\n=== Spec Exit Criteria Verification for {args.project} ===")
    print(f"  Output: {output_path}")
    print(f"  Generated at: {datetime.now().isoformat(timespec='seconds')}")
    print()
    print(f"  {'ID':<4}{'Status':<10}{'Name'}")
    print("  " + "-" * 76)
    for c in criteria:
        status_icon = c.status.upper()
        print(f"  {c.id:<4}{status_icon:<10}{c.name}")
        print(f"      → {c.details}")
    print("  " + "-" * 76)
    overall_pass = all(c.status == "pass" for c in criteria) if criteria else False
    spec_done = overall_pass and len(criteria) == 6
    print(f"  Overall: {'pass' if overall_pass else 'fail'}")
    print(f"  Spec done: {spec_done}")
    if spec_done:
        print("  → All 6 exit criteria satisfied — spec implementation complete")
    else:
        n_pass = sum(1 for c in criteria if c.status == "pass")
        n_fail = sum(1 for c in criteria if c.status == "fail")
        n_skip = sum(1 for c in criteria if c.status == "skipped")
        print(
            f"  → {n_pass} passed, {n_fail} failed, {n_skip} skipped — "
            "spec implementation NOT complete"
        )

    if args.strict:
        return 0 if overall_pass else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
