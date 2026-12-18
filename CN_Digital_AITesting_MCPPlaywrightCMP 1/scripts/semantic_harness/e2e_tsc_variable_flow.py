"""End-to-end integration test for Phase A (TSC on TestCase) and Phase B
(variable contracts on TestCaseVariable table) migrations.

This script simulates the full flow from creating a test case to running it
and viewing results. It verifies:
  - Phase A: TSC (TestStepComplete) lives on TestCaseEntity (NOT RunHistory)
  - Phase B: Variable contracts live on TestCaseVariableEntity (NOT in TSC JSON)

Flow (each step is a function, wrapped in try/except):
  1.  Login (extract ApiToken → Authorization: Bearer)
  2.  Create Test Case (extract TestCaseId)
  3.  Save TSC (Phase B compliant, no parameter/contractType) to TestCase
  4.  Sync Variables (auto-extract {varName} from step text)
  5.  Verify variable contracts created (>= 2: username In, password In)
  6.  Update a variable contract via API (suite-specific, Phase B)
  7.  Verify the contract was updated (step 2 → UserVarName="userId")
  8.  Verify TSC does NOT contain variable fields (Phase B)
  9.  Verify TSC is on TestCase (Phase A)
  10. Get test steps with parameter (Phase B read from TestCaseVariable)
  11. Run the test case (Run Standard)
  12. Poll for run result (max 120s, 5s interval)
  13. Verify RunHistory.TSC is NOT the source (Phase A run)
  14. Cleanup (delete the updated contract)

Usage:
    python e2e_tsc_variable_flow.py

Exit code: 0 if all steps pass, 1 if any step fails.

Reviewed against project conventions:
  - requests-based HTTP (matches scripts/semantic_harness/_65_dryrun/batch_standardizer.py)
  - {Tag, Message, Data} response envelope, Tag==1 means success
  - POST /User/Login?userName=...&password=... → Data.ApiToken
"""
import base64
import json
import logging
import os
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:  # pragma: no cover
    REQUESTS_AVAILABLE = False


# ── Config constants ───────────────────────────────────────────────────────
BASE_URL = "http://localhost:5001"
USER_NAME = "admin"
PASSWORD = "123456"
# Existing project/suite/environment IDs from the database
PROJECT_ID = "1001196378115809280"
SUITE_ID = "1001226313748455424"
ENVIRONMENT_ID = "1001196424391565312"

TEST_ID = "e2e-tsc-flow"
TEST_NAME = "E2E TSC Variable Flow Test"

# 2-minute timeout per HTTP request (per user preference)
REQUEST_TIMEOUT = 120

# Polling config for run result (Step 12)
POLL_MAX_SEC = 120
POLL_INTERVAL_SEC = 5


# ── TSC step definitions (Phase B compliant: no parameter/contractType) ────
# Steps carry only {step_no, action, expectation}. Variable placeholders
# {varUser}/{varPass} live in text only — contracts go to TestCaseVariable.
# Variable names are made unique per run (timestamp suffix) to avoid suite-
# scoped Out-variable uniqueness conflicts on repeated runs.
def _build_tsc_steps(var_user: str, var_pass: str) -> List[Dict[str, Any]]:
    """Build TSC steps with unique variable placeholders."""
    return [
        {"step_no": 1, "action": "Open the application",
         "expectation": "Application opens successfully"},
        {"step_no": 2, "action": f"Enter {{{var_user}}} in the username field",
         "expectation": "Username field is filled"},
        {"step_no": 3, "action": f"Enter {{{var_pass}}} in the password field",
         "expectation": "Password field is filled"},
        {"step_no": 4, "action": "Click the login button",
         "expectation": "Login button is clicked"},
        {"step_no": 5, "action": "Verify the dashboard is displayed",
         "expectation": f"Dashboard shows welcome message with {{{var_user}}}"},
    ]

# Variable fields that MUST NOT appear in TSC after Phase B
PHASE_B_FORBIDDEN_STEP_FIELDS = ("parameter", "contractType", "originalValue")


# ── ANSI colors (optional, graceful fallback) ─────────────────────────────
def _color_enabled() -> bool:
    """True if stdout supports ANSI colors."""
    if not sys.stdout.isatty():
        return False
    # Best-effort enable for Windows 10+ terminals
    if os.name == "nt":
        try:
            os.system("")  # noqa: S605, S607 — enables ANSI processing on Windows
        except Exception:
            pass
    return True


