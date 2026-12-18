import asyncio
import contextlib
import glob
import json
import os
import time
from typing import Optional
import requests
from src.config.app_config import AppConfig
from src.log import setup_logger
from src.mcp_server import playwright_mcp, oneforma_business_mcp, oneforma_mcp, ups_mcp, ups_business_mcp, intune_mcp, intune_business_mcp, flow_mcp, flow_business_mcp, wcx_mcp, wcx_business_mcp, centrifuge_mcp, centrifuge_business_mcp, testing_coworker_mcp, testing_coworker_business_mcp
# P-Fix-VerifyHashRegistry (2026-09-09): verify_executor is otherwise imported
# lazily (first verify run), so its __verify__ hash registration never happened
# at startup and /api/template_hash missed verify-template edits — the backend
# FastPath kept matching stale cached verify capabilities. Import eagerly so
# the hash registry covers verify_runtime.py.tpl from process start.
from src.mcp_server.verify_engine import verify_executor  # noqa: F401
from starlette.applications import Starlette
from starlette.routing import Mount, Route
from starlette.responses import JSONResponse
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from src.fast_api.playwright_api import app as fastapi_app
import uvicorn

logger = setup_logger(log_level="INFO")

# P9 CORS: allow the Vite dev server (5173) and the static HelperManifest HTML page
# to call /api2/helper-manifest. Without this, the browser blocks the cross-origin
# GET from localhost:5173 to localhost:8002 with "No 'Access-Control-Allow-Origin'
# header is present" — see V8 spec diagnostics 2026-07-21.
ALLOWED_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://172.16.23.252:5173",
]

# ─── audit_dom JSON log cleanup (keep 1 day) ──────────────────────────────
AUDIT_DOM_RETENTION_SECONDS = 24 * 3600  # 1 day
AUDIT_DOM_CLEANUP_INTERVAL = 6 * 3600    # run every 6 hours

def cleanup_audit_dom_logs():
    """Delete logs/audit-dom-*.json older than 1 day. Safe to call anytime."""
    log_dir = os.path.join(os.getcwd(), "logs")
    if not os.path.isdir(log_dir):
        return
    pattern = os.path.join(log_dir, "audit-dom-*.json")
    cutoff = time.time() - AUDIT_DOM_RETENTION_SECONDS
    removed = 0
    for fpath in glob.glob(pattern):
        try:
            if os.path.getmtime(fpath) < cutoff:
                os.remove(fpath)
                removed += 1
        except OSError:
            pass
    if removed:
        logger.info(f"audit_dom cleanup: removed {removed} files older than 1 day")

async def _audit_dom_cleanup_loop():
    """Background task: periodic cleanup every 6 hours."""
    while True:
        try:
            cleanup_audit_dom_logs()
        except Exception as e:
            logger.warning(f"audit_dom cleanup loop error: {e}")
        await asyncio.sleep(AUDIT_DOM_CLEANUP_INTERVAL)

@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
    async with contextlib.AsyncExitStack() as stack:
        try:
            # Startup: clean old audit_dom logs immediately
            cleanup_audit_dom_logs()
            # P-Fix-ProjectRegistration: Validate all registered projects have scan_profile files
            # and all DB projects are in URL pattern registry.
            # Reference: Case 失败诊断 SOP感想 #2
            _validate_project_registration()
            # P7 (v6 Spec): Auto-generate helper_manifest.json at MCP startup.
            # All project executor modules are imported above (via src.mcp_server
            # import chain), so every .py.tpl template is registered. The manifest
            # is dev-time documentation only — runtime path is unaffected. Write
            # failures are logged but never block startup.
            # Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P7 (L407-475)
            _write_helper_manifest()
            # P8 (v6 Spec): Auto-generate test_impact_map.json at MCP startup.
            # Queries backend (CapabilityLearned + Project + TestCase tables) and
            # maps helper/template/four_tuple → affected case_ids. Like the P7
            # manifest, this is dev-time documentation only — runtime path is
            # unaffected. Write failures are logged but never block startup.
            # Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P8 (L478-557)
            _write_test_impact_map()
            # P-TemplateFingerprints: validate template consistency at startup.
            # Must run AFTER all executor modules imported (ExecutorBase subclasses
            # registered) but BEFORE MCP accepts first case request. On mismatch,
            # sets _FORCE_INLINE_FALLBACK=True (observability-only — helper
            # injection is NOT affected; refresh snapshot.json fingerprints).
            # Spec: harness-alignment-with-script-externalization-and-routing
            try:
                from src.mcp_server.helper_bundle import run_startup_fingerprint_check
                from pathlib import Path as _Path
                _projects_dir = _Path(__file__).parent / "src" / "mcp_server" / "projects"
                _known_projects = [
                    d.name for d in _projects_dir.iterdir()
                    if d.is_dir() and not d.name.startswith("_")
                ]
                run_startup_fingerprint_check(_known_projects)
            except Exception as _e:
                logger.warning(f"[FingerprintCheck] startup check failed: {_e}")
            # Background: periodic cleanup every 6h
            cleanup_task = asyncio.create_task(_audit_dom_cleanup_loop())
            stack.callback(cleanup_task.cancel)
            await stack.enter_async_context(playwright_mcp.session_manager.run())
            await stack.enter_async_context(oneforma_business_mcp.session_manager.run())
            await stack.enter_async_context(oneforma_mcp.session_manager.run())
            await stack.enter_async_context(ups_mcp.session_manager.run())
            await stack.enter_async_context(ups_business_mcp.session_manager.run())
            await stack.enter_async_context(intune_mcp.session_manager.run())
            await stack.enter_async_context(intune_business_mcp.session_manager.run())
            await stack.enter_async_context(flow_mcp.session_manager.run())
            await stack.enter_async_context(flow_business_mcp.session_manager.run())
            await stack.enter_async_context(wcx_mcp.session_manager.run())
            await stack.enter_async_context(wcx_business_mcp.session_manager.run())
            await stack.enter_async_context(centrifuge_mcp.session_manager.run())
            await stack.enter_async_context(centrifuge_business_mcp.session_manager.run())
            # Phase M: Testing Coworker MCP instances (project=testing_coworker routing)
            await stack.enter_async_context(testing_coworker_mcp.session_manager.run())
            await stack.enter_async_context(testing_coworker_business_mcp.session_manager.run())
            from src.appium_server import mcp_tools as mobile_agent_tools
            if mobile_agent_tools.enabled():
                await stack.enter_async_context(mobile_agent_tools.runtime())
            yield
        except Exception as e:
            logger.exception(f"Lifespan 异常: {e}")


