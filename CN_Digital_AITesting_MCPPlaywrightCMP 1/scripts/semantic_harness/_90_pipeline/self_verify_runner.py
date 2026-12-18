"""W5: Self-verification runner — run 4 typical cases via API before delivery.

Per spec §3.6 Phase 1 Exit Criteria:
  - Self-verification: 100% of typical cases (1 per template type) pass via API run
  - No generation bugs in self-verification runs

Per spec §5 Requirement: Self-Verification Before Delivery:
  - Pick 4 typical cases (1 per template type: form/page/modal/table)
  - Run via API (POST /TestCase/CreateTestCaseStandardRun)
  - If all pass → cases are imported to DB and delivered to user
  - If any fail → diagnose root cause, fix semantic layer (NOT the case),
    regenerate, re-verify
  - Do NOT deliver to user until all typical cases pass

Per spec §3.2:
  Step 7: Self-verification            (NEW — assistant runs typical cases)
  Step 8: Repeat 5-7 until typical cases pass

Usage:
    python -m semantic_harness._90_pipeline.self_verify_runner --project testing_coworker
    python -m semantic_harness._90_pipeline.self_verify_runner --project testing_coworker --keep-cases
"""
from __future__ import annotations

import argparse
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._90_pipeline.case_importer import (
    DEFAULT_CONN_STR,
    _execute,
    _get_connection,
    find_existing_case_id,
    generate_id,
    import_cases,
)
from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Data Models ──────────────────────────────────────────────────────────────

@dataclass
class CaseRunResult:
    """Per-case run result."""
    case_name: str
    case_id: str
    template_type: str
    run_guid: str = ""
    status: str = ""  # "pass" | "fail" | "timeout" | "error" | "skipped"
    failed_step: int = 0
    failure_message: str = ""
    duration_sec: float = 0.0

    @property
    def passed(self) -> bool:
        return self.status == "pass"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class VerifyReport:
    """Overall self-verification report."""
    project: str
    env_id: str
    started_at: str
    cases: List[CaseRunResult] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(c.passed for c in self.cases) if self.cases else False

    @property
    def pass_rate(self) -> str:
        if not self.cases:
            return "0/0"
        return f"{sum(1 for c in self.cases if c.passed)}/{len(self.cases)}"


# ── Case selection ───────────────────────────────────────────────────────────

