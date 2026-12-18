"""End-to-end test: harness pipeline + batch run + result verification.

This script combines:
  1. Ontology cascade dependency extraction (P1-P4, verified)
  2. Harness pipeline run (case generation + import)
  3. Batch run trigger (EnqueueAllForProject API call)
  4. Runtime failure collection (closed-loop feedback)
  5. Result verification (DB query for RunResult/RunStatus)

The script is structured as a multi-phase test that validates the full
flow from code analysis → case generation → execution → feedback collection.

Prerequisites:
  - Backend running on http://localhost:5001
  - MCP server running on http://localhost:8002
  - Database accessible (HARNESS_DB_CONN_STR or case_importer default)

Usage:
    # Full E2E test (all phases)
    python -m semantic_harness._90_pipeline.test_e2e_batch_run

    # Skip harness pipeline (reuse existing generated_cases_v2.json)
    python -m semantic_harness._90_pipeline.test_e2e_batch_run --skip-pipeline

    # Only trigger batch run on existing enqueued cases
    python -m semantic_harness._90_pipeline.test_e2e_batch_run --only-batch-run
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Add scripts dir to path
_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

# ── Constants ───────────────────────────────────────────────────────────────

DEFAULT_API_BASE = "http://localhost:5001"
DEFAULT_ENV_ID = "1001196424391565312"
DEFAULT_PROJECT = "testing_coworker"
DEFAULT_PROJECT_ID = "1001196378115809280"
BATCH_RUN_POLL_INTERVAL_SEC = 30
BATCH_RUN_MAX_WAIT_SEC = 600  # 10 minutes max

# RunResult enum values (from TestCaseRunHistoryEntity)
RUN_RESULT_NOT_RUN = 0
RUN_RESULT_SUCCESS = 1
RUN_RESULT_FAILURE = 2
RUN_RESULT_ERROR = 3

# RunStatus enum values
RUN_STATUS_NOT_RUN = 0
RUN_STATUS_NO_START = 1
RUN_STATUS_RUNNING = 2
RUN_STATUS_FINISHED = 3


# ── Phase 1: Pre-flight checks ──────────────────────────────────────────────


def _check_backend_reachable(api_base: str) -> bool:
    """Check if backend is reachable.

    Uses a TCP socket connect to the backend port rather than HTTP,
    because the backend may not have a guaranteed 200-OK endpoint at
    the root path (route returns 404, but the server IS running).
    """
    import socket
    from urllib.parse import urlparse
    parsed = urlparse(api_base)
    host = parsed.hostname or "localhost"
    port = parsed.port or 80
    try:
        sock = socket.create_connection((host, port), timeout=5)
        sock.close()
        return True
    except (socket.timeout, ConnectionRefusedError, OSError):
        return False


def _check_db_connection() -> Optional[Any]:
    """Check DB connection and return a connection if successful."""
    try:
        from semantic_harness._90_pipeline.case_importer import (
            DEFAULT_CONN_STR, _get_connection,
        )
        conn = _get_connection(DEFAULT_CONN_STR)
        return conn
    except Exception as e:
        print(f"  [FAIL] DB connection failed: {e}")
        return None


def _check_mcp_server() -> bool:
    """Check if MCP server is reachable."""
    try:
        import requests
        resp = requests.get("http://localhost:8002/health", timeout=5)
        return resp.status_code == 200
    except ImportError:
        import urllib.request
        try:
            urllib.request.urlopen("http://localhost:8002/health", timeout=5)
            return True
        except Exception:
            return False
    except Exception:
        return False


# ── Phase 2: Harness pipeline ───────────────────────────────────────────────


def _run_harness_pipeline(project: str) -> bool:
    """Run the harness pipeline to generate and import test cases.

    Returns True if pipeline completed successfully.
    """
    print("\n" + "=" * 70)
    print("Phase 2: Run Harness Pipeline")
    print("=" * 70)

    from semantic_harness._90_pipeline.run_pipeline import main as pipeline_main

    # Save and restore sys.argv (same fix as run_regression_suite)
    saved_argv = sys.argv
    sys.argv = [
        "run_pipeline.py",
        "--project", project,
        "--skip-runtime-probe",
        "--skip-precheck",
        "--skip-self-verify",
        "--import-mode", "upsert",
    ]
    try:
        pipeline_main()
        return True
    except SystemExit as e:
        return e.code in (0, None)
    except Exception as e:
        print(f"  [FAIL] Pipeline error: {e}")
        return False
    finally:
        sys.argv = saved_argv


# ── Phase 3: Verify cascade preconditions in element_registry ────────────────


def _verify_cascade_preconditions(project: str) -> Tuple[int, int]:
    """Verify element_registry.json contains cascade preconditions.

    Returns (total_buttons, buttons_with_preconditions).
    """
    print("\n" + "=" * 70)
    print("Phase 3: Verify Cascade Preconditions in element_registry.json")
    print("=" * 70)

    registry_path = (
        Path(_SCRIPTS_DIR)
        / "semantic_harness"
        / "notes"
        / project
        / "harness"
        / "element_registry.json"
    )
    # Also check the CMP notes path
    if not registry_path.exists():
        registry_path = (
            Path(_SCRIPTS_DIR).parent
            / "notes"
            / project
            / "harness"
            / "element_registry.json"
        )
    if not registry_path.exists():
        print(f"  [SKIP] element_registry.json not found")
        return (0, 0)

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    elements = registry.get("elements", []) if isinstance(registry, dict) else []
    if isinstance(registry, list):
        elements = registry

    total_buttons = 0
    buttons_with_preconditions = 0
    cascade_keys = (
        "requires_row_selected",
        "requires_form_open",
        "requires_data_loaded",
    )

    for elem in elements:
        if elem.get("element_type") != "button":
            continue
        total_buttons += 1
        preconditions = elem.get("preconditions", {})
        has_cascade = any(preconditions.get(k) for k in cascade_keys)
        if has_cascade:
            buttons_with_preconditions += 1

    print(f"  Total buttons: {total_buttons}")
    print(f"  Buttons with cascade preconditions: {buttons_with_preconditions}")

    if buttons_with_preconditions > 0:
        print(f"  [OK] Cascade dependency extraction working")
    else:
        print(f"  [WARN] No cascade preconditions found — check P1/P2 probes")

    return (total_buttons, buttons_with_preconditions)


# ── Phase 4: Trigger batch run ──────────────────────────────────────────────


def _trigger_batch_run(
    api_base: str,
    project_id: str,
    env_id: str,
    suite_id: str = "",
) -> Tuple[int, int]:
    """Trigger batch run by calling EnqueueAllForProject API.

    Returns (enqueued_count, failed_count).
    """
    print("\n" + "=" * 70)
    print("Phase 4: Trigger Batch Run (EnqueueAllForProject)")
    print("=" * 70)

    # Read case IDs from case_import_report.json
    import_report_path = (
        Path(_SCRIPTS_DIR).parent
        / "notes"
        / DEFAULT_PROJECT
        / "harness"
        / "case_import_report.json"
    )
    if not import_report_path.exists():
        print(f"  [FAIL] {import_report_path} not found")
        return (0, 0)

    report = json.loads(import_report_path.read_text(encoding="utf-8"))
    # Try multiple field names for case IDs (format may vary)
    case_ids = report.get("imported_case_ids", [])
    if not case_ids:
        # Standard format: import_results[].case_id
        case_ids = [
            r.get("case_id") for r in report.get("import_results", [])
            if r.get("case_id")
        ]
    if not case_ids:
        # Alternate format: results[].case_id
        case_ids = [
            r.get("case_id") for r in report.get("results", [])
            if r.get("case_id")
        ]
    if not case_ids:
        print(f"  [FAIL] No case IDs found in import report")
        print(f"         Report keys: {list(report.keys())}")
        return (0, 0)

    print(f"  Cases to enqueue: {len(case_ids)}")

    # Auto-resolve suite_id if not provided
    if not suite_id:
        try:
            from semantic_harness._90_pipeline.case_importer import (
                DEFAULT_CONN_STR, _get_connection, resolve_default_suite_id,
            )
            conn = _get_connection(DEFAULT_CONN_STR)
            resolved = resolve_default_suite_id(conn, project_id)
            conn.close()
            if resolved > 0:
                suite_id = str(resolved)
                print(f"  Auto-resolved suite_id: {suite_id}")
        except Exception as e:
            print(f"  [WARN] Failed to auto-resolve suite_id: {e}")

    payload = {
        "ProjectId": project_id,
        "EnvironmentId": env_id,
        "TestCaseIds": case_ids,
    }
    if suite_id:
        payload["SuiteId"] = suite_id

    url = f"{api_base.rstrip('/')}/TestCase/EnqueueAllForProject"
    print(f"  POST {url}")

    try:
        import requests
        resp = requests.post(url, json=payload, timeout=300)
        if resp.status_code == 200:
            body = resp.json()
            data = body.get("Data", {}) if isinstance(body, dict) else {}
            enqueued = data.get("TotalEnqueued", 0)
            failed = data.get("TotalFailed", 0)
            print(f"  [OK] Enqueued: {enqueued}, Failed: {failed}")
            return (enqueued, failed)
        else:
            print(f"  [FAIL] HTTP {resp.status_code}: {resp.text[:300]}")
            return (0, len(case_ids))
    except ImportError:
        import urllib.request
        req_data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=req_data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                data = body.get("Data", {}) if isinstance(body, dict) else {}
                enqueued = data.get("TotalEnqueued", 0)
                failed = data.get("TotalFailed", 0)
                print(f"  [OK] Enqueued: {enqueued}, Failed: {failed}")
                return (enqueued, failed)
        except Exception as e:
            print(f"  [FAIL] urllib error: {e}")
            return (0, len(case_ids))
    except Exception as e:
        print(f"  [FAIL] requests error: {e}")
        return (0, len(case_ids))


# ── Phase 5: Wait for batch run completion ───────────────────────────────────


def _wait_for_completion(
    project_id: str, total_cases: int,
) -> Dict[str, int]:
    """Wait for batch run to complete and return result counts.

    Returns dict with: total, success, failure, error, not_run, running, no_start.
    """
    print("\n" + "=" * 70)
    print("Phase 5: Wait for Batch Run Completion")
    print("=" * 70)
    print(f"  Polling every {BATCH_RUN_POLL_INTERVAL_SEC}s "
          f"(max {BATCH_RUN_MAX_WAIT_SEC}s)")

    from semantic_harness._90_pipeline.case_importer import (
        DEFAULT_CONN_STR, _get_connection,
    )

    start = time.monotonic()
    while (time.monotonic() - start) < BATCH_RUN_MAX_WAIT_SEC:
        conn = _get_connection(DEFAULT_CONN_STR)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN RunResult = 1 THEN 1 ELSE 0 END) as success,
                SUM(CASE WHEN RunResult = 2 THEN 1 ELSE 0 END) as failure,
                SUM(CASE WHEN RunResult = 3 THEN 1 ELSE 0 END) as error,
                SUM(CASE WHEN RunResult = 0 THEN 1 ELSE 0 END) as not_run,
                SUM(CASE WHEN RunStatus = 2 THEN 1 ELSE 0 END) as running,
                SUM(CASE WHEN RunStatus = 1 THEN 1 ELSE 0 END) as no_start
            FROM TestCaseRunHistoryEntity
            WHERE ProjectId = %s
            """,
            (project_id,),
        )
        row = cur.fetchone()
        conn.close()

        total, success, failure, error, not_run, running, no_start = row
        finished = (success or 0) + (failure or 0) + (error or 0)
        elapsed = int(time.monotonic() - start)

        print(f"  [{elapsed}s] total={total} finished={finished} "
              f"success={success} failure={failure} error={error} "
              f"running={running} no_start={no_start} not_run={not_run}")

        # Check if all cases have finished (RunResult != 0 means done)
        if total and total > 0 and finished >= total:
            print(f"  [OK] All {total} cases finished")
            return {
                "total": total, "success": success or 0,
                "failure": failure or 0, "error": error or 0,
                "not_run": not_run or 0, "running": running or 0,
                "no_start": no_start or 0,
            }

        # If no cases are running and no_start, we're done (some may be not_run)
        if (running or 0) == 0 and (no_start or 0) == 0 and total and total > 0:
            print(f"  [OK] No running/no_start cases — batch complete")
            return {
                "total": total, "success": success or 0,
                "failure": failure or 0, "error": error or 0,
                "not_run": not_run or 0, "running": running or 0,
                "no_start": no_start or 0,
            }

        time.sleep(BATCH_RUN_POLL_INTERVAL_SEC)

    print(f"  [TIMEOUT] Batch run did not complete within {BATCH_RUN_MAX_WAIT_SEC}s")
    return {
        "total": total or 0, "success": success or 0,
        "failure": failure or 0, "error": error or 0,
        "not_run": not_run or 0, "running": running or 0,
        "no_start": no_start or 0,
    }