def _validate_project_registration():
    """P-Fix-ProjectRegistration: Validate project registration at startup.
    Checks:
    1. Each project in _PROJECT_URL_PATTERNS has a scan_profile yaml file
    2. (Optional) Each project's templates directory exists
    Logs warning for missing files but does not block startup.
    Reference: Case 失败诊断 SOP感想 #2 — centrifuge_pricing was reported as
    GapType=3 (unregistered) because project routing was incomplete.
    """
    try:
        from src.mcp_server.config_loader import _PROJECT_URL_PATTERNS
        from pathlib import Path

        config_base = Path(__file__).parent / "config" / "scan_profiles"
        missing_profiles = []
        for project_name in _PROJECT_URL_PATTERNS.keys():
            if project_name == "default":
                continue
            profile_file = config_base / f"{project_name}.yaml"
            if not profile_file.exists():
                missing_profiles.append(project_name)

        if missing_profiles:
            logger.warning(
                f"[ProjectRegistration] Projects with URL patterns but missing scan_profile yaml: "
                f"{missing_profiles}. These projects will fail at runtime."
            )
        else:
            logger.info(
                f"[ProjectRegistration] All {len(_PROJECT_URL_PATTERNS)} projects have scan_profile files. OK."
            )
    except Exception as e:
        logger.warning(f"[ProjectRegistration] Validation failed (non-fatal): {e}")

def _write_helper_manifest():
    """P7 (v6 Spec): Generate helper_manifest.json at MCP startup.

    Delegates to ``template_base.write_helper_manifest()`` which scans every
    loaded ``.py.tpl`` file and produces a JSON manifest of helper
    definitions, references, duplicates, and dead code. The manifest is
    dev-time documentation only — runtime path is unaffected.

    Write failures are logged but never block MCP startup (manifest is
    dev-time documentation; runtime path is unaffected).

    Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P7 (L407-475)
    """
    try:
        from src.mcp_server.template_base import write_helper_manifest
        write_helper_manifest()
    except Exception as e:
        logger.warning(f"[P7] helper_manifest.json generation failed (non-fatal): {e}")

def _write_test_impact_map():
    """P8 (v6 Spec): Generate test_impact_map.json at MCP startup.

    Delegates to ``template_base.write_test_impact_map()`` which queries the
    backend (CapabilityLearned + Project + TestCase tables) and produces a
    JSON map of helper/template/four_tuple → affected case_ids. The map is
    dev-time documentation only — runtime path is unaffected.

    Called immediately after :func:`_write_helper_manifest` so the P7
    manifest is already on disk when this runs (in case future versions
    want to read it back, though we pass it in-memory via function call).
    Write failures are logged but never block MCP startup.

    Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P8 (L478-557)
    """
    try:
        from src.mcp_server.template_base import write_test_impact_map
        write_test_impact_map()
    except Exception as e:
        logger.warning(f"[P8] test_impact_map.json generation failed (non-fatal): {e}")


# ── harness-artifact DB-read helpers (fallback to local file) ──────────────


def _resolve_project_id_from_slug(project_slug: str) -> int:
    """Resolve project slug to project_id via C# backend API.

    GET /api/Project/GetBySlug?slug=testing_coworker
    Returns 0 if not found or API unreachable. Non-blocking: callers treat
    0 as "skip DB, use local file". Uses the same backend base URL as
    db_persistence (AppConfig.UPLOAD_SERVER_URL) and the standard C# BLL
    response envelope ({"Tag", "Message", "Data"}).
    """
    if not project_slug:
        return 0
    try:
        import httpx  # type: ignore[import-untyped]

        base_url = "http://localhost:5001"
        try:
            base_url = AppConfig.UPLOAD_SERVER_URL.rstrip("/")
        except Exception:
            pass

        url = f"{base_url}/api/Project/GetBySlug"
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(url, params={"slug": project_slug})
            if resp.status_code != 200:
                return 0
            data = resp.json()
            tag = data.get("Tag", 0)
            if tag != 1:
                return 0
            payload = data.get("Data")
            if isinstance(payload, dict):
                pid = payload.get("Id") or payload.get("id") or payload.get("ProjectId")
                try:
                    return int(pid) if pid is not None else 0
                except (TypeError, ValueError):
                    return 0
            try:
                return int(payload)
            except (TypeError, ValueError):
                return 0
    except Exception as e:
        logger.warning(
            f"_resolve_project_id_from_slug failed (slug={project_slug}): {e}"
        )
        return 0


def _fetch_canonical_file_from_db(project_id: int, file_name: str) -> Optional[str]:
    """Fetch canonical file content from DB via C# backend API.

    GET /api/Harness/GetCanonicalFile?projectId=X&fileName=Y
    Returns None if not found or API unreachable. Non-blocking: callers
    treat None as "DB miss, fall back to local file". Mirrors the
    _post_canonical_file write path (same Harness controller, same base URL).
    """
    if not project_id or not file_name:
        return None
    try:
        import httpx  # type: ignore[import-untyped]

        base_url = "http://localhost:5001"
        try:
            base_url = AppConfig.UPLOAD_SERVER_URL.rstrip("/")
        except Exception:
            pass

        url = f"{base_url}/api/Harness/GetCanonicalFile"
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                url, params={"projectId": project_id, "fileName": file_name}
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            tag = data.get("Tag", 0)
            if tag != 1:
                return None
            payload = data.get("Data")
            if isinstance(payload, str):
                return payload or None
            if isinstance(payload, dict):
                for k in ("Content", "content", "data", "Data"):
                    v = payload.get(k)
                    if isinstance(v, str) and v:
                        return v
            return None
    except Exception as e:
        logger.warning(
            f"_fetch_canonical_file_from_db failed "
            f"(project_id={project_id}, file_name={file_name}): {e}"
        )
        return None


