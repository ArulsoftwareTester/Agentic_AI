"""Restricted Copilot SDK bridge for two explicitly selected work-profile steps."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from mcp.shared.exceptions import McpError

from . import llm_agent, mcp_agent, mcp_tools, webview_cdp
from .appium_rest_client import AppiumRestError

logger = logging.getLogger(__name__)
_BRIDGE = Path(__file__).resolve().parents[2] / "tools" / "copilot-synthetic" / "work-profile.js"
_ENV_KEYS = {
    "PATH", "SystemRoot", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "USERPROFILE",
    "HOME", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH",
    "COPILOT_WORK_PROFILE_MODEL",
}
_HEADINGS = (
    "How to set up your device and install your required work apps",
    "How to set up your device and work profile",
)


def _stage(intent: dict) -> str | None:
    if intent.get("action") != "llm_step":
        return None
    step = " ".join(str(intent.get("step_text") or "").split()).casefold().rstrip(".")
    expected = " ".join(str(intent.get("expectation") or "").split()).casefold().rstrip(".")
    if step in ("tap get started", "click get started", "tap the get started button",
                "click the get started button") and expected in ("", "set up your work profile"):
        return "get_started"
    if step in ("tap next", "click next", "tap the next button", "click the next button") and expected in (
        "", "let's separate your work apps",
    ):
        return "next"
    return None


def _configuration() -> tuple[str, str, str]:
    origin = os.environ.get("COPILOT_WORK_PROFILE_ORIGIN", "").strip()
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("COPILOT_WORK_PROFILE_ORIGIN must be the trusted HTTPS origin")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    packages = [
        os.environ.get("COPILOT_WORK_PROFILE_SETUP_PACKAGE", "").strip(),
        os.environ.get("COPILOT_WORK_PROFILE_CONSENT_PACKAGE", "").strip(),
    ]
    if any(not re.fullmatch(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+", p) for p in packages):
        raise ValueError("Trusted setup and consent package names must be configured")
    return origin, packages[0], packages[1]


def _visible(node: ET.Element) -> bool:
    return node.get("displayed") != "false" and node.get("visible-to-user") != "false"


def _native_target(source: str, package: str, heading: str, button: str) -> ET.Element | None:
    try:
        nodes = list(ET.fromstring(source).iter())
    except ET.ParseError:
        return None
    visible = [node for node in nodes if _visible(node) and node.get("package") == package]
    if not any((node.get("text") or "").strip() == heading for node in visible):
        return None
    targets = [
        node for node in visible
        if button in ((node.get("text") or "").strip(), (node.get("content-desc") or "").strip())
        and node.get("enabled") != "false"
        and (node.get("clickable") == "true"
             or (node.get("class") or node.get("type") or "").endswith("Button"))
    ]
    return targets[0] if len(targets) == 1 else None


def _web_target(snap: dict | None, origin: str) -> dict | None:
    if not snap:
        return None
    parsed = urlsplit(str(snap.get("url") or ""))
    if f"{parsed.scheme}://{parsed.netloc}" != origin:
        return None
    if not any(heading.casefold() in str(snap.get("text") or "").casefold() for heading in _HEADINGS):
        return None
    targets = [
        el for el in snap.get("elements", [])
        if " ".join(str(el.get("name") or "").split()).casefold() == "get started"
        and el.get("role") in ("button", "link") and not el.get("disabled")
    ]
    return targets[0] if len(targets) == 1 else None


class _Workflow:
    def __init__(self, client, udid: str, tools, stage: str, config: tuple[str, str, str], budget: int):
        self.client, self.udid, self.tools, self.stage = client, udid, tools, stage
        self.origin, self.setup_package, self.consent_package = config
        self.primary_attempted = False
        self.primary_succeeded = False
        self.retry_attempted = False
        self.verified = False
        self.failed = False
        self.performed = 0
        self.last_fingerprint = None
        self.budget = budget
        self.waits = 0

    async def observe(self) -> tuple[str, dict]:
        source = await self.client.page_source()
        snap = await webview_cdp.snapshot(self.udid) if self.stage == "get_started" else None
        observation = {"source": source, "web": snap, "buttons": []}
        if _native_target(source, self.consent_package, "Let's separate your work apps", "Accept & continue") is not None:
            return "consent_ready", observation
        if _native_target(source, self.setup_package, "Set up your work profile", "Next") is not None:
            return "setup_ready", observation
        if _web_target(snap, self.origin) is not None:
            return "browser_ready", observation
        return "unavailable", observation

    async def handle(self, operation: str) -> str:
        if operation == "wait":
            if self.waits >= 10 or self.verified:
                return "rejected"
            self.waits += 1
            await asyncio.sleep(2)
            return "waited"
        status, observation = await self.observe()
        if operation == "observe":
            return status
        if operation == "finish":
            expected = "setup_ready" if self.stage == "get_started" else "consent_ready"
            if self.performed and not self.failed and status == expected:
                self.verified = True
                return "verified"
            return "rejected"
        if self.verified:
            return "rejected"
        fingerprint = llm_agent._fingerprint(observation["web"], observation["source"])
        if operation in ("browser_click", "appium_tap"):
            expected_operation = "browser_click" if self.stage == "get_started" else "appium_tap"
            expected_status = "browser_ready" if self.stage == "get_started" else "setup_ready"
            if self.primary_attempted or operation != expected_operation or status != expected_status:
                return "rejected"
            self.primary_attempted = True
            self.last_fingerprint = fingerprint
            if operation == "browser_click":
                target = _web_target(observation["web"], self.origin)
                result = await webview_cdp.act_on_index(
                    self.udid, target["index"], "click",
                    expected_label="Get started", expected_origin=self.origin,
                    expected_headings=_HEADINGS,
                )
                success = bool(result.get("success"))
            else:
                target = _native_target(
                    observation["source"], self.setup_package, "Set up your work profile", "Next",
                )
                x, y = llm_agent._bounds_centre(target.get("bounds"))
                result, _ = await self.tools.call(
                    "appium__appium_gesture", {"action": "tap", "x": x, "y": y},
                    self.client, self.udid,
                )
                success = not result.isError
            self.primary_succeeded = success
            self.failed = not success
            self.performed += int(success)
            return "acted" if success else "failed"
        if operation == "mobile_tap":
            expected_status = "browser_ready" if self.stage == "get_started" else "setup_ready"
            if (not self.primary_succeeded or self.retry_attempted or status != expected_status
                    or fingerprint != self.last_fingerprint):
                return "rejected"
            self.retry_attempted = True
            await asyncio.sleep(5)
            status, observation = await self.observe()
            if (status != expected_status or
                    llm_agent._fingerprint(observation["web"], observation["source"]) != self.last_fingerprint):
                return "rejected"
            if self.stage == "get_started":
                target = _web_target(observation["web"], self.origin)
                try:
                    x, y = mcp_agent._browser_native_tap_coordinates(target["index"], observation)
                except ValueError:
                    return "rejected"
            else:
                target = _native_target(
                    observation["source"], self.setup_package, "Set up your work profile", "Next",
                )
                x, y = llm_agent._bounds_centre(target.get("bounds"))
            result, _ = await self.tools.call(
                "mobile__mobile_click_on_screen_at_coordinates", {"x": x, "y": y},
                self.client, self.udid,
            )
            success = not result.isError
            self.failed = not success
            self.performed += int(success)
            return "acted" if success else "failed"
        raise ValueError("Unsupported Copilot bridge operation")


async def _bridge(workflow: _Workflow) -> None:
    env = {key: value for key, value in os.environ.items() if key in _ENV_KEYS}
    process = await asyncio.create_subprocess_exec(
        "node", str(_BRIDGE), workflow.stage, env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stderr_task = asyncio.create_task(process.stderr.read())
    done = False
    requests = 0
    try:
        while True:
            line = await process.stdout.readline()
            if not line:
                break
            message = json.loads(line)
            if message == {"done": True}:
                done = True
                break
            if (not isinstance(message, dict) or set(message) != {"id", "operation"}
                    or type(message["id"]) is not int or message["id"] != requests + 1
                    or message["operation"] not in ("observe", "wait", "browser_click", "appium_tap",
                                                    "mobile_tap", "navigate", "advance", "finish")):
                raise ValueError("Invalid Copilot bridge request")
            requests += 1
            if requests > workflow.budget:
                raise RuntimeError("Copilot tool-turn budget exceeded")
            status = await workflow.handle(message["operation"])
            process.stdin.write((json.dumps({"id": message["id"], "status": status}) + "\n").encode())
            await process.stdin.drain()
        process.stdin.close()
        code = await process.wait()
        if code != 0:
            logger.error("Copilot work-profile bridge exited with code %s", code)
            raise RuntimeError("Copilot work-profile bridge failed")
        if not done or not workflow.verified:
            raise RuntimeError("Copilot did not verify the approved work-profile step")
    finally:
        if process.returncode is None:
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                process.kill()
                await process.wait()
        await stderr_task


async def recover_to_goal(client, intent: dict, *, udid: str, max_steps: int | None = None) -> dict:
    stage = _stage(intent)
    if not stage:
        return {"recovered": False, "mode": "copilot", "error": "Step is outside the approved Copilot workflow; paused"}
    if not udid:
        return {"recovered": False, "mode": "copilot", "error": "Copilot workflow requires a device ID"}
    try:
        config = _configuration()
    except ValueError as exc:
        return {"recovered": False, "mode": "copilot", "error": str(exc)}
    timeout = mcp_agent._timeout_seconds(intent)
    if timeout <= 0:
        return {"recovered": False, "mode": "copilot", "error": "Host step deadline already expired"}
    tools = mcp_tools.get_runtime()
    if max_steps is None:
        max_steps = int(os.getenv("APPIUM_LLM_RECOVERY_STEPS", "20"))
    if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps <= 0:
        raise ValueError("Copilot tool-turn budget must be positive")
    workflow = _Workflow(client, udid, tools, stage, config, max_steps)
    try:
        async with asyncio.timeout(timeout):
            async with tools.device_locks.setdefault(udid, asyncio.Lock()):
                await tools.attach(client)
                try:
                    await _bridge(workflow)
                finally:
                    await asyncio.wait_for(tools.detach(client), timeout=3)
    except TimeoutError:
        return {"recovered": False, "mode": "copilot", "performed": workflow.performed,
                "error": "Copilot workflow timed out; inspect the device before retrying"}
    except (OSError, ValueError, RuntimeError, AppiumRestError, McpError) as exc:
        logger.error("Copilot work-profile workflow failed: %s", type(exc).__name__)
        return {"recovered": False, "mode": "copilot", "performed": workflow.performed,
                "error": "Copilot workflow failed; inspect the device before retrying"}
    return {
        "recovered": True, "verified": True, "verified_by": "current_ui",
        "evidence": {"source": "native", "text": "Approved next screen observed"},
        "performed": workflow.performed, "mode": "copilot",
    }
