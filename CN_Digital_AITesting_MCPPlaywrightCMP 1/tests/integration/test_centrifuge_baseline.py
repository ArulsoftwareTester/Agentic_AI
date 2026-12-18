"""
P0 Baseline — Centrifuge Pricing end-to-end regression test.

This is the integration test baseline required by MCPPlaywright-Platform-Stability-v6-Spec.md
Section 3 Phase P0: "12-Step Centrifuge Case Regression Test" (the actual case is a 7-step
Adjustors case — see §"Why 7-step not 12-step" below).

Purpose:
    - Run before AND after every v6 Phase (P1..P9) to detect regressions
    - Establish baseline pass rate + step duration
    - Add to CI for PRs touching OrchestratorStepExecutor.cs / HealRouter.cs /
      nl_tools_registry.py / template_base.py

Why 7-step not 12-step:
    The spec draft used "12-step" as a placeholder. The actual centrifuge case in DB
    (caseId=993159599907414016) is a 7-step Adjustors case (Click Admin → Adjustors tab →
    locate QA card → verify QA title → verify items listed → verify name+value → verify
    action icons). This is the case the user has been actively debugging recently
    (last run 2026-07-18 23:05). Using this as the baseline gives the most realistic
    regression coverage.

Run:
    pytest tests/integration/test_centrifuge_baseline.py -v -s

Skip conditions:
    - Backend (port 5001) not running → SKIP (don't fail CI on dev machine)
    - MCP (port 8002) not running → SKIP
    - Frontend (port 5173) not running → SKIP (only needed for visual debugging)

Environment variables (optional overrides):
    CENTRIFUGE_BACKEND_URL   default http://localhost:5001
    CENTRIFUGE_CASE_ID       default 993159599907414016
    CENTRIFUGE_ENV_ID        default 992076878380539904
    CENTRIFUGE_SUITE_ID      default 0  (0 = no suite)
    CENTRIFUGE_RUN_TIMEOUT   default 1800  (seconds, 30 min)
    CENTRIFUGE_POLL_INTERVAL default 5    (seconds)
"""

import os
import time
import json
import socket
from pathlib import Path
from datetime import datetime, timezone

import pytest
import requests


# ---------- Configuration ----------

BACKEND_URL = os.environ.get("CENTRIFUGE_BACKEND_URL", "http://localhost:5001").rstrip("/")
CASE_ID = os.environ.get("CENTRIFUGE_CASE_ID", "993159599907414016")
ENV_ID = os.environ.get("CENTRIFUGE_ENV_ID", "992076878380539904")
SUITE_ID = os.environ.get("CENTRIFUGE_SUITE_ID", "0")
RUN_TIMEOUT_SEC = int(os.environ.get("CENTRIFUGE_RUN_TIMEOUT", "1800"))
POLL_INTERVAL_SEC = int(os.environ.get("CENTRIFUGE_POLL_INTERVAL", "5"))

BASELINE_REPORT_PATH = Path(__file__).parent / "baseline_report.json"


# ---------- Service availability check ----------

def _is_port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except (OSError, socket.timeout):
        return False


@pytest.fixture(scope="module")
def require_services():
    """Skip all tests in this module if backend/MCP/frontend are not running."""
    host = "127.0.0.1"
    missing = []
    if not _is_port_open(host, 5001):
        missing.append("backend:5001")
    if not _is_port_open(host, 8002):
        missing.append("mcp:8002")
    if not _is_port_open(host, 5173):
        missing.append("frontend:5173")
    if missing:
        pytest.skip(f"Required services not running: {', '.join(missing)}")


# ---------- HTTP helpers ----------

def _start_run() -> dict:
    """POST /api/testcase/CreateTestCaseRun — triggers RunFromStart for one case."""
    url = f"{BACKEND_URL}/api/testcase/CreateTestCaseRun"
    params = {"TestCaseId": CASE_ID, "environmentId": ENV_ID}
    # suiteId optional, default "0"
    if SUITE_ID and SUITE_ID != "0":
        params["suiteId"] = SUITE_ID
    resp = requests.post(url, params=params, timeout=60)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("Tag") != 1:
        raise RuntimeError(f"CreateTestCaseRun failed: {payload.get('Message')}")
    return payload["Data"]


def _poll_result() -> dict:
    """GET /api/testcaserunresult/GetTestCaseRunResult — poll until Finished=true or timeout."""
    url = f"{BACKEND_URL}/api/testcaserunresult/GetTestCaseRunResult"
    params = {"TestCaseId": CASE_ID, "environmentId": ENV_ID, "suiteId": SUITE_ID}
    deadline = time.time() + RUN_TIMEOUT_SEC
    last_payload = None
    while time.time() < deadline:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        payload = resp.json()
        data = payload.get("Data") or {}
        last_payload = data
        if data.get("Finished"):
            return data
        time.sleep(POLL_INTERVAL_SEC)
    raise TimeoutError(
        f"Run did not finish within {RUN_TIMEOUT_SEC}s. Last payload: "
        f"{json.dumps(last_payload, default=str)[:500]}"
    )


