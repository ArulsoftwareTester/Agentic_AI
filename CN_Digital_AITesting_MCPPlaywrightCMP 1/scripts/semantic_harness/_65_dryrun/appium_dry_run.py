"""Appium dry-run — Stage 6 validation (app platform branch).

Spec ``adapt-appium-to-harness`` Task 5 (design doc: 决策 7 + G7). The Web
dry_run_engine is a "pre-compiled Playwright script + virtual DOM" mock
(dry_run_engine.py L3-29) — mobile steps cannot compile there. App cases
instead get a SMOKE execution through the real 12-action chain:
``appium_executor.execute_intent`` against an Appium server.

Per case: one Appium session → per step IntentHint → intent conversion
(``appium_intent_adapter.hint_to_appium_intent``) → ``execute_intent`` →
step results recorded. Failure paths keep the executor's built-in
``failure_artifacts`` (screenshot + page_source) and pass them through to
the report.

No-device default path: server resolution is 显式 > ``FAKE_APPIUM_URL`` >
``APPIUM_SERVER_URL`` > ``http://127.0.0.1:4723`` (same order as the Task 6
precheck / Task 3 census). A batch-level ``GET /status`` probe runs once per
distinct server URL; unreachable → every case against that server is marked
"environment unavailable" (``failed_stage="session_create"`` +
``environment_unavailable=True``) — NON-BLOCKING, mirroring the precheck's
``skipped`` philosophy: the pipeline never hangs or aborts on a dead server.

Report isomorphism (design doc 决策 7): the returned payload has the SAME
top-level keys as ``DryRunReport.to_dict()`` (dry_run_engine.py L129-150) so
``dry_run_report.json`` stays one homogeneous document; case entries carry
the Web fields (case_name/passed/failed_stage/failed_step/root_cause/
intent_hints/script_results/mock_run_result) plus the documented app-branch
markers ``execution_engine: "appium"`` and ``server_url``. App entries keep
FULL step-level detail even when passed (the Web engine trims passed entries
to ``{case_name, passed}`` — app entries double as 12-verb smoke evidence).
Per-case failure is non-blocking, aligned with the Web dry-run semantics
(failed cases are dropped later by case_importer).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_APPIUM_SERVER_URL = "http://127.0.0.1:4723"
#: Per-intent HTTP budget (design doc Task 7 risk table: "每 intent 10s").
SESSION_TIMEOUT_SEC = 10.0

#: Mobile hint action vocabulary (mobile prompt ACTION VOCABULARY table) —
#: used ONLY to synthesize a fallback hint for steps without an embedded
#: intent_hint; unknown words fail loudly in the adapter.
_MOBILE_ACTION_WORDS = (
    "click", "submit", "fill", "clear", "navigate", "deep_link", "verify",
    "scroll", "scroll_to_element", "drag", "back", "home", "press_keycode",
    "long_press",
)

#: dry_run_report.json top-level keys (isomorphic with DryRunReport.to_dict).
_WEB_REPORT_KEYS = (
    "total_cases", "passed", "failed", "rejected_by_template_gap",
    "rejected_by_mock_run", "failures", "template_gaps", "snapshot_path",
    "snapshot_framework", "duration_sec", "case_results",
)


def resolve_appium_server_url() -> str:
    """Resolve the Appium server URL: FAKE_APPIUM_URL > APPIUM_SERVER_URL >
    default (same order as the Task 6 precheck / Task 3 census — FAKE wins
    so no-device fake-server mode is reachable even when a real
    APPIUM_SERVER_URL is also configured)."""
    return (
        os.environ.get("FAKE_APPIUM_URL", "").strip()
        or os.environ.get("APPIUM_SERVER_URL", "").strip()
        or DEFAULT_APPIUM_SERVER_URL
    )


def _import_appium_chain():
    """Import the executor chain from src/appium_server (defensive path
    fallback, same pattern as appium_census._import_rest_client)."""
    try:
        from appium_server.appium_executor import execute_intent
        from appium_server.appium_intent_adapter import (
            AppiumIntentMappingError,
            hint_to_appium_intent,
        )
        from appium_server.appium_rest_client import AppiumRestClient
        return execute_intent, AppiumIntentMappingError, hint_to_appium_intent, AppiumRestClient
    except ImportError:
        import sys
        from pathlib import Path

        src_root = Path(__file__).resolve().parents[3] / "src"
        if str(src_root) not in sys.path:
            sys.path.insert(0, str(src_root))
        from appium_server.appium_executor import execute_intent
        from appium_server.appium_intent_adapter import (
            AppiumIntentMappingError,
            hint_to_appium_intent,
        )
        from appium_server.appium_rest_client import AppiumRestClient
        return execute_intent, AppiumIntentMappingError, hint_to_appium_intent, AppiumRestClient


def _default_capabilities(platform_num: int) -> Dict[str, Any]:
    """Default W3C capabilities, mirroring appium_manager._create_driver
    (1 = Android uiautomator2 lowercase, 2 = iOS XCUITest). Fake-server mode
    ignores capabilities entirely."""
    if platform_num == 2:
        return {"platformName": "iOS", "automationName": "XCUITest"}
    return {"platformName": "Android", "automationName": "uiautomator2"}


def _fallback_hint(step: Dict[str, Any]) -> Dict[str, Any]:
    """Synthesize a minimal hint for a step without an embedded intent_hint.

    First token of the action text must be a mobile vocabulary verb
    ("scroll up" → action=scroll, label=up); anything else is returned
    verbatim as the action so the adapter raises a LOUD unknown-word error
    that carries the offending step text.
    """
    text = str(step.get("action") or "").strip()
    first, _, rest = text.partition(" ")
    if first.lower() in _MOBILE_ACTION_WORDS:
        return {
            "action": first.lower(),
            "label": rest.strip() or str(step.get("label") or ""),
        }
    return {"action": text}


def _case_appium_config(case: Dict[str, Any]) -> Dict[str, Any]:
    """Per-case Appium overrides (design doc 决策 2: case["appium"] =
    {platform_num, capabilities, server_url, package}). Absent → batch
    defaults."""
    raw = case.get("appium")
    return raw if isinstance(raw, dict) else {}


class _ServerProbe:
    """Batch-level GET /status probe with a per-URL verdict cache — a dead
    server costs ONE probe total, not one per case."""

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self._cache: Dict[str, Tuple[bool, str]] = {}

    async def probe(self, server_url: str) -> Tuple[bool, str]:
        if server_url in self._cache:
            return self._cache[server_url]
        import httpx

        url = f"{server_url.rstrip('/')}/status"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as http:
                resp = await http.get(url)
        except Exception as exc:  # noqa: BLE001 — connect/timeout → unreachable
            result = (False, f"{type(exc).__name__}: {exc}")
        else:
            result = (
                (True, "") if resp.status_code == 200
                else (False, f"HTTP {resp.status_code}: {resp.text[:200]}")
            )
        self._cache[server_url] = result
        return result


def _is_connection_error(exc: BaseException) -> bool:
    """True when the exception means "server unreachable" (connect error /
    timeout) rather than "server responded with an error" (AppiumRestError
    carries a status code — the server is alive)."""
    from appium_server.appium_rest_client import AppiumRestError

    return not isinstance(exc, AppiumRestError)


def _environment_unavailable_entry(
    case: Dict[str, Any], server_url: str, detail: str,
) -> Dict[str, Any]:
    """"Environment unavailable" case result — non-blocking, structurally
    complete (task requirement: 不卡死、报告结构完整)."""
    return {
        "case_name": case.get("case_name", "<unknown>"),
        "passed": False,
        "failed_stage": "session_create",
        "failed_step": None,
        "root_cause": f"appium_server_unreachable: {detail}",
        "intent_hints": {},
        "script_results": {},
        "mock_run_result": {
            "passed": False, "steps_total": len(case.get("steps") or []),
            "steps_executed": 0, "skipped": [], "engine": "appium",
            "server_url": server_url,
        },
        "execution_engine": "appium",
        "server_url": server_url,
        "environment_unavailable": True,
    }


def mobile_dry_run_cases(
    cases: List[Dict[str, Any]],
    *,
    project: str = "",
    server_url: str = "",
    platform_num: int = 1,
    capabilities: Optional[Dict[str, Any]] = None,
    package: str = "",
    intent_timeout: float = SESSION_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """Smoke-run app cases through the 12-action chain (Stage 6 app branch).

    Args:
        cases: App cases (is_app_case) with per-step ``intent_hint`` (mobile
            vocabulary) — the chained resolved file's shape.
        project: Project name (logging only).
        server_url: Explicit Appium server; empty → resolve_appium_server_url().
        platform_num: Batch default 1 = Android / 2 = iOS (per-case
            ``appium.platform_num`` overrides).
        capabilities: Batch-default extra W3C capabilities (per-case
            ``appium.capabilities`` merges on top).
        package: Batch-default Android package for deep_link steps.
        intent_timeout: Per-intent HTTP budget in seconds.

    Returns:
        dry_run_report payload — same top-level keys as
        ``DryRunReport.to_dict()`` plus ``execution_engine: "appium"``.
        NEVER raises for per-case problems (non-blocking contract): mapping
        failures → ``failed_stage="intent_map"``, session failures →
        ``"session_create"`` (with ``environment_unavailable=True`` when the
        server is unreachable), execution failures → ``"execute"`` with the
        executor's ``failure_artifacts`` passed through.
    """
    execute_intent, mapping_error, hint_to_intent, rest_client = _import_appium_chain()
    t0 = time.time()
    batch_server = (server_url or "").strip() or resolve_appium_server_url()
    probe = _ServerProbe(timeout=intent_timeout)

    async def _run_all() -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for case in cases:
            case_cfg = _case_appium_config(case)
            case_server = (
                str(case_cfg.get("server_url") or "").strip() or batch_server
            )
            case_platform = int(case_cfg.get("platform_num") or platform_num)
            case_caps = {
                **_default_capabilities(case_platform),
                **(capabilities or {}),
                **(case_cfg.get("capabilities") or {}),
            }
            case_package = str(case_cfg.get("package") or package)
            reachable, detail = await probe.probe(case_server)
            if not reachable:
                # Environment issue, non-blocking — one probe per URL, every
                # case against it marked without any session attempt.
                logger.error(
                    "[AppiumDryRun] server unreachable at %s (%s) — case %r "
                    "marked environment-unavailable (set FAKE_APPIUM_URL for "
                    "no-device runs)", case_server, detail,
                    case.get("case_name", ""),
                )
                results.append(
                    _environment_unavailable_entry(case, case_server, detail)
                )
                continue
            results.append(await _dry_run_one_case(
                case,
                server_url=case_server,
                platform_num=case_platform,
                capabilities=case_caps,
                package=case_package,
                intent_timeout=intent_timeout,
                execute_intent=execute_intent,
                mapping_error=mapping_error,
                hint_to_intent=hint_to_intent,
                rest_client=rest_client,
            ))
        return results

    case_results = asyncio.run(_run_all())

    failures: List[Dict[str, Any]] = []
    passed = 0
    for cr in case_results:
        if cr.get("passed"):
            passed += 1
            continue
        failures.append({
            "case_name": cr.get("case_name", ""),
            "failed_stage": cr.get("failed_stage", ""),
            "failed_step": cr.get("failed_step"),
            "root_cause": cr.get("root_cause", ""),
        })
    failed = len(case_results) - passed
    duration = time.time() - t0
    logger.info(
        "[AppiumDryRun] project=%s server=%s — %d/%d passed (%.1fs)",
        project, batch_server, passed, len(case_results), duration,
    )
    return {
        "total_cases": len(case_results),
        "passed": passed,
        "failed": failed,
        "rejected_by_template_gap": 0,
        "rejected_by_mock_run": failed,
        "failures": failures,
        "template_gaps": [],
        "snapshot_path": "",
        "snapshot_framework": "",
        "duration_sec": duration,
        "case_results": case_results,
        "execution_engine": "appium",
    }


async def _dry_run_one_case(
    case: Dict[str, Any],
    *,
    server_url: str,
    platform_num: int,
    capabilities: Dict[str, Any],
    package: str,
    intent_timeout: float,
    execute_intent,
    mapping_error,
    hint_to_intent,
    rest_client,
) -> Dict[str, Any]:
    """Smoke-run ONE case: session → per-step intent map + execute → result.

    Stage contract (design doc 决策 7): ``failed_stage ∈ {intent_map,
    session_create, execute}``. Steps stop at the first execution failure
    (same first-failure semantics as the Web mock runner).
    """
    case_name = case.get("case_name", "")
    entry: Dict[str, Any] = {
        "case_name": case_name,
        "passed": False,
        "failed_stage": "",
        "failed_step": None,
        "root_cause": "",
        "intent_hints": {},
        "script_results": {},
        "mock_run_result": {},
        "execution_engine": "appium",
        "server_url": server_url,
    }
    skipped: List[int] = []

    # ── 1) intent mapping (loud on unknown words, per-case containment) ──
    planned: List[Tuple[int, str, Dict[str, Any]]] = []
    steps = case.get("steps") or []
    for pos, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            continue
        raw_step_no = step.get("step_no") or pos
        try:
            step_no = int(raw_step_no)
        except (TypeError, ValueError):
            step_no = pos
        hint = step.get("intent_hint")
        if not isinstance(hint, dict) or not str(hint.get("action") or "").strip():
            hint = _fallback_hint(step)
        entry["intent_hints"][step_no] = hint
        try:
            intent = hint_to_intent(hint, platform_num=platform_num, package=package)
        except mapping_error as exc:
            entry["failed_stage"] = "intent_map"
            entry["failed_step"] = step_no
            entry["root_cause"] = f"step {step_no}: {exc}"
            entry["mock_run_result"] = {
                "passed": False, "steps_total": len(steps),
                "steps_executed": 0, "skipped": skipped, "engine": "appium",
                "server_url": server_url,
            }
            return entry
        if intent is None:
            # navigate without url = launch-to-home: the session entry
            # already reaches the app (design doc G1 mapping table).
            skipped.append(step_no)
            entry["script_results"][step_no] = {
                "step_no": step_no, "action": "deep_link", "skipped": True,
                "reason": "launch_to_home (navigate without url)",
            }
            continue
        planned.append((step_no, str(intent["action"]), intent))

    # ── 2) session (environment-unreachable already probed batch-level) ──
    try:
        client = await rest_client.create_session(
            server_url, capabilities, timeout=intent_timeout,
        )
    except Exception as exc:  # noqa: BLE001 — AppiumRestError / connect errors
        unreachable = _is_connection_error(exc)
        entry["failed_stage"] = "session_create"
        entry["root_cause"] = (
            f"appium_server_unreachable: {exc}" if unreachable
            else f"session_create_failed: {exc}"
        )
        if unreachable:
            # Marker only on the genuinely-unreachable path — a rejected
            # session (server alive) is a case failure, not an environment issue.
            entry["environment_unavailable"] = True
        entry["mock_run_result"] = {
            "passed": False, "steps_total": len(steps),
            "steps_executed": 0, "skipped": skipped, "engine": "appium",
            "server_url": server_url,
        }
        return entry

    try:
        # ── 3) execute the planned steps (first failure stops the case) ──
        executed = 0
        for step_no, action, intent in planned:
            # The adapter's default element wait can exceed this per-intent
            # budget; cap it so a missing element fails inside execute_intent
            # (with failure_artifacts) instead of as an opaque budget timeout.
            if isinstance(intent.get("wait"), (int, float)):
                intent["wait"] = min(float(intent["wait"]), intent_timeout / 2)
            try:
                result = await asyncio.wait_for(
                    execute_intent(client, intent), timeout=intent_timeout,
                )
            except asyncio.TimeoutError:
                result = {
                    "success": False,
                    "error": f"intent timeout after {intent_timeout}s",
                }
            entry["script_results"][step_no] = {"step_no": step_no, "action": action, **result}
            if result.get("success"):
                executed += 1
                continue
            entry["failed_stage"] = "execute"
            entry["failed_step"] = step_no
            entry["root_cause"] = (
                f"step {step_no} ({action}) failed: {result.get('error', '')}"
            )
            entry["mock_run_result"] = {
                "passed": False, "steps_total": len(planned),
                "steps_executed": executed, "skipped": skipped,
                "engine": "appium", "server_url": server_url,
            }
            return entry

        entry["passed"] = True
        entry["mock_run_result"] = {
            "passed": True, "steps_total": len(planned),
            "steps_executed": executed, "skipped": skipped,
            "engine": "appium", "server_url": server_url,
        }
        return entry
    finally:
        try:
            await client.delete_session()
        except Exception as exc:  # noqa: BLE001 — cleanup best-effort
            logger.warning(
                "[AppiumDryRun] delete_session failed for case %r: %s",
                case_name, exc,
            )