def pick_typical_cases(cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pick 4 typical cases: 1 per template type (form/page/modal/table).

    Selection criteria (per template type):
      1. Prefer cases with fewer steps (faster to verify)
      2. Prefer cases with simple page_name (no subpages)

    Returns: list of 4 (or fewer if some template types are missing) cases.
    """
    by_type: Dict[str, List[Dict[str, Any]]] = {
        "form": [], "page": [], "modal": [], "table": [],
    }
    for c in cases:
        t = c.get("template_type", "")
        if t in by_type:
            by_type[t].append(c)

    picked: List[Dict[str, Any]] = []
    for template_type in ("form", "page", "modal", "table"):
        candidates = by_type.get(template_type, [])
        if not candidates:
            logger.warning("No cases of template_type=%s found", template_type)
            continue
        # Sort by step count (fewer first), then by case_name for stability
        candidates.sort(key=lambda c: (len(c.get("steps", [])), c.get("case_name", "")))
        picked.append(candidates[0])
        logger.info("Picked typical case for %s: %s (%d steps)",
                    template_type, candidates[0].get("case_name", ""),
                    len(candidates[0].get("steps", [])))
    return picked


# ── API client ───────────────────────────────────────────────────────────────

def _post_json(url: str, body: Dict[str, Any], timeout_sec: int = 30) -> Dict[str, Any]:
    """POST JSON and return parsed response. Raises on HTTP error."""
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body_text = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} from {url}: {body_text[:500]}") from e


def start_standard_run(api_base: str, case_id: str, env_id: str) -> Dict[str, Any]:
    """Call POST /TestCase/CreateTestCaseStandardRun.

    Returns: API response (Tag, Message, Data.RunGuid)
    """
    url = f"{api_base}/TestCase/CreateTestCaseStandardRun"
    body = {"Id": str(case_id), "EnvironmentId": str(env_id)}
    return _post_json(url, body, timeout_sec=60)


# ── DB polling ───────────────────────────────────────────────────────────────

def get_run_status(conn, run_guid: str) -> Dict[str, Any]:
    """Query TestCaseRunHistoryEntity for run status.

    Returns: dict with RunResult, RunStatus (or empty if not found).
    """
    cursor = conn.cursor()
    sql = (
        "SELECT TOP 1 RunResult, RunStatus FROM TestCaseRunHistoryEntity "
        "WHERE RunGuid = %s"
    )
    _execute(cursor, sql, (run_guid,), conn)
    row = cursor.fetchone()
    if not row:
        return {}
    return {"RunResult": int(row[0]) if row[0] is not None else 0,
            "RunStatus": int(row[1]) if row[1] is not None else 0}


def get_first_failure(conn, run_guid: str) -> Dict[str, Any]:
    """Query DebugInfoEntity for first Severity=2 (Error) entry."""
    cursor = conn.cursor()
    sql = (
        "SELECT TOP 1 StepNo, LEFT(Message, 300) AS Msg, LEFT(Detail, 300) AS Dtl "
        "FROM DebugInfoEntity "
        "WHERE RunGuid = %s AND Severity = 2 "
        "ORDER BY Id"
    )
    _execute(cursor, sql, (run_guid,), conn)
    row = cursor.fetchone()
    if not row:
        return {}
    return {
        "StepNo": int(row[0]) if row[0] is not None else 0,
        "Message": str(row[1] or ""),
        "Detail": str(row[2] or ""),
    }


# ── Run a single case ────────────────────────────────────────────────────────

def run_single_case(
    api_base: str,
    case: Dict[str, Any],
    case_id: str,
    env_id: str,
    conn_str: str,
    max_wait_sec: int = 480,
    poll_interval_sec: int = 10,
) -> CaseRunResult:
    """Run a single case via API, poll for completion, return result."""
    case_name = case.get("case_name", "")
    template_type = case.get("template_type", "")
    result = CaseRunResult(
        case_name=case_name,
        case_id=case_id,
        template_type=template_type,
    )

    # 1. Call API to start run
    start_time = time.time()
    try:
        resp = start_standard_run(api_base, case_id, env_id)
    except Exception as e:
        result.status = "error"
        result.failure_message = f"API call failed: {e}"
        result.duration_sec = time.time() - start_time
        return result

    # Tag=1 means success (run started), Tag!=1 means rejected
    tag = resp.get("Tag", 0)
    if tag != 1:
        result.status = "skipped"
        result.failure_message = resp.get("Message", "Unknown rejection reason")
        result.duration_sec = time.time() - start_time
        logger.warning("Case '%s' skipped: %s", case_name, result.failure_message)
        return result

    data = resp.get("Data") or {}
    run_guid = data.get("RunGuid", "")
    if not run_guid:
        result.status = "error"
        result.failure_message = "API returned success but no RunGuid"
        result.duration_sec = time.time() - start_time
        return result

    result.run_guid = run_guid
    logger.info("Case '%s' started: RunGuid=%s", case_name, run_guid)

    # 2. Poll for completion
    elapsed = 0
    while elapsed < max_wait_sec:
        time.sleep(poll_interval_sec)
        elapsed += poll_interval_sec
        conn = _get_connection(conn_str)
        try:
            status = get_run_status(conn, run_guid)
        finally:
            conn.close()
        if not status:
            logger.debug("  [%ds] no run record yet", elapsed)
            continue
        run_status = status.get("RunStatus", 0)
        run_result = status.get("RunResult", 0)
        logger.debug("  [%ds] RunStatus=%s RunResult=%s", elapsed, run_status, run_result)
        # RunStatus=3 means Completed (per spec §8.6.4)
        if run_status == 3:
            result.duration_sec = time.time() - start_time
            # RunResult: 1=Pass, 2=Fail, 3=Cancelled (per spec §8.6.4)
            if run_result == 1:
                result.status = "pass"
                logger.info("Case '%s' PASSED in %.1fs", case_name, result.duration_sec)
            elif run_result == 2:
                result.status = "fail"
                # Query failure detail
                conn = _get_connection(conn_str)
                try:
                    failure = get_first_failure(conn, run_guid)
                finally:
                    conn.close()
                result.failed_step = failure.get("StepNo", 0)
                result.failure_message = failure.get("Message", "No error detail")
                logger.warning("Case '%s' FAILED at step %d: %s",
                               case_name, result.failed_step, result.failure_message)
            else:
                result.status = "error"
                result.failure_message = f"Unexpected RunResult={run_result}"
                logger.error("Case '%s' ERROR: RunResult=%s", case_name, run_result)
            return result

    # Timeout
    result.status = "timeout"
    result.duration_sec = time.time() - start_time
    result.failure_message = f"Timed out after {max_wait_sec}s (RunStatus not =3)"
    logger.error("Case '%s' TIMEOUT after %ds", case_name, max_wait_sec)
    return result


# ── Main self-verification flow ──────────────────────────────────────────────

def self_verify(
    project_name: str,
    api_base: str,
    env_id: str,
    conn_str: str,
    cases_path: Optional[Path] = None,
    max_wait_sec: int = 480,
    poll_interval_sec: int = 10,
    keep_cases: bool = False,
) -> VerifyReport:
    """Run self-verification on 4 typical cases.

    Steps:
      1. Load generated_cases_v2.json
      2. Pick 4 typical cases (1 per template type)
      3. Import them to DB (using case_importer)
      4. Run each via API
      5. Report pass/fail
      6. If keep_cases=False, delete them after (cleanup)

    Returns: VerifyReport with per-case results.
    """
    config = ProjectConfig.load(project_name)
    config.ensure_output_dir()
    if cases_path is None:
        cases_path = config.output_dir / "generated_cases_v2.json"
    if not cases_path.exists():
        raise FileNotFoundError(f"Cases file not found: {cases_path}")

    cases_data = json.loads(cases_path.read_text(encoding="utf-8"))
    all_cases = cases_data.get("cases", [])
    if not all_cases:
        raise RuntimeError("No cases found in generated_cases_v2.json")

    # 1. Pick 4 typical cases
    typical_cases = pick_typical_cases(all_cases)
    if not typical_cases:
        raise RuntimeError("No typical cases could be selected")
    logger.info("Selected %d typical cases for self-verification", len(typical_cases))

    # 2. Import typical cases to DB (upsert mode)
    # P-Fix-SelfVerifyWipe (2026-08-04): pass skip_delete=True so import_cases
    # does NOT hard-delete the 21 main cases already imported in Step 7a.
    # Without this, self_verify wipes out all main cases and leaves only 3
    # typical cases in DB — the "3 cases" bug.
    logger.info("Importing %d typical cases to DB (upsert mode, skip_delete=True)...", len(typical_cases))
    import_results = import_cases(
        typical_cases, config.project_id, "upsert", conn_str, skip_delete=True
    )
    case_id_map: Dict[str, str] = {}  # case_name → case_id
    for r in import_results:
        if r.case_id:
            case_id_map[r.case_name] = r.case_id
    logger.info("Imported %d cases", len(case_id_map))

    # 3. Run each via API
    report = VerifyReport(
        project=project_name,
        env_id=env_id,
        started_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
    )
    for case in typical_cases:
        case_name = case.get("case_name", "")
        case_id = case_id_map.get(case_name, "")
        if not case_id:
            report.cases.append(CaseRunResult(
                case_name=case_name,
                case_id="",
                template_type=case.get("template_type", ""),
                status="error",
                failure_message="Case not found in DB after import",
            ))
            continue

        # Run the case
        logger.info("=== Running case '%s' (id=%s) ===", case_name, case_id)
        result = run_single_case(
            api_base=api_base,
            case=case,
            case_id=case_id,
            env_id=env_id,
            conn_str=conn_str,
            max_wait_sec=max_wait_sec,
            poll_interval_sec=poll_interval_sec,
        )
        report.cases.append(result)

    # 4. Cleanup (unless keep_cases)
    if not keep_cases:
        logger.info("Cleaning up: deleting %d typical cases from DB", len(typical_cases))
        conn = _get_connection(conn_str)
        try:
            cursor = conn.cursor()
            for case in typical_cases:
                case_name = case.get("case_name", "")
                case_id = case_id_map.get(case_name, "")
                if case_id:
                    _execute(
                        cursor,
                        "DELETE FROM TestCaseEntity WHERE Id = %s",
                        (int(case_id),),
                        conn,
                    )
            conn.commit()
        finally:
            conn.close()

    return report


def save_report(report: VerifyReport, output_path: Path) -> None:
    """Save verification report to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_data = {
        "project": report.project,
        "env_id": report.env_id,
        "started_at": report.started_at,
        "summary": {
            "total": len(report.cases),
            "passed": sum(1 for c in report.cases if c.passed),
            "pass_rate": report.pass_rate,
            "all_passed": report.all_passed,
        },
        "cases": [c.to_dict() for c in report.cases],
    }
    output_path.write_text(
        json.dumps(report_data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Report saved to %s", output_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="W5: Self-verification runner")
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument(
        "--api-base",
        default="http://localhost:5001",
        help="Backend API base URL (default: http://localhost:5001)",
    )
    parser.add_argument(
        "--env-id",
        default="",
        help=(
            "Environment ID for API runs. Default: empty → auto-resolve "
            "the project's OWN environment (Environment.ProjectId == "
            "project, P-Fix-ProjectScopedEnvironment). The legacy default "
            "(platform Local Dev 1001196424391565312) leaked across "
            "projects and was removed."
        ),
    )
    parser.add_argument(
        "--cases",
        default=None,
        help="Path to generated_cases_v2.json (default: <output_dir>/generated_cases_v2.json)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output report path (default: <output_dir>/self_verify_report.json)",
    )
    parser.add_argument(
        "--max-wait-sec",
        type=int,
        default=480,
        help="Max wait per case in seconds (default: 480)",
    )
    parser.add_argument(
        "--poll-interval-sec",
        type=int,
        default=10,
        help="Polling interval in seconds (default: 10)",
    )
    parser.add_argument(
        "--conn-str",
        default=DEFAULT_CONN_STR,
        help="SQL Server connection string",
    )
    parser.add_argument(
        "--keep-cases",
        action="store_true",
        help="Keep imported cases in DB after verification (default: delete)",
    )
    args = parser.parse_args()

    # P-Fix-ProjectScopedEnvironment (2026-09-02): resolve the EnvironmentId
    # PROJECT-SCOPED when --env-id is not passed explicitly. The legacy
    # default (platform Local Dev 1001196424391565312) leaked across
    # projects — DealForce runs were bound to the platform environment.
    # Best-effort: on failure keep "" — the backend rejects with
    # "Invalid EnvironmentId" and cases are marked skipped (no global
    # environment fallback).
    env_id = args.env_id
    if not env_id:
        try:
            from semantic_harness._90_pipeline.case_importer import (
                resolve_project_environment_id,
            )
            _sv_config = ProjectConfig.load(args.project)
            _sv_conn = _get_connection(args.conn_str or DEFAULT_CONN_STR)
            try:
                _sv_env_id = resolve_project_environment_id(
                    _sv_conn, _sv_config.project_id,
                )
            finally:
                _sv_conn.close()
            if _sv_env_id:
                env_id = str(_sv_env_id)
                print(
                    f"  Resolved project-scoped EnvironmentId={env_id} "
                    f"(project_id={_sv_config.project_id})"
                )
            else:
                print(
                    f"  [WARN] project_id={_sv_config.project_id} has no "
                    f"Environment row — self-verify cases will be rejected "
                    f"by the backend (no global environment fallback)"
                )
        except Exception as exc:  # noqa: BLE001 — best-effort resolution
            env_id = ""
            print(
                f"  [WARN] project-scoped EnvironmentId resolution failed: "
                f"{exc} — pass --env-id explicitly"
            )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    cases_path = Path(args.cases) if args.cases else None
    report = self_verify(
        project_name=args.project,
        api_base=args.api_base,
        env_id=env_id,
        conn_str=args.conn_str,
        cases_path=cases_path,
        max_wait_sec=args.max_wait_sec,
        poll_interval_sec=args.poll_interval_sec,
        keep_cases=args.keep_cases,
    )

    config = ProjectConfig.load(args.project)
    output_path = (
        Path(args.output) if args.output
        else config.output_dir / "self_verify_report.json"
    )
    save_report(report, output_path)

    # Print summary
    print(f"\n=== Self-Verification for {args.project} ===")
    print(f"  Pass rate: {report.pass_rate}")
    print(f"  Started:   {report.started_at}")
    print()
    for c in report.cases:
        status_icon = "PASS" if c.passed else c.status.upper()
        print(f"  [{status_icon:7s}] {c.template_type:6s} | {c.case_name}")
        if not c.passed:
            print(f"           failed_step={c.failed_step} msg={c.failure_message[:120]}")
    print()
    print(f"  Output: {output_path}")
    if report.all_passed:
        print("  → All typical cases PASS — ready for delivery (Step 9)")
        print("    Next: python -m semantic_harness._90_pipeline.case_importer "
              f"--project {args.project} --mode upsert")
    else:
        print("  → Some cases FAILED — diagnose via SOP, fix semantic layer, "
              "re-run self-verification")
        print("    Per spec §3.2 Step 8: Repeat 5-7 until typical cases pass")


if __name__ == "__main__":
    main()