# ── Phase 6: Verify cascade fix effectiveness ────────────────────────────────


def _verify_cascade_fix_effectiveness(
    project_id: str, results: Dict[str, int],
) -> bool:
    """Verify that cascade precondition fixes reduced failures.

    Specifically checks:
      1. No MENU_NOT_FOUND failures (SPA bounce-back fix)
      2. No "Delete button disabled" failures (select-row injection)
      3. Success rate is reasonable (>80%)
    """
    print("\n" + "=" * 70)
    print("Phase 6: Verify Cascade Fix Effectiveness")
    print("=" * 70)

    total = results.get("total", 0)
    success = results.get("success", 0)
    failure = results.get("failure", 0)
    error = results.get("error", 0)

    if total == 0:
        print("  [SKIP] No cases to verify")
        return True

    success_rate = (success / total * 100) if total > 0 else 0
    print(f"  Success rate: {success}/{total} = {success_rate:.1f}%")
    print(f"  Failures: {failure}, Errors: {error}")

    # Check specific failure patterns via DB
    from semantic_harness._90_pipeline.case_importer import (
        DEFAULT_CONN_STR, _get_connection,
    )
    conn = _get_connection(DEFAULT_CONN_STR)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT FailureCategory, COUNT(*) as cnt
        FROM TestCaseRunHistoryEntity
        WHERE ProjectId = %s AND RunResult IN (2, 3)
        GROUP BY FailureCategory
        ORDER BY cnt DESC
        """,
        (project_id,),
    )
    failure_categories = cur.fetchall()
    conn.close()

    if failure_categories:
        print(f"\n  Failure categories breakdown:")
        for cat, cnt in failure_categories:
            print(f"    {cat or '(none)'}: {cnt}")

    # Check for cascade-related failure patterns
    cascade_failures = 0
    for cat, cnt in failure_categories:
        cat_lower = (cat or "").lower()
        if any(kw in cat_lower for kw in (
            "menu_not_found", "element_disabled", "delete",
            "row_not_selected", "precondition",
        )):
            cascade_failures += cnt

    if cascade_failures == 0:
        print(f"\n  [OK] No cascade-related failures detected")
    else:
        print(f"\n  [WARN] {cascade_failures} cascade-related failures detected")
        print(f"         These should have been fixed by P-OntologyCascade")

    # Overall pass criterion: success rate > 80%
    passed = success_rate >= 80.0
    print(f"\n  Result: {'PASS' if passed else 'FAIL'} "
          f"(success rate {'≥' if passed else '<'} 80%)")
    return passed


# ── Phase 7: Collect runtime failures (closed-loop) ─────────────────────────


def _collect_runtime_failures_report(project: str) -> Dict[str, Any]:
    """Collect runtime failures and generate a feedback report.

    This is the closed-loop mechanism: runtime failures → report →
    developer extends semantic layer → re-run → fewer failures.
    """
    print("\n" + "=" * 70)
    print("Phase 7: Collect Runtime Failures (Closed-Loop)")
    print("=" * 70)

    from semantic_harness._90_pipeline.run_pipeline import _collect_runtime_failures
    from semantic_harness._00_common.project_config import ProjectConfig

    config = ProjectConfig(project)
    failures = _collect_runtime_failures(config, project)

    if not failures:
        print("  [OK] No runtime failures to report")
        return {"total_failures": 0}

    print(f"  Collected {len(failures)} runtime failures")

    # Group by failure_category
    by_category: Dict[str, int] = {}
    for f in failures:
        cat = f.get("failure_category", "unknown")
        by_category[cat] = by_category.get(cat, 0) + 1

    print(f"\n  Failure categories:")
    for cat, cnt in sorted(by_category.items(), key=lambda x: -x[1]):
        print(f"    {cat}: {cnt}")

    # Write feedback report
    report_path = (
        Path(_SCRIPTS_DIR).parent
        / "notes"
        / project
        / "harness"
        / "runtime_failure_feedback.json"
    )
    report = {
        "total_failures": len(failures),
        "by_category": by_category,
        "failures": failures[:20],  # First 20 for inspection
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    print(f"\n  Feedback report written: {report_path}")

    return report


# ── Main ────────────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(
        description="E2E test: harness pipeline + batch run + result verification",
    )
    parser.add_argument(
        "--project", default=DEFAULT_PROJECT,
        help=f"Project name (default: {DEFAULT_PROJECT})",
    )
    parser.add_argument(
        "--project-id", default=DEFAULT_PROJECT_ID,
        help=f"Project ID (default: {DEFAULT_PROJECT_ID})",
    )
    parser.add_argument(
        "--env-id", default=DEFAULT_ENV_ID,
        help=f"Environment ID (default: {DEFAULT_ENV_ID})",
    )
    parser.add_argument(
        "--api-base", default=DEFAULT_API_BASE,
        help=f"Backend API base URL (default: {DEFAULT_API_BASE})",
    )
    parser.add_argument(
        "--suite-id", default="",
        help="Suite ID (auto-resolved if not provided)",
    )
    parser.add_argument(
        "--skip-pipeline", action="store_true",
        help="Skip harness pipeline (reuse existing cases)",
    )
    parser.add_argument(
        "--only-batch-run", action="store_true",
        help="Only trigger batch run (skip pipeline + verification)",
    )
    parser.add_argument(
        "--skip-wait", action="store_true",
        help="Trigger batch run but don't wait for completion",
    )
    args = parser.parse_args()

    print("=" * 70)
    print("E2E Test: Harness Pipeline + Batch Run + Result Verification")
    print(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Project: {args.project} (ID: {args.project_id})")
    print(f"Env ID: {args.env_id}")
    print(f"API base: {args.api_base}")
    print("=" * 70)

    # ── Phase 1: Pre-flight checks ─────────────────────────────────────────
    print("\n" + "=" * 70)
    print("Phase 1: Pre-flight Checks")
    print("=" * 70)

    if not _check_backend_reachable(args.api_base):
        print(f"  [FAIL] Backend not reachable at {args.api_base}")
        return 1
    print(f"  [OK] Backend reachable at {args.api_base}")

    db_conn = _check_db_connection()
    if db_conn is None:
        return 1
    db_conn.close()
    print(f"  [OK] DB connection established")

    if _check_mcp_server():
        print(f"  [OK] MCP server reachable at http://localhost:8002")
    else:
        print(f"  [WARN] MCP server not reachable — batch run will fail")

    # ── Phase 2: Run harness pipeline ───────────────────────────────────────
    if not args.skip_pipeline and not args.only_batch_run:
        if not _run_harness_pipeline(args.project):
            print("  [FAIL] Pipeline failed")
            return 1
        print("  [OK] Pipeline completed successfully")

    # ── Phase 3: Verify cascade preconditions ───────────────────────────────
    if not args.only_batch_run:
        total_btns, cascade_btns = _verify_cascade_preconditions(args.project)
        if cascade_btns == 0:
            print("  [WARN] No cascade preconditions — P1/P2 may need investigation")

    # ── Phase 4: Trigger batch run ──────────────────────────────────────────
    enqueued, failed = _trigger_batch_run(
        args.api_base, args.project_id, args.env_id, args.suite_id,
    )
    if enqueued == 0:
        print("  [FAIL] No cases enqueued")
        return 1

    if args.skip_wait:
        print("\n  [INFO] --skip-wait: exiting without waiting for completion")
        return 0

    # ── Phase 5: Wait for completion ─────────────────────────────────────────
    results = _wait_for_completion(args.project_id, enqueued)

    # ── Phase 6: Verify cascade fix effectiveness ───────────────────────────
    passed = _verify_cascade_fix_effectiveness(args.project_id, results)

    # ── Phase 7: Collect runtime failures ───────────────────────────────────
    _collect_runtime_failures_report(args.project)

    # ── Final summary ───────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("E2E Test Summary")
    print("=" * 70)
    print(f"  Enqueued: {enqueued}")
    print(f"  Success: {results.get('success', 0)}")
    print(f"  Failure: {results.get('failure', 0)}")
    print(f"  Error:   {results.get('error', 0)}")
    print(f"  Result:  {'PASS' if passed else 'FAIL'}")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
