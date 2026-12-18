"""Privacy-filtered Copilot execution for simple, explicitly scoped UI steps."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urlsplit

from mcp.shared.exceptions import McpError

from . import copilot_work_profile, llm_agent, mcp_agent, mcp_tools, webview_cdp
from .appium_rest_client import AppiumRestError

logger = logging.getLogger(__name__)
_QUOTED = r"""(?:"([^"\r\n]+)"|'([^'\r\n]+)')"""
_CLICK = re.compile(rf"^(?:tap|click)\s+(?:the\s+)?{_QUOTED}(?:\s+button)?[.!]?$", re.I)
_VERIFY = re.compile(
    rf"^(?:verify|check)\s+{_QUOTED}\s+(is visible|appears|is not visible|does not appear)[.!]?$",
    re.I,
)
_EXPECT = re.compile(rf"^{_QUOTED}[.!]?$")
_NAVIGATE = re.compile(
    r"^(?:(?:open|navigate to)\s+(https://\S+)\s+in\s+(?:Microsoft\s+)?Edge|"
    r"navigate\s+(?:Microsoft\s+)?Edge\s+to\s+(https://\S+))$",
    re.I,
)
_EDGE_PACKAGE = "com.microsoft.emmx"


@dataclass(frozen=True)
class _Step:
    action: str
    target: str
    expected: str
    absent: bool = False


def _parse_step(intent: dict) -> _Step | None:
    if intent.get("action") != "llm_step":
        return None
    text = str(intent.get("step_text") or "").strip()
    expectation = str(intent.get("expectation") or "").strip()
    match = _NAVIGATE.fullmatch(text)
    if match:
        target = match.group(1) or match.group(2)
        try:
            url = urlsplit(target)
            valid = (url.scheme == "https" and url.hostname and not url.username
                     and not url.password and not url.query and not url.fragment
                     and url.port in (None, 443) and len(target) <= 2048)
        except ValueError:
            return None
        expected = _EXPECT.fullmatch(expectation) if expectation else None
        if not valid or (expectation and not expected):
            return None
        result = (expected.group(1) or expected.group(2)).strip() if expected else ""
        if expectation and not result:
            return None
        return _Step("navigate", target, result)
    match = _CLICK.fullmatch(text)
    if match:
        expected = _EXPECT.fullmatch(expectation)
        if not expected:
            return None
        target = (match.group(1) or match.group(2)).strip()
        result = (expected.group(1) or expected.group(2)).strip()
        return _Step("click", target, result) if target and result else None
    match = _VERIFY.fullmatch(text)
    if match:
        target = (match.group(1) or match.group(2)).strip()
        if not target:
            return None
        if expectation and expectation != target and expectation not in (f"'{target}'", f'"{target}"'):
            return None
        return _Step("assert", target, target, match.group(3).lower() in ("is not visible", "does not appear"))
    return None


def _parse_steps(intent: dict) -> list[_Step] | None:
    step = _parse_step(intent)
    if step:
        return [step]
    if intent.get("action") != "llm_step":
        return None
    text = str(intent.get("step_text") or "").strip()
    segments = re.split(r"\s+then\s+(?=(?:click|tap)\b)", text, flags=re.I)
    expected = _EXPECT.fullmatch(str(intent.get("expectation") or "").strip())
    if not 2 <= len(segments) <= 8 or not expected:
        return None
    matches = [_CLICK.fullmatch(segment.strip()) for segment in segments]
    if not all(matches):
        return None
    targets = [(match.group(1) or match.group(2)).strip() for match in matches]
    result = (expected.group(1) or expected.group(2)).strip()
    if not all(targets) or not result:
        return None
    return [
        _Step("click", target, targets[index + 1] if index + 1 < len(targets) else result)
        for index, target in enumerate(targets)
    ]