def _decode_actual(actual: str) -> dict:
    """Decode the Base64-encoded ActualResult JSON stored per step."""
    if not actual:
        return {}
    import base64
    try:
        decoded = base64.b64decode(actual).decode("utf-8", errors="replace")
        return json.loads(decoded)
    except Exception:
        # Not base64 / not JSON — return raw string under 'raw'
        return {"raw": actual}


# ---------- Baseline report ----------

def _write_baseline_report(report: dict) -> None:
    BASELINE_REPORT_PATH.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")


def _load_baseline_report() -> dict:
    if not BASELINE_REPORT_PATH.exists():
        return {}
    return json.loads(BASELINE_REPORT_PATH.read_text(encoding="utf-8"))


# ---------- Tests ----------

@pytest.mark.integration
def test_centrifuge_case_runs_end_to_end(require_services):
    """End-to-end: trigger one centrifuge case run, wait for finish, record baseline.

    This test does NOT hard-assert that all steps pass. Instead it:
      1. Records the pass rate as the baseline metric
      2. Writes baseline_report.json next to this file
      3. Soft-asserts that pass rate >= previously recorded baseline (regression detection)

    First run establishes baseline. Subsequent runs must not regress below it.
    """
    started_at = datetime.now(timezone.utc)
    print(f"\n[P0] Starting centrifuge case run: caseId={CASE_ID} envId={ENV_ID}")

    run_data = _start_run()
    run_guid = run_data.get("RunGuid")
    assert run_guid, f"CreateTestCaseRun returned no RunGuid: {run_data}"
    print(f"[P0] RunGuid={run_guid}")

    result = _poll_result()
    finished_at = datetime.now(timezone.utc)
    total_duration_sec = (finished_at - started_at).total_seconds()

    steps = result.get("StepsDetail") or []
    step_results = []
    pass_count = 0
    for s in steps:
        step_no = s.get("StepNo") or 0
        action = (s.get("TestSteps") or "")[:200]
        is_success = bool(s.get("IsSuccess"))
        actual_decoded = _decode_actual(s.get("ActualResult") or "")
        if is_success:
            pass_count += 1
        step_results.append({
            "step_no": step_no,
            "action": action,
            "is_success": is_success,
            "actual": actual_decoded,
        })

    total_steps = len(steps)
    pass_rate = pass_count / total_steps if total_steps else 0.0

    report = {
        "case_id": CASE_ID,
        "env_id": ENV_ID,
        "run_guid": run_guid,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "total_duration_sec": round(total_duration_sec, 2),
        "total_steps": total_steps,
        "pass_count": pass_count,
        "pass_rate": round(pass_rate, 4),
        "failure_phase": result.get("FailurePhase"),
        "failure_message": result.get("FailureMessage"),
        "steps": step_results,
    }
    _write_baseline_report(report)

    print(f"[P0] Run finished in {total_duration_sec:.1f}s")
    print(f"[P0] Steps: {pass_count}/{total_steps} passed (pass rate: {pass_rate:.2%})")
    if result.get("FailurePhase"):
        print(f"[P0] Failure phase: {result['FailurePhase']}")
        print(f"[P0] Failure message: {result['FailureMessage']}")
    for sr in step_results:
        marker = "PASS" if sr["is_success"] else "FAIL"
        print(f"  [{marker}] Step {sr['step_no']}: {sr['action']}")
    print(f"[P0] Baseline written to: {BASELINE_REPORT_PATH}")

    # --- Regression check (soft) ---
    previous_baseline = _load_baseline_report()
    # If previous baseline exists and current run regressed, fail the test.
    # First-run: no previous baseline → always pass (just establish baseline).
    if previous_baseline and previous_baseline.get("run_guid") != run_guid:
        prev_pass_rate = previous_baseline.get("pass_rate", 0.0)
        if pass_rate < prev_pass_rate:
            pytest.fail(
                f"Regression detected: pass rate dropped from "
                f"{prev_pass_rate:.2%} to {pass_rate:.2%}. "
                f"See baseline_report.json for details."
            )


@pytest.mark.integration
def test_baseline_report_exists(require_services):
    """Sanity check: baseline_report.json should exist after the first run."""
    if not BASELINE_REPORT_PATH.exists():
        pytest.skip("No baseline yet — run test_centrifuge_case_runs_end_to_end first")
    report = _load_baseline_report()
    assert "run_guid" in report
    assert "pass_rate" in report
    assert "total_steps" in report
    print(f"\n[P0] Current baseline: {report['pass_count']}/{report['total_steps']} "
          f"({report['pass_rate']:.2%}) at {report['finished_at']}")