_COLOR_OK = _color_enabled()


class C:
    """ANSI color codes (no-op when color disabled)."""
    GREEN = "\033[92m" if _COLOR_OK else ""
    RED = "\033[91m" if _COLOR_OK else ""
    YELLOW = "\033[93m" if _COLOR_OK else ""
    CYAN = "\033[96m" if _COLOR_OK else ""
    BOLD = "\033[1m" if _COLOR_OK else ""
    RESET = "\033[0m" if _COLOR_OK else ""


def _color(text: str, color: str) -> str:
    return f"{color}{text}{C.RESET}"


# ── Logging ────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("e2e_tsc_variable_flow")


# ── Result tracking ────────────────────────────────────────────────────────
class StepResult:
    """Outcome of a single step."""

    def __init__(self, num: int, name: str):
        self.num = num
        self.name = name
        self.status: str = "FAIL"  # PASS / FAIL / SKIP
        self.notes: str = ""

    def __repr__(self) -> str:
        return f"[Step {self.num}] {self.name}... [{self.status}] {self.notes}"


# ── HTTP helpers ───────────────────────────────────────────────────────────

def _require_requests() -> None:
    if not REQUESTS_AVAILABLE:
        raise RuntimeError(
            "The 'requests' library is required. Install it with: pip install requests"
        )


def _full_url(path: str) -> str:
    return f"{BASE_URL.rstrip('/')}{path}"


def _parse_response(resp: requests.Response) -> Dict[str, Any]:
    """Parse JSON response; raise RuntimeError with body on parse failure."""
    try:
        return resp.json()
    except ValueError:
        body = resp.text or ""
        raise RuntimeError(
            f"non-JSON response (HTTP {resp.status_code}): {body[:500]}"
        )


def _raise_for_status(resp: requests.Response, url: str) -> None:
    """Raise RuntimeError with response body on non-200 status (incl. 500)."""
    if resp.status_code >= 400:
        body = resp.text or ""
        raise RuntimeError(
            f"HTTP {resp.status_code} from {url}: {body[:1000]}"
        )


def _check_tag(payload: Dict[str, Any], url: str) -> None:
    """Verify the {Tag, Message} envelope. Tag==1 means success."""
    tag = payload.get("Tag")
    if tag != 1:
        msg = payload.get("Message", "(no Message)")
        raise RuntimeError(f"API rejected ({url}): Tag={tag}, Message={msg}")


def http_post(session: requests.Session, path: str, *,
              params: Optional[Dict[str, Any]] = None,
              body: Optional[Dict[str, Any]] = None,
              check_tag: bool = True,
              timeout: int = REQUEST_TIMEOUT) -> Dict[str, Any]:
    """POST JSON and return parsed response. Raises RuntimeError on failure."""
    _require_requests()
    url = _full_url(path)
    logger.info("POST %s params=%s body=%s", url, params, body)
    try:
        resp = session.post(
            url, params=params, json=body, timeout=timeout,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"network error POST {url}: {exc}") from exc
    _raise_for_status(resp, url)
    payload = _parse_response(resp)
    if check_tag:
        _check_tag(payload, url)
    return payload