def _config() -> tuple[set[str], set[str], set[int]]:
    origins = set(filter(None, (item.strip() for item in os.getenv("COPILOT_ALLOWED_WEB_ORIGINS", "").split(","))))
    packages = set(filter(None, (item.strip() for item in os.getenv("COPILOT_ALLOWED_NATIVE_PACKAGES", "").split(","))))
    users = set(filter(None, (item.strip() for item in os.getenv("COPILOT_ALLOWED_ANDROID_USERS", "").split(","))))
    if not origins or not packages or not users:
        raise ValueError("Trusted browser origins, Android packages and profile users must be configured")
    for origin in origins:
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path or url.query or url.fragment):
            raise ValueError("Every trusted browser origin must be an HTTPS origin without a path")
    if any(not re.fullmatch(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+", package) for package in packages):
        raise ValueError("Invalid trusted Android package")
    if any(not item.isascii() or not item.isdigit() for item in users):
        raise ValueError("Android profile users must be numeric IDs")
    return origins, packages, {int(item) for item in users}


def _norm(value: str) -> str:
    return " ".join(value.split()).casefold()


class _Workflow:
    def __init__(self, client, udid: str, tools, step: _Step | list[_Step], config, budget: int):
        self.client, self.udid, self.tools = client, udid, tools
        self.steps = step if isinstance(step, list) else [step]
        self.index = 0
        self.step = self.steps[0]
        self.origins, self.packages, self.users = config
        self.stage = ("generic_compound" if len(self.steps) > 1
                      else f"generic_{self.step.action}")
        self.budget = budget
        self.performed = 0
        self.attempted = False
        self.failed = False
        self.verified = False
        self.before = None
        self.navigation_user = None
        self.waits = 0

    async def observe(self) -> dict:
        package = await webview_cdp.foreground_package(self.udid)
        user = await webview_cdp.foreground_user(self.udid)
        if package not in self.packages or user not in self.users:
            return {"status": "unavailable"}
        source = await self.client.page_source()
        try:
            nodes = list(ET.fromstring(source).iter())
        except ET.ParseError:
            return {"status": "unavailable"}
        if len(nodes) <= 1:
            return {"status": "unavailable"}
        snap = await webview_cdp.snapshot(self.udid)
        if snap:
            url = urlsplit(str(snap.get("url") or ""))
            origin = f"{url.scheme}://{url.netloc}"
            if origin not in self.origins:
                return {"status": "unavailable"}
        else:
            origin = None
        if (await webview_cdp.foreground_package(self.udid) != package
                or await webview_cdp.foreground_user(self.udid) != user):
            return {"status": "unavailable"}
        native = [
            node for node in nodes
            if node.get("package") == package and node.get("displayed") != "false"
            and node.get("visible-to-user") != "false"
        ]
        if not native:
            return {"status": "unavailable"}
        fingerprint = llm_agent._fingerprint(snap, source)
        if self.step.action == "navigate":
            target_url = urlsplit(self.step.target)
            target_origin = f"{target_url.scheme}://{target_url.netloc}"
            if target_origin not in self.origins or _EDGE_PACKAGE not in self.packages:
                return {"status": "unavailable"}
            if not self.attempted:
                return {"status": "navigation_ready", "user": user, "fingerprint": fingerprint}
            actual_url = str((snap or {}).get("url") or "")
            actual_text = _norm(str((snap or {}).get("text") or ""))
            expected = _norm(self.step.expected)
            verified = (
                not self.failed and package == _EDGE_PACKAGE and user == self.navigation_user
                and bool(snap) and bool(actual_text or snap.get("elements")) and (
                    actual_url == self.step.target
                    or (expected and expected in actual_text and fingerprint != self.before)
                )
            )
            return {"status": "goal_met" if verified else "unavailable"}
        text = _norm(self.step.expected)
        visible_nodes = [
            node for node in nodes
            if node.get("displayed") != "false" and node.get("visible-to-user") != "false"
        ]
        native_texts = [node.get(key) or "" for node in visible_nodes for key in ("text", "content-desc")]
        web_text = str((snap or {}).get("text") or "")
        found = any(text in _norm(value) for value in native_texts) or text in _norm(web_text)
        if self.step.action == "assert":
            # CDP snapshots truncate body text; absence cannot be proven from an excerpt.
            if self.step.absent and (not snap or len(web_text) >= webview_cdp._TEXT_LIMIT):
                return {"status": "unavailable"}
            return {"status": "goal_met" if found != self.step.absent else "unavailable"}
        if self.attempted:
            return {
                "status": "goal_met" if found and fingerprint != self.before and not self.failed else "unavailable",
            }
        if found:
            return {"status": "unavailable"}
        target = _norm(self.step.target)
        web_targets = [
            el for el in (snap or {}).get("elements", [])
            if _norm(str(el.get("name") or "")) == target
            and el.get("role") in ("button", "link") and not el.get("disabled")
        ]
        if len(web_targets) == 1:
            return {"status": "browser_ready", "target": web_targets[0], "origin": origin,
                    "package": package, "user": user, "fingerprint": fingerprint}
        if web_targets:
            return {"status": "unavailable"}
        targets = [
            node for node in native
            if node.get("enabled") != "false"
            and (node.get("clickable") == "true"
                 or (node.get("class") or node.get("type") or "").endswith("Button"))
            and any(_norm(node.get(key) or "") == target for key in ("text", "content-desc"))
        ]
        if len(targets) != 1:
            return {"status": "unavailable"}
        node = targets[0]
        for attribute, strategy in (("resource-id", "id"), ("content-desc", "accessibility id")):
            value = node.get(attribute)
            if value and sum(other.get(attribute) == value for other in nodes) == 1:
                return {"status": "native_ready", "strategy": strategy, "selector": value,
                        "bounds": node.get("bounds"), "package": package, "user": user,
                        "fingerprint": fingerprint}
        return {"status": "unavailable"}

    async def handle(self, operation: str) -> str:
        if operation == "wait":
            if not self.attempted or self.failed or self.verified or self.waits >= 10:
                return "rejected"
            self.waits += 1
            await asyncio.sleep(2)
            return "waited"
        obs = await self.observe()
        if operation == "observe":
            if obs["status"] == "goal_met" and self.index + 1 < len(self.steps):
                return "next_ready"
            return obs["status"]
        if operation == "advance":
            if (self.index + 1 >= len(self.steps) or obs["status"] != "goal_met"
                    or not self.attempted or self.failed or self.verified):
                return "rejected"
            self.index += 1
            self.step = self.steps[self.index]
            self.attempted = False
            self.before = None
            self.waits = 0
            return "advanced"
        if operation == "finish":
            if (self.index + 1 == len(self.steps) and obs["status"] == "goal_met"
                    and (self.step.action == "assert" or (self.attempted and not self.failed))):
                self.verified = True
                return "verified"
            return "rejected"
        if operation == "navigate":
            if (self.step.action != "navigate" or self.attempted or self.failed
                    or self.verified or obs["status"] != "navigation_ready"):
                return "rejected"
            self.attempted, self.before, self.navigation_user = True, obs["fingerprint"], obs["user"]
            result, _ = await self.tools.call(
                "appium__appium_app_lifecycle",
                {"action": "deep_link", "id": _EDGE_PACKAGE, "url": self.step.target},
                self.client, self.udid,
            )
            self.failed = result.isError
            self.performed += int(not self.failed)
            return "failed" if self.failed else "acted"
        if self.step.action != "click" or self.attempted or self.failed or self.verified:
            return "rejected"
        if operation == "browser_click" and obs["status"] == "browser_ready":
            self.attempted, self.before = True, obs["fingerprint"]
            result = await webview_cdp.act_on_index(
                self.udid, obs["target"]["index"], "click",
                expected_label=self.step.target, expected_origin=obs["origin"],
                expected_package=obs["package"], expected_user=obs["user"],
            )
            success = bool(result.get("success"))
        elif operation == "appium_tap" and obs["status"] == "native_ready":
            result, _ = await self.tools.call(
                "appium__appium_find_element",
                {"strategy": obs["strategy"], "selector": obs["selector"]}, self.client, self.udid,
            )
            if result.isError or not result.content or result.content[0].type != "text":
                self.failed = True
                return "failed"
            match = re.match(r"^elementId '([^'\r\n]+)'(?:\r?\n|$)", result.content[0].text)
            refreshed = await self.observe()
            if (not match or refreshed.get("status") != "native_ready"
                    or refreshed.get("fingerprint") != obs["fingerprint"]
                    or refreshed.get("selector") != obs["selector"]
                    or refreshed.get("strategy") != obs["strategy"]):
                self.failed = True
                return "rejected"
            self.attempted, self.before = True, obs["fingerprint"]
            result, _ = await self.tools.call(
                "appium__appium_gesture", {"action": "tap", "elementUUID": match.group(1)},
                self.client, self.udid,
            )
            success = not result.isError
        elif operation == "mobile_tap" and obs["status"] == "native_ready":
            bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", obs["bounds"] or "")
            if not bounds:
                return "rejected"
            x1, y1, x2, y2 = (int(value) for value in bounds.groups())
            size = await self.client.get_window_size()
            if not (0 <= x1 < x2 <= size["width"] and 0 <= y1 < y2 <= size["height"]):
                return "rejected"
            refreshed = await self.observe()
            if (refreshed.get("status") != "native_ready" or any(
                refreshed.get(key) != obs[key]
                for key in ("fingerprint", "selector", "strategy", "bounds", "package", "user")
            )):
                return "rejected"
            self.attempted, self.before = True, obs["fingerprint"]
            result, _ = await self.tools.call(
                "mobile__mobile_click_on_screen_at_coordinates",
                {"x": (x1 + x2) // 2, "y": (y1 + y2) // 2}, self.client, self.udid,
            )
            success = not result.isError
        else:
            return "rejected"
        self.failed = not success
        self.performed += int(success)
        return "acted" if success else "failed"


async def recover_to_goal(client, intent: dict, *, udid: str, max_steps: int | None = None) -> dict:
    steps = _parse_steps(intent)
    if steps is None:
        return {"recovered": False, "mode": "copilot", "error": "Unsupported or ambiguous step; paused"}
    if not udid:
        return {"recovered": False, "mode": "copilot", "error": "A device ID is required"}
    try:
        config = _config()
        budget = max_steps if max_steps is not None else int(os.getenv("APPIUM_LLM_RECOVERY_STEPS", "20"))
        if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
            raise ValueError("Tool-turn budget must be positive")
        timeout = mcp_agent._timeout_seconds(intent)
    except ValueError as exc:
        return {"recovered": False, "mode": "copilot", "error": str(exc)}
    if timeout <= 0:
        return {"recovered": False, "mode": "copilot", "error": "Host step deadline already expired"}
    tools = mcp_tools.get_runtime()
    workflow = _Workflow(client, udid, tools, steps, config, budget)
    try:
        async with asyncio.timeout(timeout):
            async with tools.device_locks.setdefault(udid, asyncio.Lock()):
                await tools.attach(client)
                try:
                    await copilot_work_profile._bridge(workflow)
                finally:
                    await asyncio.wait_for(tools.detach(client), timeout=3)
    except TimeoutError:
        return {"recovered": False, "mode": "copilot", "performed": workflow.performed,
                "error": "Copilot step timed out; inspect the device before retrying"}
    except (OSError, ValueError, RuntimeError, AppiumRestError, McpError) as exc:
        logger.error("Copilot generic step failed: %s", type(exc).__name__)
        return {"recovered": False, "mode": "copilot", "performed": workflow.performed,
                "error": "Copilot step failed; inspect the device before retrying"}
    return {
        "recovered": True, "verified": True, "verified_by": "current_ui",
        "evidence": {"source": "current_ui", "text": "Expected state observed"},
        "performed": workflow.performed, "mode": "copilot",
    }
