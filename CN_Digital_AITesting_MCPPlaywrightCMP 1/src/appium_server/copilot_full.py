"""Full-case Copilot SDK agent runtime and progress bridge."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from . import llm_agent, mcp_agent, mcp_tools
from .copilot_agent_loop import CopilotAgentExecutor
from ..config.app_config import AppConfig

logger = logging.getLogger(__name__)
_BRIDGE = Path(__file__).resolve().parents[2] / "tools" / "copilot-synthetic" / "full-agent.js"
_PROJECT_GUIDANCE = Path(__file__).resolve().parents[2] / ".github" / "copilot-instructions.md"
_HOST_BROWSER_REQUIRED_TOOLS = {
    "playwright-mcp": {
        "browser_snapshot", "browser_navigate", "browser_click",
        "browser_fill_form", "browser_press_key", "browser_tabs",
    },
    "computer-mcp": {
        "computer_get_foreground_window", "computer_screenshot", "computer_click",
        "computer_type_text", "computer_press_key", "computer_scroll",
    },
}
_ENV_KEYS = {
    "PATH", "SystemRoot", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "USERPROFILE",
    "HOME", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH",
    "COPILOT_FULL_MODEL",
}



def _with_project_guidance(system: str) -> str:
    """Load the repository's mobile-agent rules into the SDK session explicitly.

    The SDK bridge uses an isolated temporary working directory and disables
    ambient instruction discovery, so repository instructions must be passed
    deliberately instead of being assumed to load from disk.
    """
    try:
        guidance = _PROJECT_GUIDANCE.read_text(encoding="utf-8").strip()
    except OSError as exc:
        logger.warning("Could not load mobile Copilot instructions: %s", exc)
        return system
    if not guidance:
        return system
    return (
        system.rstrip()
        + "\n\nTRUSTED MOBILE PROJECT INSTRUCTIONS\n"
        + guidance
        + "\n\nThe current user's complete test-case instructions control the requested actions. "
          "Apply project guidance without dropping or replacing any case step. The Copilot SDK "
          "session owns the continuous agent loop and chooses every next action. The Python host "
          "only executes a requested allowlisted MCP tool, returns a fresh observation, and records "
          "the agent's step report. Do not stop after one tool result or hand action selection back "
          "to the runner."
    )

class _Bridge:
    """JSON-lines transport; tool execution is delegated to MCP handlers."""

    def __init__(self, session_timeout_ms: int):
        self.process = None
        self.stderr_task = None
        self.stderr = bytearray()
        self.session_timeout_ms = session_timeout_ms

    async def _drain_stderr(self):
        while line := await self.process.stderr.readline():
            if line.startswith(b"[copilot-session] "):
                event = line.decode("utf-8", errors="replace").strip()
                logger.info("%s", event[:240])
            if len(self.stderr) < 16384:
                self.stderr.extend(line[:16384 - len(self.stderr)])

    async def _send(self, message: dict) -> None:
        if not self.process or self.process.returncode is not None:
            raise RuntimeError("Copilot SDK bridge is not running")
        self.process.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
        await self.process.stdin.drain()

    async def start(self, system: str, goal: str, tools: list[dict],
                    attachments: list[dict]):
        env = {key: value for key, value in os.environ.items() if key in _ENV_KEYS}
        self.process = await asyncio.create_subprocess_exec(
            "node", str(_BRIDGE), env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self.stderr_task = asyncio.create_task(self._drain_stderr())
        await self._send({
            "type": "start", "system": system, "goal": goal,
            "tools": tools, "attachments": attachments,
            "timeoutMs": self.session_timeout_ms,
        })
        line = await asyncio.wait_for(self.process.stdout.readline(), timeout=60)
        if not line:
            raise RuntimeError("Copilot SDK bridge ended before initialization")
        reply = json.loads(line)
        if reply.get("type") != "ready":
            raise RuntimeError("Copilot SDK bridge did not initialize: " + str(reply.get("error") or "unknown error")[:180])
        logger.info("Copilot SDK model route ready: provider=%s model=%s",
                    reply.get("provider", "unknown"), reply.get("model", "unknown"))

    async def run(self, dispatch: Any, on_event: Any) -> dict:
        """Serve tool requests until the Copilot session reaches idle/completion."""
        while self.process and self.process.returncode is None:
            line = await self.process.stdout.readline()
            if not line:
                raise RuntimeError("Copilot SDK session ended before returning its final event")
            message = json.loads(line)
            if not isinstance(message, dict):
                raise RuntimeError("Invalid Copilot SDK event")
            if message.get("error"):
                raise RuntimeError("Copilot SDK error: " + str(message["error"])[:180])
            if message.get("type") == "event":
                await on_event(message)
                continue
            if message.get("type") == "tool_call":
                call_id = message.get("callId")
                name = message.get("name")
                arguments = message.get("arguments") or {}
                if not isinstance(call_id, str) or not isinstance(name, str) or not isinstance(arguments, dict):
                    raise RuntimeError("Copilot SDK returned an invalid tool request")
                result = await dispatch(name, arguments)
                await self._send({"type": "tool_result", "callId": call_id, "result": result})
                continue
            if message.get("type") == "completed":
                return message
            if message.get("type") == "stopped":
                return message
            raise RuntimeError("Unknown Copilot SDK bridge message")
        raise RuntimeError("Copilot SDK bridge stopped before case completion")

    async def close(self):
        if self.process is None:
            return
        if self.process.returncode is None:
            try:
                await asyncio.wait_for(self._send({"type": "stop"}), timeout=1)
            except (OSError, RuntimeError, asyncio.TimeoutError):
                pass
            if self.process.returncode is None:
                self.process.terminate()
        try:
            await asyncio.wait_for(self.process.wait(), timeout=5)
        except asyncio.TimeoutError:
            self.process.kill()
            await self.process.wait()
        if self.stderr_task:
            await self.stderr_task


def _missing_case_tools(intent: dict, tools: Any) -> list[str]:
    """Require the browser stack before starting any mixed Android/admin case."""
    if not mcp_agent._case_requires_host_browser(intent):
        return []

    missing: list[str] = []
    registered = list(getattr(tools, "tools", {}).values())
    sessions = getattr(tools, "sessions", {})
    for server, required_names in _HOST_BROWSER_REQUIRED_TOOLS.items():
        if server not in sessions:
            missing.append(f"{server} did not connect")
            continue
        available = {spec.name for spec in registered if spec.server == server}
        absent = sorted(required_names - available)
        if absent:
            missing.append(f"{server} is missing: {', '.join(absent)}")
    return missing


async def recover_to_goal(client: Any, intent: dict, *, udid: str,
                          max_steps: int | None = None) -> dict:
    """Run the full case in the SDK's agent loop; Python only serves MCP tools/results."""
    case_context = intent.get("case_context") or {}
    case_steps = list(case_context.get("case_steps") or [])
    needs_android = any(
        not mcp_agent._has_host_browser_marker(mcp_agent._case_step_route_text(step))
        for step in case_steps
    ) if case_steps else not mcp_agent._is_host_browser_step(intent)
    if needs_android and not udid:
        return {"recovered": False, "mode": "copilot", "error": "Device ID is required for Android steps"}
    timeout = mcp_agent._timeout_seconds(intent)
    if timeout <= 0:
        return {"recovered": False, "mode": "copilot", "error": "Case deadline already expired"}
    state = {"actions": [], "action_receipts": [], "performed": 0, "progress": 0}
    try:
        tools = mcp_tools.get_runtime()
    except RuntimeError as exc:
        error = f"Required MCP runtime is unavailable before Copilot handoff: {exc}"
        mcp_agent.complete_case_results_on_abort(intent, state, error)
        return {"recovered": False, "mode": "copilot", **state, "error": error}

    missing_tools = _missing_case_tools(intent, tools)
    if missing_tools:
        error = (
            "Copilot preflight blocked this case before any actions because required "
            "host-browser MCP tools are unavailable: " + "; ".join(missing_tools)
        )
        logger.error("%s", error)
        mcp_agent.complete_case_results_on_abort(intent, state, error)
        return {"recovered": False, "mode": "copilot", **state, "error": error}

    async def reconnect_session(old_client: Any) -> Any:
        """Replace a confirmed-dead UiAutomator2 session without restarting the case."""
        from .appium_manager import get_appium_manager
        manager = await get_appium_manager()
        session_id = str(intent.get("session_id") or old_client.session_id)
        await manager.invalidate_session(session_id)
        new_client = await manager.get_or_create_session(
            session_id=session_id,
            platform=1,
            device_profile=intent.get("device_profile"),
        )
        logger.warning(
            "Copilot agent resumed current case after Appium session loss: old=%s new=%s",
            old_client.session_id, new_client.session_id,
        )
        return new_client
    # Leave a small margin for session setup, tool dispatch, and final result
    # serialization under the encompassing case timeout.
    bridge = _Bridge(max(1_000, int(timeout * 1_000) - 5_000))
    executor = None
    run_guid = str(case_context.get("run_guid") or "").strip()
    progress_client = httpx.AsyncClient(timeout=httpx.Timeout(10.0)) if run_guid else None

    async def upload_progress_screenshot(png_bytes: bytes) -> str | None:
        if progress_client is None or not png_bytes:
            return None
        base_url = str(AppConfig.UPLOAD_SERVER_URL).rstrip("/")
        filename = f"copilot_trace_{int(datetime.now().timestamp() * 1000)}.png"
        response = await progress_client.post(
            f"{base_url}/TestCaseRunResult/UploadFileScreenshot",
            files={"file": (filename, png_bytes, "image/png")},
        )
        if response.status_code != 200:
            raise RuntimeError(f"screenshot upload returned HTTP {response.status_code}")
        return response.json().get("Data") or None

    async def report_progress(progress: dict) -> None:
        if progress_client is None:
            return
        event = str(progress.get("event") or "activity")
        status = "Running"
        if event == "passed":
            status = "Success"
        elif event in ("blocked", "failed", "tool_error", "cancelled"):
            status = "Failed"
        now = datetime.now().astimezone().isoformat()
        output_snapshot = {
            "event": event,
            "step_no": progress.get("step_no"),
            "step_status": progress.get("step_status"),
            "tool": progress.get("tool"),
            "action": progress.get("action"),
            "performed": progress.get("performed", 0),
            "progress": progress.get("progress", 0),
        }
        screenshot_bytes = progress.get("screenshot_bytes")
        if isinstance(screenshot_bytes, (bytes, bytearray)):
            try:
                screenshot_url = await upload_progress_screenshot(bytes(screenshot_bytes))
                if screenshot_url:
                    output_snapshot["screenshot_url"] = screenshot_url
            except Exception as exc:
                logger.warning("Copilot trace screenshot upload failed: %s", type(exc).__name__)
        trace = {
            "RunGuid": run_guid,
            "SuiteId": str(case_context.get("suite_id") or "0"),
            "TestCaseId": str(case_context.get("test_case_id") or "0"),
            "Phase": "CopilotProgress",
            "Status": status,
            "StartTime": now,
            "EndTime": now,
            "OutputSnapshot": json.dumps(output_snapshot, ensure_ascii=False),
        }
        base_url = str(AppConfig.UPLOAD_SERVER_URL).rstrip("/")
        response = await progress_client.post(f"{base_url}/ExecutionTrace/SaveForm", json=trace)
        response.raise_for_status()

    try:
        async with asyncio.timeout(timeout):
            async with tools.device_locks.setdefault(udid or "host-browser", asyncio.Lock()):
                executor = CopilotAgentExecutor(
                    client, intent, udid, tools,
                    progress_callback=report_progress,
                    reconnect_session=reconnect_session,
                )
                initial_observation = await executor.observe(scan_screen=True)
                prompt, attachments = executor.build_prompt(initial_observation)
                await bridge.start(
                    _with_project_guidance(mcp_agent._SYSTEM),
                    prompt,
                    executor.tool_definitions(),
                    attachments,
                )
                completion = await bridge.run(executor.dispatch, executor.on_sdk_event)
                outcome = executor.final_outcome(
                    completion.get("type") == "completed"
                    and len(executor.case_results) == len(executor.steps),
                    str(completion.get("finalText") or ""),
                )
                return outcome
    except TimeoutError:
        error = f"Copilot case deadline exceeded ({timeout:g}s)"
        if executor is not None:
            outcome = executor.final_outcome(False, error)
            outcome["error"] = error
            return outcome
        mcp_agent.complete_case_results_on_abort(intent, state, error)
        return {"recovered": False, "mode": "copilot", **state, "error": error}
    except Exception as exc:
        detail = str(exc)
        bridge_detail = bridge.stderr.decode("utf-8", errors="replace")[-600:]
        for credentials in (
            llm_agent.credentials(intent),
            llm_agent.intune_admin_credentials(),
        ):
            for secret in credentials.values():
                if secret:
                    detail = detail.replace(secret, "[redacted]")
                    bridge_detail = bridge_detail.replace(secret, "[redacted]")
        logger.error("Copilot full step failed: %s: %s; bridge=%s",
                     type(exc).__name__, detail[:300], bridge_detail[:600])
        if executor is not None:
            outcome = executor.final_outcome(False, "Copilot SDK session stopped before this step was reported")
            outcome["error"] = "Copilot SDK session stopped before the full case was reported"
            return outcome
        mcp_agent.complete_case_results_on_abort(intent, state, "Copilot SDK session stopped before this step was reported")
        return {"recovered": False, "mode": "copilot", **state,
                "error": "Copilot SDK session failed before tool execution began"}
    finally:
        if executor is not None:
            await executor.close()
        await bridge.close()
        if progress_client is not None:
            await progress_client.aclose()