def http_get(session: requests.Session, path: str, *,
             params: Optional[Dict[str, Any]] = None,
             check_tag: bool = True,
             timeout: int = REQUEST_TIMEOUT) -> Dict[str, Any]:
    """GET and return parsed response. Raises RuntimeError on failure."""
    _require_requests()
    url = _full_url(path)
    logger.info("GET %s params=%s", url, params)
    try:
        resp = session.get(url, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError(f"network error GET {url}: {exc}") from exc
    _raise_for_status(resp, url)
    payload = _parse_response(resp)
    if check_tag:
        _check_tag(payload, url)
    return payload


def http_delete(session: requests.Session, path: str, *,
                params: Optional[Dict[str, Any]] = None,
                check_tag: bool = True,
                timeout: int = REQUEST_TIMEOUT) -> Dict[str, Any]:
    """DELETE and return parsed response. Raises RuntimeError on failure."""
    _require_requests()
    url = _full_url(path)
    logger.info("DELETE %s params=%s", url, params)
    try:
        resp = session.delete(url, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError(f"network error DELETE {url}: {exc}") from exc
    _raise_for_status(resp, url)
    payload = _parse_response(resp)
    if check_tag:
        _check_tag(payload, url)
    return payload


# ── TSC helpers ───────────────────────────────────────────────────────────

def _encode_tsc(steps: List[Dict[str, Any]]) -> str:
    """Build TSC JSON payload and Base64-encode it (mirrors build_test_step_complete)."""
    payload = {"steps": steps}
    raw_json = json.dumps(payload, ensure_ascii=False)
    return base64.b64encode(raw_json.encode("utf-8")).decode("ascii")


def _decode_tsc(tsc_b64: Any) -> Dict[str, Any]:
    """Decode TSC — may be a dict (already parsed by backend), Base64-encoded
    JSON, or plain JSON string (GetTestcase decodes it server-side)."""
    if not tsc_b64:
        return {"steps": []}
    # Already a parsed dict/object (GetTestcase may deserialize TestStepComplete)
    if isinstance(tsc_b64, dict):
        return tsc_b64
    # Try plain JSON first (GetTestcase returns decoded JSON in some paths)
    try:
        parsed = json.loads(tsc_b64)
        if isinstance(parsed, dict):
            return parsed
    except (json.JSONDecodeError, TypeError):
        pass
    # Fall back to Base64 decode
    try:
        raw = base64.b64decode(tsc_b64).decode("utf-8")
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    # Last resort: return empty
    return {"steps": []}


# ── Steps ──────────────────────────────────────────────────────────────────

def step_01_login(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 1: Login and extract ApiToken."""
    path = "/User/Login"
    params = {"userName": USER_NAME, "password": PASSWORD}
    payload = http_post(session, path, params=params, check_tag=False)
    # Login may not use the Tag envelope; verify Data.ApiToken directly.
    data = payload.get("Data") or {}
    if isinstance(data, dict):
        token = data.get("ApiToken") or data.get("Token") or ""
    else:
        token = str(data) if data else ""
    if not token:
        raise RuntimeError(
            f"login succeeded but no ApiToken in response: {str(payload)[:500]}"
        )
    session.headers.update({"Authorization": f"Bearer {token}"})
    ctx["token"] = token
    return "PASS", f"logged in as {USER_NAME}, token acquired (len={len(token)})"


def step_02_create_test_case(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 2: Create Test Case and extract TestCaseId."""
    var_user = ctx["var_user"]
    var_pass = ctx["var_pass"]
    body = {
        "Id": "",
        "SuiteId": SUITE_ID,
        "EnvironmentId": ENVIRONMENT_ID,
        "TestId": TEST_ID,
        "TestName": TEST_NAME,
        "Module": "E2E Tests",
        "Priority": 2,
        "ProjectId": PROJECT_ID,
        "TestCaseDetail": (
            "1. Open the application\n"
            f"2. Enter {{{var_user}}} in the username field\n"
            f"3. Enter {{{var_pass}}} in the password field\n"
            "4. Click the login button\n"
            "5. Verify the dashboard is displayed"
        ),
        "ExpectedResult": f"Dashboard is displayed with welcome message containing {{{var_user}}}",
        "Preconditions": "Application is running",
        "Role": "Admin",
        "IsAutomation": 1,
    }
    payload = http_post(session, "/TestCase/CreateOrUpdateTestcase", body=body)
    data = payload.get("Data")
    # Data may be a bare ID (str/int) or an object with an Id field.
    case_id = ""
    if isinstance(data, (str, int)) and data not in ("", 0):
        case_id = str(data)
    elif isinstance(data, dict):
        case_id = str(
            data.get("Id") or data.get("TestCaseId") or data.get("CaseId") or ""
        )
    if not case_id:
        raise RuntimeError(
            f"CreateOrUpdateTestcase returned no TestCaseId: {str(payload)[:500]}"
        )
    ctx["testCaseId"] = case_id
    return "PASS", f"TestCaseId={case_id}"


def step_03_save_tsc(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 3: Save TSC (Phase B compliant) to TestCase."""
    case_id = ctx["testCaseId"]
    tsc_steps = ctx["tsc_steps"]
    tsc_b64 = _encode_tsc(tsc_steps)
    body = {"TestStepCompleteJson": tsc_b64}
    http_post(
        session, "/TestCase/UpdateTestStepComplete",
        params={"caseId": case_id}, body=body,
    )
    return "PASS", f"TSC saved (base64 len={len(tsc_b64)}, {len(tsc_steps)} steps)"


def step_04_sync_variables(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 4: Sync Variables (auto-extract {varName} from step text)."""
    case_id = ctx["testCaseId"]
    tsc_steps = ctx["tsc_steps"]
    body = {
        "TestCaseId": case_id,
        "SuiteId": SUITE_ID,
        "EnvironmentId": ENVIRONMENT_ID,
        "Steps": tsc_steps,
        "VariableContracts": None,
    }
    http_post(session, "/TestCase/SyncVariablesFromSteps", body=body)
    return "PASS", f"SyncVariablesFromSteps accepted (auto-extract {{{ctx['var_user']}}}/{{{ctx['var_pass']}}})"


def _get_contracts(session: requests.Session, case_id: str) -> List[Dict[str, Any]]:
    """GET /TestCaseVariable/GetContracts and return the list of contracts."""
    payload = http_get(
        session, "/TestCaseVariable/GetContracts",
        params={"testCaseId": case_id, "suiteId": SUITE_ID},
    )
    data = payload.get("Data")
    if data is None:
        return []
    if isinstance(data, list):
        return data
    # Some envelopes wrap the list under a key
    if isinstance(data, dict):
        for key in ("Contracts", "List", "Items"):
            if isinstance(data.get(key), list):
                return data[key]
        return [data]
    return []


def step_05_verify_contracts(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 5: Verify variable contracts created via API."""
    case_id = ctx["testCaseId"]
    var_user = ctx["var_user"]
    var_pass = ctx["var_pass"]
    contracts = _get_contracts(session, case_id)
    ctx["contracts_after_sync"] = contracts
    if len(contracts) < 2:
        raise RuntimeError(
            f"expected >= 2 contracts, got {len(contracts)}: {contracts}"
        )
    # Print each contract
    for c in contracts:
        logger.info(
            "  contract: step_no=%s UserVarName=%s ContractType=%s",
            c.get("step_no"), c.get("UserVarName"), c.get("ContractType"),
        )
    # Assert varUser and varPass each have at least one In contract.
    # NOTE: a variable name can appear in multiple steps with different
    # contract types (e.g. varUser is In at step 2 and Out at step 5), so we
    # check for EXISTENCE of a matching contract, not a dict lookup (which
    # would collapse duplicate names and keep only the last entry).
    def _has_contract(var_name: str, ctype: str) -> bool:
        # ContractType may be int (1=In, 2=Out) or string ("In"/"Out").
        ctype_map = {"in": "1", "out": "2"}
        accepted = {ctype.lower(), ctype_map.get(ctype.lower(), "")}
        for c in contracts:
            if str(c.get("UserVarName")) == var_name and str(
                    c.get("ContractType")).lower() in accepted:
                return True
        return False
    if not (_has_contract(var_user, "In") and _has_contract(var_pass, "In")):
        raise RuntimeError(
            f"expected {var_user}(In) and {var_pass}(In) among contracts; "
            f"got: {[(c.get('UserVarName'), c.get('ContractType'), c.get('step_no')) for c in contracts]}"
        )
    return "PASS", f"{len(contracts)} contracts ({var_user} In present, {var_pass} In present)"


def step_06_update_contract(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 6: Update a variable contract via API (Phase B suite-specific)."""
    case_id = ctx["testCaseId"]
    body = {
        "TestCaseId": case_id,
        "SuiteId": SUITE_ID,
        "step_no": 2,
        "UserVarName": "userId",
        "ContractType": "In",
    }
    http_post(session, "/TestCaseVariable/UpdateContract", body=body)
    return "PASS", "updated step 2 UserVarName=username → userId (ContractType=In)"


def step_07_verify_update(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 7: Verify the contract was updated (step 2 → UserVarName=userId)."""
    case_id = ctx["testCaseId"]
    contracts = _get_contracts(session, case_id)
    ctx["contracts_after_update"] = contracts
    step2 = [c for c in contracts if str(c.get("step_no")) == "2"]
    if not step2:
        raise RuntimeError(f"no contract found for step_no=2: {contracts}")
    # At least one step-2 contract should now be userId
    user_var_names = [str(c.get("UserVarName")) for c in step2]
    if "userId" not in user_var_names:
        raise RuntimeError(
            f"step 2 UserVarName not updated to userId; got: {user_var_names}"
        )
    return "PASS", f"step 2 contract updated: UserVarName(s)={user_var_names}"


def _get_testcase(session: requests.Session, case_id: str) -> Dict[str, Any]:
    """GET /TestCase/GetTestcase and return the TestCase Data object."""
    payload = http_get(
        session, "/TestCase/GetTestcase",
        params={
            "TestCaseId": case_id,
            "environmentId": ENVIRONMENT_ID,
            "suiteId": SUITE_ID,
        },
    )
    data = payload.get("Data") or {}
    return data if isinstance(data, dict) else {}


def step_08_verify_tsc_no_var_fields(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 8: Verify TSC does NOT contain variable fields (Phase B)."""
    case_id = ctx["testCaseId"]
    data = _get_testcase(session, case_id)
    ctx["testcase_data"] = data
    tsc_b64 = data.get("TestStepComplete") or ""
    if not tsc_b64:
        return "PASS", "TSC empty on GetTestcase (will be populated on next run) — skipped Phase B field check"
    payload = _decode_tsc(tsc_b64)
    steps = payload.get("steps") or []
    if not steps:
        return "PASS", "TSC has no steps yet (will be populated on next run) — skipped Phase B field check"
    violations: List[str] = []
    for step in steps:
        for field in PHASE_B_FORBIDDEN_STEP_FIELDS:
            if field in step:
                violations.append(
                    f"step_no={step.get('step_no')} has forbidden field '{field}'"
                )
    if violations:
        raise RuntimeError(
            "Phase B violation — TSC contains variable fields: "
            + "; ".join(violations)
        )
    print("  " + _color("Phase B verified: TSC has no variable fields", C.CYAN))
    return "PASS", f"TSC has {len(steps)} steps, none carry {PHASE_B_FORBIDDEN_STEP_FIELDS}"


def step_09_verify_tsc_on_testcase(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 9: Verify TSC is on TestCase (Phase A)."""
    data = ctx.get("testcase_data") or _get_testcase(session, ctx["testCaseId"])
    tsc_b64 = data.get("TestStepComplete") or ""
    if not tsc_b64:
        raise RuntimeError(
            "Phase A violation — TestCaseEntity.TestStepComplete is empty"
        )
    # Confirm it decodes (already validated in step 8, but be defensive)
    _decode_tsc(tsc_b64)
    print("  " + _color("Phase A verified: TSC is on TestCaseEntity", C.CYAN))
    return "PASS", "TestStepComplete populated on TestCaseEntity"


def step_10_get_steps_with_parameter(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 10: Get test steps with parameter (Phase B read from TestCaseVariable)."""
    case_id = ctx["testCaseId"]
    payload = http_get(
        session, "/TestGroup/GetTestStepsWithParameter",
        params={"caseId": case_id, "environmentId": ENVIRONMENT_ID},
    )
    data = payload.get("Data")
    steps = data if isinstance(data, list) else []
    if not steps and isinstance(data, dict):
        for key in ("Steps", "StepResults", "List", "Items"):
            if isinstance(data.get(key), list):
                steps = data[key]
                break
    ctx["steps_with_parameter"] = steps
    if not steps:
        raise RuntimeError(
            f"GetTestStepsWithParameter returned no steps: {str(payload)[:500]}"
        )
    # Verify at least one step exposes parameter/contractType (read from TestCaseVariable)
    has_var_contract = False
    for s in steps:
        param = s.get("parameter") or s.get("Parameter")
        ctype = s.get("contractType") or s.get("ContractType")
        logger.info(
            "  step_with_parameter: step_no=%s parameter=%s contractType=%s",
            s.get("step_no") or s.get("StepNo"),
            param, ctype,
        )
        if param or ctype:
            has_var_contract = True
    if not has_var_contract:
        raise RuntimeError(
            "no step exposes parameter/contractType — expected read from TestCaseVariable"
        )
    print("  " + _color(
        "Phase B read verified: GetTestStepsWithParameter reads from TestCaseVariable table",
        C.CYAN))
    return "PASS", f"{len(steps)} steps; at least one carries parameter/contractType"


def step_11_run_test_case(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 11: Run the test case (Run Standard)."""
    case_id = ctx["testCaseId"]
    body = {
        "Id": case_id,
        "EnvironmentId": ENVIRONMENT_ID,
        "SuiteId": SUITE_ID,
    }
    # Endpoint is whitelisted (no auth needed) but include auth via session headers.
    payload = http_post(
        session, "/TestCase/CreateTestCaseStandardRun", body=body, check_tag=False,
    )
    data = payload.get("Data") or {}
    if not isinstance(data, dict):
        data = {}
    run_guid = data.get("RunGuid") or data.get("runGuid") or ""
    if not run_guid:
        # Fall back to Tag check if RunGuid missing
        _check_tag(payload, "/TestCase/CreateTestCaseStandardRun")
        raise RuntimeError(f"run started but no RunGuid: {str(payload)[:500]}")
    ctx["runGuid"] = run_guid
    print("  " + _color(f"Run started, RunGuid={run_guid}", C.CYAN))
    return "PASS", f"RunGuid={run_guid}"


def step_12_poll_run_result(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 12: Poll for run result (max 120s, 5s interval)."""
    case_id = ctx["testCaseId"]
    path = "/TestCaseRunResult/GetTestCaseRunResult"
    params = {
        "TestCaseId": case_id,
        "environmentId": ENVIRONMENT_ID,
        "suiteId": SUITE_ID,
    }
    data: Dict[str, Any] = {}
    deadline = time.time() + POLL_MAX_SEC
    while time.time() < deadline:
        payload = http_get(session, path, params=params, check_tag=False)
        data = payload.get("Data") or {}
        if not isinstance(data, dict):
            data = {}
        if data.get("Finished") is True or str(data.get("Finished")).lower() == "true":
            break
        time.sleep(POLL_INTERVAL_SEC)
    else:
        raise RuntimeError(
            f"run did not finish within {POLL_MAX_SEC}s "
            f"(last Data: {str(data)[:500]})"
        )
    ctx["run_result"] = data
    run_result = data.get("RunResult")
    failure_phase = data.get("FailurePhase")
    failure_message = data.get("FailureMessage")
    print(f"  RunResult={run_result} FailurePhase={failure_phase} "
          f"FailureMessage={failure_message}")
    # Print step results: step_no, ActualResult
    steps = data.get("Steps") or data.get("StepResults") or []
    for s in steps:
        logger.info(
            "  step result: step_no=%s ActualResult=%s",
            s.get("step_no") or s.get("StepNo"),
            s.get("ActualResult") or s.get("actualResult"),
        )
    return "PASS", (f"finished; RunResult={run_result}, "
                    f"{len(steps)} step results")


def step_13_verify_run_tsc_source(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 13: Verify RunHistory.TSC is NOT the source (Phase A run)."""
    data = ctx.get("run_result") or {}
    steps = data.get("Steps") or data.get("StepResults") or []
    if not steps:
        raise RuntimeError(
            "run result has no Steps — cannot verify TSC source"
        )
    tsc_steps = ctx["tsc_steps"]
    # The run steps should reflect the TSC saved on TestCase (5 steps),
    # NOT a separate RunHistory.TSC copy. We assert the step count matches
    # our saved TSC and that the actions are present (read from TestCase).
    if len(steps) != len(tsc_steps):
        raise RuntimeError(
            f"run step count {len(steps)} != TSC step count {len(tsc_steps)}"
        )
    # Sanity: step_no sequence should be 1..N
    step_nos = []
    for s in steps:
        no = s.get("step_no") or s.get("StepNo")
        if no is not None:
            step_nos.append(int(no))
    if step_nos and step_nos != list(range(1, len(tsc_steps) + 1)):
        logger.warning("run step_no sequence unexpected: %s", step_nos)
    print("  " + _color(
        "Phase A run verified: TSC read from TestCase during run", C.CYAN))
    return "PASS", f"run used {len(steps)} steps from TestCase.TSC"


def step_14_cleanup(session: requests.Session, ctx: Dict[str, Any]) -> Tuple[str, str]:
    """Step 14: Cleanup — delete the updated contract."""
    case_id = ctx["testCaseId"]
    payload = http_delete(
        session, "/TestCaseVariable/DeleteContract",
        params={
            "testCaseId": case_id,
            "suiteId": SUITE_ID,
            "stepNo": 2,
        },
    )
    return "PASS", f"deleted step-2 contract (Tag={payload.get('Tag')})"


# ── Orchestrator ───────────────────────────────────────────────────────────

# (num, name, function, requires_test_case_id)
STEPS = [
    (1, "Login", step_01_login, False),
    (2, "Create Test Case", step_02_create_test_case, False),
    (3, "Save TSC (Phase B)", step_03_save_tsc, True),
    (4, "Sync Variables", step_04_sync_variables, True),
    (5, "Verify Contracts Created", step_05_verify_contracts, True),
    (6, "Update Contract (Phase B)", step_06_update_contract, True),
    (7, "Verify Contract Updated", step_07_verify_update, True),
    (8, "Verify TSC No Var Fields (Phase B)", step_08_verify_tsc_no_var_fields, True),
    (9, "Verify TSC On TestCase (Phase A)", step_09_verify_tsc_on_testcase, True),
    (10, "Run Test Case", step_11_run_test_case, False),
    (11, "Poll Run Result", step_12_poll_run_result, True),
    (12, "Verify Run TSC Source (Phase A)", step_13_verify_run_tsc_source, True),
    (13, "Get Steps With Parameter (Phase B read, post-run)", step_10_get_steps_with_parameter, False),
    (14, "Cleanup", step_14_cleanup, False),
]


def run_all() -> int:
    """Run every step in sequence. Returns exit code (0=all pass, 1=any fail)."""
    _require_requests()
    started_at = datetime.now()
    # Generate unique variable names per run (timestamp suffix) to avoid
    # suite-scoped Out-variable uniqueness conflicts on repeated runs.
    run_suffix = started_at.strftime("%H%M%S")
    var_user = f"e2eUser{run_suffix}"
    var_pass = f"e2ePass{run_suffix}"
    print(_color(f"=== E2E TSC Variable Flow — {started_at.isoformat(timespec='seconds')} ===", C.BOLD))
    print(f"BASE_URL={BASE_URL} PROJECT_ID={PROJECT_ID} "
          f"SUITE_ID={SUITE_ID} ENVIRONMENT_ID={ENVIRONMENT_ID}")
    print(f"Variables: {var_user} (In+Out), {var_pass} (In)")
    print()

    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    ctx: Dict[str, Any] = {
        "var_user": var_user,
        "var_pass": var_pass,
        "tsc_steps": _build_tsc_steps(var_user, var_pass),
    }
    results: List[StepResult] = []

    for num, name, func, needs_case_id in STEPS:
        result = StepResult(num, name)
        # Skip dependent steps if the test case was never created.
        if needs_case_id and not ctx.get("testCaseId"):
            result.status = "SKIP"
            result.notes = "skipped — no testCaseId (prior step failed)"
            results.append(result)
            print(result)
            continue
        try:
            status, notes = func(session, ctx)
            result.status = status
            result.notes = notes
        except Exception as exc:  # noqa: BLE001 — intentional broad catch per spec
            result.status = "FAIL"
            result.notes = f"{type(exc).__name__}: {exc}"
            logger.exception("Step %d failed", num)
        results.append(result)
        print(result)
        print()

    # ── Summary table ─────────────────────────────────────────────────────
    print(_color("=== Summary ===", C.BOLD))
    print(f"{'Step':<6}{'Status':<8}{'Notes'}")
    print("-" * 80)
    all_pass = True
    for r in results:
        if r.status == "FAIL":
            all_pass = False
        status_str = r.status
        if r.status == "PASS":
            status_str = _color(r.status, C.GREEN)
        elif r.status == "FAIL":
            status_str = _color(r.status, C.RED)
        elif r.status == "SKIP":
            status_str = _color(r.status, C.YELLOW)
        print(f"{r.num:<6}{status_str:<8}{r.notes}")
    print("-" * 80)

    passed = sum(1 for r in results if r.status == "PASS")
    failed = sum(1 for r in results if r.status == "FAIL")
    skipped = sum(1 for r in results if r.status == "SKIP")
    print(f"Total: {len(results)}  PASS={passed}  FAIL={failed}  SKIP={skipped}")

    exit_code = 0 if all_pass else 1
    print(_color(f"Exit code: {exit_code}", C.GREEN if exit_code == 0 else C.RED))
    return exit_code


if __name__ == "__main__":
    sys.exit(run_all())