# Task 2 (spec visualize-complex-scenario-process): P71 narrative-journey
# approval endpoint. Module-level (not nested in run_mcp_server) so unit
# tests can exercise the real handler without starting uvicorn; the route
# itself is registered inside run_mcp_server before Mount("/api").
async def narrative_journey_approve_endpoint(request):
    """POST /api/harness/narrative-journey/approve — P71 approval panel.

    Body: {"project": str, "candidate_id": str, "approve": bool}.
    Auth: header X-Harness-Token must equal env HARNESS_TOKEN, read at
    request time (never import time). Fail closed: HARNESS_TOKEN unset or
    empty → 401 "HARNESS_TOKEN not configured on server"; header missing
    or mismatched → 401 "unauthorized". draft.json missing/corrupt → 422;
    unknown candidate_id → 404; success → 200 with the updated candidates
    list. Approval logic is shared with the CLI via set_candidate_approval
    (approve/revert are idempotent by design).
    """
    # ── 1. Token auth, fail closed ─────────────────────────────────────
    import hmac  # constant-time compare; local import keeps the handler self-contained
    expected = (os.environ.get("HARNESS_TOKEN") or "").strip()
    if not expected:
        return JSONResponse(
            {"error": "HARNESS_TOKEN not configured on server"},
            status_code=401,
        )
    provided = request.headers.get("X-Harness-Token", "")
    if not provided or not hmac.compare_digest(
        provided.encode("utf-8"), expected.encode("utf-8")
    ):
        return JSONResponse({"error": "unauthorized"}, status_code=401)

    # ── 2. Body validation ─────────────────────────────────────────────
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "request body must be valid JSON"}, status_code=400,
        )
    if not isinstance(body, dict):
        return JSONResponse(
            {"error": "request body must be a JSON object"}, status_code=400,
        )
    project = str(body.get("project") or "").strip()
    candidate_id = str(body.get("candidate_id") or "").strip()
    approve = body.get("approve")
    if not project or not candidate_id or not isinstance(approve, bool):
        return JSONResponse(
            {"error": "body requires project (str), candidate_id (str), "
                      "approve (bool)"},
            status_code=400,
        )

    # ── 3. Approval via the shared CLI/endpoint core ───────────────────
    try:
        import sys
        _here = os.path.dirname(os.path.abspath(__file__))
        _scripts_dir = os.path.join(_here, "scripts")
        if _scripts_dir not in sys.path:
            sys.path.insert(0, _scripts_dir)
        from semantic_harness._72_diagnosis.narrative_journey_candidates import (
            CandidateNotFoundError,
            DraftUnreadableError,
            set_candidate_approval,
        )
        candidates = set_candidate_approval(project, candidate_id, approve)
    except DraftUnreadableError as exc:
        return JSONResponse(
            {"error": f"narrative journey draft unreadable: {exc}"},
            status_code=422,
        )
    except CandidateNotFoundError:
        return JSONResponse({"error": "candidate not found"}, status_code=404)
    except Exception as exc:
        logger.error(f"narrative_journey_approve_endpoint failed: {exc}")
        return JSONResponse({"error": str(exc)}, status_code=500)
    return JSONResponse({"candidates": candidates})


# ─── Task 5.1 (spec reflect-ontology-ai-first-dimensions): Delta Run trigger
# channel ────────────────────────────────────────────────────────────────────
# Minimal POST wrapper around scripts/ops/delta_run.py (Task 4 thin
# orchestrator). No generic script/pipeline trigger endpoint existed (the
# .NET HarnessController runs cases via its own service layer; the other
# main.py POST endpoints are in-process only), hence this pair.
# Dry-run (execute=false) completes in seconds → synchronous result.
# --execute runs the canary+pool chain for hours → detached background
# thread; status is read via GET /api/harness/delta-run/status?project=
# which serves notes/<project>/harness/_delta_run_report.json once written.

_DELTA_RUN_PROCS = {}  # project slug → live Popen of the --execute launch


def _delta_run_report_path(project: str) -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "notes", project, "harness",
                        "_delta_run_report.json")


def _delta_run_parse_estimate(output: str) -> dict:
    """Parse delta_run.py stdout — affected count / report as-of / steps."""
    import re
    affected = None
    m = re.search(r"^affected cases:\s*(\d+)\s*$", output, re.MULTILINE)
    if m:
        affected = int(m.group(1))
    as_of = None
    m = re.search(r"^report as-of:\s*(.+)$", output, re.MULTILINE)
    if m:
        as_of = m.group(1).strip()
    steps = []
    cur = None
    for line in output.splitlines():
        m = re.match(r"^step (\d+): (.+)$", line)
        if m:
            cur = {"label": m.group(2).strip(), "command": ""}
            steps.append(cur)
            continue
        m = re.match(r"^\s+\$ (.+)$", line)
        if m and cur is not None:
            cur["command"] = m.group(1).strip()
    return {"affected_cases": affected, "as_of": as_of,
            "planned_steps": steps}


def _delta_run_write_report(project: str, mode: str, execute: bool,
                            started_at: str, exit_code: int, output: str,
                            running: bool) -> dict:
    report = {
        "project": project,
        "mode": mode,
        "execute": execute,
        "running": running,
        "started_at": started_at,
        "finished_at": "" if running else time.strftime("%Y-%m-%dT%H:%M:%S"),
        **_delta_run_parse_estimate(output),
        "output_tail": output[-8000:],
        "exit_code": exit_code,
    }
    path = _delta_run_report_path(project)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    return report


async def delta_run_endpoint(request):
    """POST /api/harness/delta-run — Task 5.1 trigger channel (spec
    reflect-ontology-ai-first-dimensions). Runs scripts/ops/delta_run.py.

    Body: {"project": str, "mode": "rerun-affected"|"regen-delta",
           "execute": bool, "canary"?: int (default 3)}.
    execute=false → synchronous dry-run (seconds): returns the estimate
    (affected case count / report as-of / planned commands) and writes the
    report file. execute=true → background launch (canary+pool can take
    hours): returns {"started": true}; poll the status endpoint. The UI
    NEVER calls this automatically — execution requires explicit confirm.
    """
    import re
    import subprocess
    import sys
    import threading

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "request body must be valid JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse(
            {"error": "request body must be a JSON object"}, status_code=400)
    project = str(body.get("project") or "").strip()
    mode = str(body.get("mode") or "").strip()
    execute = body.get("execute")
    canary = body.get("canary", 3)
    # Security: path-traversal guard — project lands under notes/.
    if not re.match(r"^[a-zA-Z0-9_\-]+$", project):
        return JSONResponse(
            {"error": "invalid project — only [a-zA-Z0-9_-] allowed"},
            status_code=400)
    if mode not in ("rerun-affected", "regen-delta"):
        return JSONResponse(
            {"error": "mode must be 'rerun-affected' or 'regen-delta'"},
            status_code=400)
    if not isinstance(execute, bool):
        return JSONResponse(
            {"error": "execute (bool) is required"}, status_code=400)
    try:
        canary = int(canary)
    except (TypeError, ValueError):
        return JSONResponse({"error": "canary must be an integer"},
                            status_code=400)

    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "scripts", "ops", "delta_run.py")
    if not os.path.isfile(script):
        return JSONResponse(
            {"error": f"delta_run.py not found: {script}"}, status_code=500)
    # Fail fast with the actionable message (delta_run.py exits 1 on the
    # same condition) — a clean 422 beats parsing stderr in the UI.
    impact = os.path.join(here, "notes", project, "harness",
                          "change_impact_report.json")
    if not os.path.isfile(impact):
        return JSONResponse(
            {"error": (
                f"change_impact_report.json not found: notes/{project}/harness/"
                " — run the pipeline source_probe stage (run_pipeline) or "
                "change_detector first")},
            status_code=422)

    cmd = [sys.executable, script, "--project", project, "--mode", mode,
           "--canary", str(canary)] + (["--execute"] if execute else [])
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S")

    if not execute:
        try:
            proc = subprocess.run(cmd, cwd=here, capture_output=True,
                                  timeout=180)
        except subprocess.TimeoutExpired:
            return JSONResponse(
                {"error": "delta_run dry-run timed out after 180s"},
                status_code=500)
        output = (proc.stdout or b"").decode("utf-8", errors="replace")
        err = (proc.stderr or b"").decode("utf-8", errors="replace")
        if err.strip():
            output += f"\n[stderr]\n{err}"
        if proc.returncode != 0:
            return JSONResponse(
                {"error": f"delta_run.py exited {proc.returncode}",
                 "output_tail": output[-4000:]},
                status_code=500)
        report = _delta_run_write_report(project, mode, execute, started_at,
                                         proc.returncode, output,
                                         running=False)
        return JSONResponse(report)

    # --execute: long-running → detached background thread, non-blocking.
    live = _DELTA_RUN_PROCS.get(project)
    if live is not None and live.poll() is None:
        return JSONResponse(
            {"error": "a delta-run execute is already running for this project",
             "project": project},
            status_code=409)
    proc = subprocess.Popen(cmd, cwd=here, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    _DELTA_RUN_PROCS[project] = proc

    def _reap() -> None:
        output = ""
        try:
            out, _ = proc.communicate()
            output = (out or b"").decode("utf-8", errors="replace")
        except Exception as e:
            logger.error(f"delta-run execute reap failed: {e}")
            output = f"[reap error] {e}"
        finally:
            rc = proc.returncode if proc.returncode is not None else -1
            _delta_run_write_report(project, mode, True, started_at, rc,
                                    output, running=False)
            _DELTA_RUN_PROCS.pop(project, None)

    threading.Thread(target=_reap, daemon=True,
                     name=f"delta-run-{project}").start()
    return JSONResponse({
        "started": True,
        "project": project,
        "mode": mode,
        "canary": canary,
        "report": f"notes/{project}/harness/_delta_run_report.json",
        "note": ("launched in background — live results follow the canary "
                 "pool in the .NET suite UI; status via "
                 f"GET /api/harness/delta-run/status?project={project}"),
    })


async def delta_run_status_endpoint(request):
    """GET /api/harness/delta-run/status?project= — Task 5.1 companion read.

    Returns {"running": true} while a background --execute is in flight;
    the report JSON (notes/<project>/harness/_delta_run_report.json) once
    written; 404 when no run has happened yet.
    """
    import re
    project = request.query_params.get("project", "").strip()
    if not re.match(r"^[a-zA-Z0-9_\-]+$", project):
        return JSONResponse(
            {"error": "invalid project — only [a-zA-Z0-9_-] allowed"},
            status_code=400)
    proc = _DELTA_RUN_PROCS.get(project)
    if proc is not None and proc.poll() is None:
        return JSONResponse({"project": project, "running": True})
    path = _delta_run_report_path(project)
    if not os.path.isfile(path):
        return JSONResponse(
            {"error": f"no delta-run report yet (expected: {path})"},
            status_code=404)
    try:
        with open(path, encoding="utf-8") as fh:
            report = json.load(fh)
    except Exception as e:
        logger.error(f"delta_run_status_endpoint read failed: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)
    report["running"] = False
    return JSONResponse(report)


def run_mcp_server():
    # P9 (v6 Spec): Helper Manifest Visualization route.
    # Serves the merged P7+P8 JSON payload on port 8002 alongside MCP mounts
    # so the frontend can call ``http://localhost:8002/api2/helper-manifest``.
    # Uses ``/api2`` prefix to avoid conflicting with the existing
    # ``Mount("/api", app=playwright_mcp.streamable_http_app())`` MCP mount.
    # The handler is a thin Starlette wrapper that delegates to the shared
    # ``build_helper_manifest_response`` builder in manifest.api.
    async def helper_manifest_endpoint(request):
        from src.mcp_server.manifest.api import build_helper_manifest_response
        return JSONResponse(build_helper_manifest_response())

    async def helper_manifest_refresh_endpoint(request):
        # P9 refresh: re-scan all project templates and rewrite helper_manifest.json
        # on disk, then return the fresh manifest payload. Allows the frontend
        # "Refresh" button to pick up template edits without restarting MCP.
        # See V8 spec diagnostics 2026-07-21.
        from src.mcp_server.template_base import write_helper_manifest
        from src.mcp_server.manifest.api import build_helper_manifest_response
        try:
            write_helper_manifest()
        except Exception as e:
            logger.warning(f"[P9 refresh] write_helper_manifest failed (non-fatal): {e}")
        return JSONResponse(build_helper_manifest_response())

    # P9: Serve the helper-manifest visualization HTML page.
    # Page is a static asset that fetches /api2/helper-manifest at runtime.
    # Read at request-time (not module-load) so file edits take effect on
    # browser refresh without MCP restart.
    async def helper_manifest_page(request):
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        html_path = os.path.join(here, "static", "helper-manifest.html")
        try:
            with open(html_path, "r", encoding="utf-8") as f:
                html = f.read()
            from starlette.responses import HTMLResponse
            return HTMLResponse(html)
        except FileNotFoundError:
            from starlette.responses import HTMLResponse
            return HTMLResponse(
                "<h3>helper-manifest.html not found</h3>"
                f"<p>Expected at: {html_path}</p>",
                status_code=404)

    # P-Fix-RootCause (2026-08-05): template_hash endpoint.
    # The backend (OrchestratorMcpService.GetTemplateHashAsync) derives the
    # FastAPI base URL from the playwright MCP endpoint (e.g.
    # http://localhost:8002/api/mcp → http://localhost:8002) and calls
    # GET /api/template_hash on port 8002. But the MCP Server (Starlette)
    # never registered this route — it only existed on the FastAPI app
    # (port 8000) which is never started by main(). This caused 404 →
    # template_hash=WILDCARD → FastPath treats all records as wildcards →
    # every step falls back to LLM routing (10x slower, no sediment).
    #
    # Fix: register /api/template_hash directly on the Starlette app.
    # MUST be listed BEFORE Mount("/api", ...) so Starlette's path matching
    # hits this Route first (Mount("/api") would otherwise swallow the path).
    async def template_hash_endpoint(request):
        try:
            from src.mcp_server.template_base import (
                get_current_template_hash,
                list_registered_templates,
            )
            return JSONResponse({
                "status": "ok",
                "template_hash": get_current_template_hash(),
                "registered_templates": [
                    {"context": ctx, "hash": h}
                    for ctx, h in list_registered_templates()
                ],
            })
        except Exception as e:
            logger.error(f"template_hash_endpoint failed: {e}")
            return JSONResponse(
                {"status": "error", "template_hash": "", "error": str(e)},
                status_code=500,
            )

    # Phase 4: Lightweight health-check endpoint for PreFlight probes.
    # The backend AutoJob (PostTestCaseToAIAgentJob.PreFlightCheckAsync)
    # probes MCP connectivity before each case. Previously it hit
    # /api2/helper-manifest which reads 383KB files + iterates 266 helpers
    # on every request — under concurrent load this exceeded the 3s timeout.
    # This endpoint returns instantly with no file I/O.
    async def health_check_endpoint(request):
        return JSONResponse({"status": "ok", "service": "mcp"})

    # P-Fix-RoutingKnowledge (spec B1): /api/diagnosis/routing-fix endpoint.
    # Bridges harness-time routing knowledge to runtime HealRouter. The harness
    # knowledge base at scripts/semantic_harness/_80_heal/executor_routing_knowledge.py
    # encodes the action+target_type -> executor routing matrix plus
    # error-pattern -> fix-suggestion rules, produced at harness-pipeline time.
    # At runtime, the C# HealRouter (OrchestratorStepExecutor) can call this
    # endpoint when a step fails with a routing-class error (e.g.
    # "Select not found (label=...)" or "Unsupported target type for select
    # action: menu_item") to retrieve a concrete fix target (which file/layer
    # to patch) instead of misdiagnosing the failure as a locator bug (Class C).
    # Per spec B1: do not duplicate the knowledge at runtime — read it from the
    # single source of truth in the harness.
    async def routing_fix_endpoint(request):
        error_message = request.query_params.get("error_message")
        project = request.query_params.get("project", "")
        if not error_message:
            return JSONResponse(
                {"suggestion": None, "error": "error_message query parameter is required"},
                status_code=400,
            )
        try:
            import sys
            _here = os.path.dirname(os.path.abspath(__file__))
            _scripts_dir = os.path.join(_here, "scripts")
            if _scripts_dir not in sys.path:
                sys.path.insert(0, _scripts_dir)
            from semantic_harness._80_heal.executor_routing_knowledge import suggest_routing_fix
            suggestion = suggest_routing_fix(error_message, project)
            return JSONResponse({
                "suggestion": suggestion,
                "error_message": error_message,
                "project": project,
            })
        except ImportError as e:
            logger.warning(f"routing_fix_endpoint ImportError: {e}")
            return JSONResponse(
                {"suggestion": None, "error": "executor_routing_knowledge module not available"},
            )
        except Exception as e:
            logger.error(f"routing_fix_endpoint failed: {e}")
            return JSONResponse(
                {"suggestion": None, "error_message": error_message, "project": project, "error": str(e)},
                status_code=500,
            )

    async def harness_artifact_read_endpoint(request):
        """Phase 4 Task 4.1: Read harness-internal artifact JSON for drill-down.

        GET /api/harness-artifact/read?project={project}&artifact={artifact_name}
        Reads notes/{project}/harness/{artifact_name} and returns the JSON content.
        Handles missing file (404) and large files (truncate to 50KB + note).

        This enables the Home Report drill-down: developers can click on any
        harness-internal artifact (ontology_gap_report.json, dry_run_report.json,
        failure_classification_report.json, etc.) and see its contents without
        manually navigating the file system.
        """
        from pathlib import Path
        from urllib.parse import unquote
        project = request.query_params.get("project", "").strip()
        artifact = request.query_params.get("artifact", "").strip()

        if not project or not artifact:
            return JSONResponse(
                {"error": "Both 'project' and 'artifact' query params are required"},
                status_code=400,
            )

        # Security: prevent path traversal — only allow alphanumeric + _ - . in artifact name
        import re
        if not re.match(r'^[a-zA-Z0-9_\-\.]+\.json$', artifact):
            return JSONResponse(
                {"error": "Invalid artifact name — only alphanumeric, _ - . and .json suffix allowed"},
                status_code=400,
            )

        # ── 1. Try DB first (via C# backend API) ───────────────────────────
        # spec: harness-artifact DB-read with local fallback. DB read is
        # non-blocking — any failure silently falls back to the local file.
        db_content = None
        source = "local"
        try:
            project_id = _resolve_project_id_from_slug(project)
            if project_id > 0:
                db_content = _fetch_canonical_file_from_db(project_id, artifact)
                # Task 6.1 (spec add-dual-mode-principle-and-fix-harness-data):
                # DB-stored empty payloads (whitespace-only, "", "[]", "{}")
                # must NOT shadow a newer local file — treat them as a DB miss
                # (db_content=None) so the local fallback below still runs.
                if db_content is not None:
                    _usable = False
                    _stripped = db_content.strip()
                    if _stripped:
                        try:
                            _parsed = json.loads(_stripped)
                            _usable = _parsed not in ("", [], {})
                        except (json.JSONDecodeError, ValueError):
                            _usable = False
                    if not _usable:
                        logger.info(
                            f"harness_artifact_read_endpoint: DB content for "
                            f"{project}/{artifact} is empty/invalid — treated "
                            f"as DB miss, falling back to local file"
                        )
                        db_content = None
                if db_content:
                    source = "db"
        except Exception as e:
            logger.warning(
                f"harness_artifact_read_endpoint DB read failed "
                f"(non-blocking, fallback to local): {e}"
            )
            db_content = None

        # ── 2. Fallback to local file ────────────────────────────────────
        if db_content is None:
            scripts_dir = os.environ.get("HARNESS_SCRIPTS_DIR", "")
            if scripts_dir:
                harness_root = Path(scripts_dir)
            else:
                harness_root = Path(__file__).resolve().parent

            # notes/{project}/harness/{artifact}
            artifact_path = harness_root / "notes" / project / "harness" / artifact

            if not artifact_path.exists():
                # ── 3. Both DB and local miss → 404 ─────────────────────
                return JSONResponse(
                    {"error": f"Artifact not found in DB or local: notes/{project}/harness/{artifact}",
                     "project": project, "artifact": artifact},
                    status_code=404,
                )
            try:
                content = artifact_path.read_text(encoding="utf-8")
                file_size = artifact_path.stat().st_size
            except Exception as e:
                logger.error(f"harness_artifact_read_endpoint local read failed: {e}")
                return JSONResponse(
                    {"error": str(e), "project": project, "artifact": artifact},
                    status_code=500,
                )
        else:
            content = db_content
            file_size = len(content.encode("utf-8"))

        # ── Build response (truncate + JSON pretty-print) ────────────────
        try:
            # Task 5 (spec visualize-complex-scenario-process): `full=1` opts
            # out of the 50KB preview truncation. The journey modal needs the
            # complete generated_cases_v2_resolved.json; a hard 10MB ceiling
            # keeps the response bounded. Default (no full=1) is unchanged.
            full_requested = request.query_params.get("full", "").strip() in ("1", "true")
            max_size = 10_000_000 if full_requested else 50000
            truncated = False
            if len(content) > max_size:
                content = content[:max_size]
                truncated = True
            # Try to parse as JSON for pretty-printing
            try:
                parsed = json.loads(content)
                return JSONResponse({
                    "project": project,
                    "artifact": artifact,
                    "content": parsed,
                    "source": source,
                    "truncated": truncated,
                    "size_bytes": file_size,
                })
            except json.JSONDecodeError:
                # Not valid JSON — return as text
                return JSONResponse({
                    "project": project,
                    "artifact": artifact,
                    "content": content,
                    "source": source,
                    "truncated": truncated,
                    "size_bytes": file_size,
                    "content_type": "text",
                })
        except Exception as e:
            logger.error(f"harness_artifact_read_endpoint failed: {e}")
            return JSONResponse(
                {"error": str(e), "project": project, "artifact": artifact},
                status_code=500,
            )

    # P-RoutingCoverage: /api2/routing-coverage endpoint.
    # Serves routing_coverage_matrix.json + routing_coverage_gaps.json from
    # notes/{project}/harness/ so the frontend can visualize which
    # (context, action, target_type) tuples are supported by templates vs
    # which appear in cases but are missing (gaps).
    # Spec: harness-alignment-with-script-externalization-and-routing
    async def routing_coverage_endpoint(request):
        from src.mcp_server.routing_coverage.api import build_routing_coverage_response
        project = request.query_params.get("project")
        return JSONResponse(build_routing_coverage_response(project=project))

    # Task 1 (Phase P1, spec add-journey-e2e-cases-project-overview-verdict-
    # taxonomy): read-only per-case verdict annotations. Joins the ops report
    # ledger (notes/{project}/harness/task6_final_ledger.json full-project,
    # falling back to task9_final_ledger.json role batch) against the DB
    # latest run row per case — join key = (caseId, history_id); annotation
    # only when the report's history_id equals the DB history_id (stale
    # reports from batch re-runs never annotate). No DB schema change.
    # Registered under /api2 alongside helper-manifest / routing-coverage
    # (read-only, unauthenticated, port 8002).
    async def verdict_annotations_endpoint(request):
        from src.mcp_server.verdict_annotations.api import (
            build_verdict_annotations_response,
        )
        project = request.query_params.get("project")
        raw_project_id = request.query_params.get("project_id")
        project_id: Optional[int] = None
        if raw_project_id:
            try:
                project_id = int(raw_project_id)
            except ValueError:
                return JSONResponse(
                    {"error": "project_id must be a numeric id",
                     "project_id": raw_project_id},
                    status_code=400,
                )
        if not project and not project_id:
            return JSONResponse(
                {"error": "query parameter 'project' (slug) or 'project_id' "
                          "(numeric) is required"},
                status_code=400,
            )
        try:
            return JSONResponse(
                build_verdict_annotations_response(
                    project=project, project_id=project_id,
                )
            )
        except Exception as e:
            logger.error(f"verdict_annotations_endpoint failed: {e}")
            return JSONResponse(
                {"error": str(e), "project": project,
                 "project_id": project_id},
                status_code=500,
            )

    # Task 5 (Phase P5, spec add-journey-e2e-cases-project-overview-verdict-
    # taxonomy): read-only project overview. Loads the packaged
    # notes/{project}/harness/project_overview.json produced by
    # scripts/semantic_harness/_95_project_overview/packager.py (five blocks:
    # page inventory + writability, role×page permission matrix, coverage
    # map, verdict pass-rate breakdown, writable/blocked page-pairs).
    # Missing package → report_found:false, never fabricated. Registered
    # under /api2 alongside verdict-annotations (read-only, port 8002).
    async def project_overview_endpoint(request):
        from src.mcp_server.project_overview.api import (
            build_project_overview_response,
        )
        project = request.query_params.get("project")
        raw_project_id = request.query_params.get("project_id")
        project_id: Optional[int] = None
        if raw_project_id:
            try:
                project_id = int(raw_project_id)
            except ValueError:
                return JSONResponse(
                    {"error": "project_id must be a numeric id",
                     "project_id": raw_project_id},
                    status_code=400,
                )
        if not project and not project_id:
            return JSONResponse(
                {"error": "query parameter 'project' (slug) or 'project_id' "
                          "(numeric) is required"},
                status_code=400,
            )
        try:
            return JSONResponse(
                build_project_overview_response(
                    project=project, project_id=project_id,
                )
            )
        except Exception as e:
            logger.error(f"project_overview_endpoint failed: {e}")
            return JSONResponse(
                {"error": str(e), "project": project,
                 "project_id": project_id},
                status_code=500,
            )

    # Code Coverage endpoint (Code Coverage Spec Phase P2,
    # openspec/MCPPlaywright-CodeCoverage-Spec.md): read-only coverage
    # report. Loads the packaged notes/{project}/harness/code_coverage.json
    # produced by packager.py Phase P1 (page/element coverage summary,
    # per-page rows, uncovered elements, element_matching diagnostics,
    # trend). Missing package → report_found:false, never fabricated.
    # Registered under /api2 like project-overview (read-only, port 8002).
    async def code_coverage_endpoint(request):
        from src.mcp_server.code_coverage.api import (
            build_code_coverage_response,
        )
        project = request.query_params.get("project")
        raw_project_id = request.query_params.get("project_id")
        project_id: Optional[int] = None
        if raw_project_id:
            try:
                project_id = int(raw_project_id)
            except ValueError:
                return JSONResponse(
                    {"error": "project_id must be a numeric id",
                     "project_id": raw_project_id},
                    status_code=400,
                )
        if not project and not project_id:
            return JSONResponse(
                {"error": "query parameter 'project' (slug) or 'project_id' "
                          "(numeric) is required"},
                status_code=400,
            )
        try:
            return JSONResponse(
                build_code_coverage_response(
                    project=project, project_id=project_id,
                )
            )
        except Exception as e:
            logger.error(f"code_coverage_endpoint failed: {e}")
            return JSONResponse(
                {"error": str(e), "project": project,
                 "project_id": project_id},
                status_code=500,
            )

    # LLM Usage Status endpoint (Phase 1 spec:
    # integrate-llm-augmentation-into-pipeline).
    # Returns per-call-site LLM status consumed by the frontend "LLM Usage"
    # tab. Reads live state from the LlmUsageTracker singleton (set by
    # run_pipeline.py via set_pipeline_flags / record_call). When no
    # pipeline is running, all sites show "disabled". MUST be registered
    # before Mount("/api") so Starlette matches it here instead of being
    # swallowed by the MCP mount.
    async def llm_usage_status_endpoint(request):
        from src.mcp_server.llm_usage.api import build_llm_usage_status_response
        return JSONResponse(build_llm_usage_status_response())

    app = Starlette(
        routes=[
            # P-Fix-RootCause: /api/template_hash MUST be before Mount("/api")
            Route("/api/template_hash", template_hash_endpoint, methods=["GET"]),
            # P-Fix-RoutingKnowledge (spec B1): /api/diagnosis/routing-fix MUST
            # also be before Mount("/api") so Starlette matches it here instead
            # of being swallowed by the MCP mount.
            Route("/api/diagnosis/routing-fix", routing_fix_endpoint, methods=["GET"]),
            # Phase 4 Task 4.1: /api/harness-artifact/read — drill-down for
            # harness-internal artifacts. Reads notes/{project}/harness/{artifact}
            # and returns the JSON content. MUST be before Mount("/api").
            Route("/api/harness-artifact/read", harness_artifact_read_endpoint, methods=["GET"]),
            # Task 2 (spec visualize-complex-scenario-process): P71 narrative-
            # journey approval endpoint (X-Harness-Token auth, write channel
            # for the HarnessConsole approval panel). MUST be before
            # Mount("/api") so Starlette matches it here instead of being
            # swallowed by the MCP mount.
            Route(
                "/api/harness/narrative-journey/approve",
                narrative_journey_approve_endpoint,
                methods=["POST"],
            ),
            # P-RoutingCoverage: routing coverage visualization endpoint.
            Route("/api2/routing-coverage", routing_coverage_endpoint, methods=["GET"]),
            # Task 1 (Phase P1): read-only per-case verdict annotations
            # (report ledger ⋈ DB latest history row on (caseId, history_id)).
            Route("/api2/verdict-annotations", verdict_annotations_endpoint, methods=["GET"]),
            # Task 5 (Phase P5): read-only project overview (packaged JSON).
            Route("/api2/project-overview", project_overview_endpoint, methods=["GET"]),
            # Code Coverage Spec Phase P2: read-only code coverage (packaged JSON).
            Route("/api2/code-coverage", code_coverage_endpoint, methods=["GET"]),
            # LLM Usage Status: per-call-site LLM status for the frontend
            # "LLM Usage" tab. MUST be before Mount("/api") so Starlette
            # matches it here instead of being swallowed by the MCP mount.
            Route(
                "/api/harness/llm-usage-status",
                llm_usage_status_endpoint,
                methods=["GET"],
            ),
            # Task 5.1 (spec reflect-ontology-ai-first-dimensions): Delta Run
            # trigger channel — POST runs scripts/ops/delta_run.py (dry-run
            # synchronous / execute detached in a background thread), GET
            # status serves the report file. MUST be before Mount("/api") so
            # Starlette matches it here instead of being swallowed by the
            # MCP mount.
            Route(
                "/api/harness/delta-run",
                delta_run_endpoint,
                methods=["POST"],
            ),
            Route(
                "/api/harness/delta-run/status",
                delta_run_status_endpoint,
                methods=["GET"],
            ),
            Mount("/api", app=playwright_mcp.streamable_http_app()),
            Mount("/oneformabusiness", app=oneforma_business_mcp.streamable_http_app()),
            Mount("/oneforma", app=oneforma_mcp.streamable_http_app()),
            Mount("/ups", app=ups_mcp.streamable_http_app()),
            Mount("/upsbusiness", app=ups_business_mcp.streamable_http_app()),
            Mount("/intune", app=intune_mcp.streamable_http_app()),
            Mount("/intunebusiness", app=intune_business_mcp.streamable_http_app()),
            Mount("/flow", app=flow_mcp.streamable_http_app()),
            Mount("/flowbusiness", app=flow_business_mcp.streamable_http_app()),
            Mount("/wcx", app=wcx_mcp.streamable_http_app()),
            Mount("/wcxbusiness", app=wcx_business_mcp.streamable_http_app()),
            Mount("/centrifuge", app=centrifuge_mcp.streamable_http_app()),
            Mount("/centrifugebusiness", app=centrifuge_business_mcp.streamable_http_app()),
            # Phase M: Testing Coworker MCP mounts (project=testing_coworker routing)
            Mount("/testing_coworker", app=testing_coworker_mcp.streamable_http_app()),
            Mount("/testing_coworkerbusiness", app=testing_coworker_business_mcp.streamable_http_app()),
            # P9: REST endpoint for HelperManifest page (read-only, dev-time).
            Route("/api2/helper-manifest", helper_manifest_endpoint, methods=["GET"]),
            # Phase 4: Lightweight health-check for PreFlight probes (no file I/O).
            Route("/api2/health", health_check_endpoint, methods=["GET"]),
            # P9 refresh: POST endpoint re-scans templates and returns fresh manifest.
            # Used by the frontend "Refresh Manifest" button so template edits are
            # picked up without restarting MCP. See V8 spec diagnostics 2026-07-21.
            Route("/api2/helper-manifest/refresh", helper_manifest_refresh_endpoint, methods=["POST", "OPTIONS"]),
            # P9: HTML page for HelperManifest visualization (serves static html
            # that fetches /api2/helper-manifest at runtime).
            Route("/helper-manifest", helper_manifest_page, methods=["GET"]),
        ],
        middleware=[
            Middleware(
                CORSMiddleware,
                allow_origins=ALLOWED_CORS_ORIGINS,
                # POST needed for the narrative-journey approval endpoint
                # (Task 2, spec visualize-complex-scenario-process) called
                # cross-origin by the Vite dev frontend with X-Harness-Token
                # (covered by allow_headers below).
                allow_methods=["GET", "POST", "OPTIONS"],
                allow_headers=["*"],
                allow_credentials=False,
            ),
        ],
        lifespan=lifespan,
    )
    loop = asyncio.get_event_loop()  
    def handle_exception(_, context):
        logger.error(f"全局异步异常: {context.get('exception') or context['message']}")  
    loop.set_exception_handler(handle_exception)  
    try:  
        uvicorn.run(app, host="0.0.0.0", port=AppConfig.TC_PORT)  
    except Exception as e:  
        logger.exception(f"Uvicorn 服务异常退出: {e}")  
        os._exit(1)  

async def run_fastapi():
    config = uvicorn.Config(
        fastapi_app,
        host="0.0.0.0",
        port=8000,
        log_level="info"
    )
    server = uvicorn.Server(config)
    await server.serve()

def main():
    try:  
        run_mcp_server()  
    except Exception as e:  
        logger.exception(f"MCP 主服务异常退出: {e}")  
        os._exit(1)  


from apscheduler.schedulers.blocking import BlockingScheduler

# 调用接口获取可用的容器列表
def update_cloud_service_list():
    print("正在调用接口获取可用的容器列表")
    response = requests.get(AppConfig.CLOUD_SERVER_URL)
    response_data_json = json.loads(response.text)
    service_list = response_data_json['Data']
    print(f"完成调用接口获取可用的容器列表,AppConfig.SERVICE_LIST={service_list}")
    if not AppConfig.SERVICE_LIST:
        # 首次初始化
        AppConfig.SERVICE_LIST = service_list
    else:
        for screen in service_list:
            if not AppConfig.SERVICE_LIST.get(screen):
                AppConfig.SERVICE_LIST[screen] = []
            for service in service_list[screen]:
                config_service = [s for s in AppConfig.SERVICE_LIST[screen] if
                                  s["Name"] == service["Name"] and s["PublicIPAddress"] == service["PublicIPAddress"]]
                if len(config_service) == 0:
                    AppConfig.SERVICE_LIST[screen].append(service)

        copy_service_list = json.loads(json.dumps(AppConfig.SERVICE_LIST))
        for screen in copy_service_list:
            if not service_list.get(screen):
                service_list[screen] = []
            for service in copy_service_list[screen]:
                config_service = [s for s in service_list[screen] if s["Name"] == service["Name"] and s["PublicIPAddress"] == service["PublicIPAddress"]]
                if len(config_service) == 0:
                    delete_service_list = [s for s in AppConfig.SERVICE_LIST[screen] if s["Name"] == service["Name"] and s["PublicIPAddress"] == service["PublicIPAddress"]]
                    for delete_service in delete_service_list:
                        AppConfig.SERVICE_LIST[screen].remove(delete_service)


# 定时任务
def scheduler():
    # 1. 创建阻塞式调度器（适合单进程单线程场景，生产环境也可配置非阻塞式）
    scheduler = BlockingScheduler()

    scheduler.add_job(
        func=update_cloud_service_list,
        trigger="interval",
        seconds=60,  # 每 60 秒执行一次（支持：weeks、days、hours、minutes、milliseconds）
        args=(),
        executor="default",  # 使用默认线程池执行
        max_instances=1,  # 允许任务最大并发实例数（3.11.2 优化了并发控制）
    )
    scheduler.start()


if __name__ == "__main__":
    #scheduler()
    main()