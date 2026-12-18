"""Copilot SDK tool executor for a single, full mobile test-case session.

The SDK owns the model/tool loop. This module only executes the SDK's tool
requests through the already configured MCP clients, observes the resulting UI,
and records the agent's per-step verdicts for the runner.
"""
from __future__ import annotations

import asyncio
import base64
import copy
import json
import logging
import re
import xml.etree.ElementTree as ET
from typing import Any

import jsonschema
from mcp.shared.exceptions import McpError

from . import case_memory as case_memory_store, llm_agent, mcp_agent
from .appium_rest_client import AppiumRestError, is_session_lost

logger = logging.getLogger(__name__)

_OBSERVE_TOOL = {
    "type": "function",
    "function": {
        "name": "observe_current_ui",
        "description": (
            "Refresh the active Android or host browser UI and return its current readable "
            "hierarchy/page plus screenshot when available. Use after an error, uncertain "
            "transition, or whenever the current control is unclear."
        ),
        "parameters": {
            "type": "object", "additionalProperties": False,
            "properties": {},
        },
    },
}


def _conditional_step(text: str) -> bool:
    return bool(re.search(
        r"\b(?:if|when|unless|only\s+if|if\s+shown|if\s+prompted)\b",
        text, re.IGNORECASE,
    ))


def _redact(text: str, credentials: list[dict[str, str]]) -> str:
    result = str(text or "")
    for account in credentials:
        for secret in (account.get("password"),):
            if secret:
                result = result.replace(secret, "[redacted]")
    return result


def _sdk_result(text: str, *, failed: bool = False,
                binaries: list[dict] | None = None) -> dict:
    return {
        "textResultForLlm": str(text or "")[:32000],
        "resultType": "failure" if failed else "success",
        **({"binaryResultsForLlm": binaries[:4]} if binaries else {}),
    }


def _observation_payload(observation: dict, *, preface: str = "") -> tuple[str, list[dict]]:
    texts: list[str] = []
    binaries: list[dict] = []
    if preface:
        texts.append(preface)
    for item in observation.get("content", []):
        if item.get("type") == "text":
            texts.append(str(item.get("text") or "")[:24000])
        elif item.get("type") == "image_url" and llm_agent.vision_enabled():
            data_url = str((item.get("image_url") or {}).get("url") or "")
            header, separator, encoded = data_url.partition(",")
            if separator and len(encoded) <= 2_800_000:
                mime_type = header.removeprefix("data:").removesuffix(";base64") or "image/png"
                binaries.append({
                    "type": "image", "mimeType": mime_type, "data": encoded,
                    "description": "Fresh screenshot of the active UI",
                })
    return "\n".join(texts)[:32000], binaries


def _mcp_payload(result: Any) -> tuple[str, list[dict]]:
    texts: list[str] = []
    binaries: list[dict] = []
    for block in getattr(result, "content", []) or []:
        if getattr(block, "type", None) == "text":
            texts.append(str(getattr(block, "text", ""))[:24000])
        elif getattr(block, "type", None) == "image" and llm_agent.vision_enabled():
            data = str(getattr(block, "data", "") or "")
            if data and len(data) <= 2_800_000:
                binaries.append({
                    "type": "image", "mimeType": getattr(block, "mimeType", None) or "image/png",
                    "data": data, "description": "MCP tool screenshot",
                })
    return json.dumps({
        "isError": bool(getattr(result, "isError", False)),
        "content": texts,
    }, ensure_ascii=False), binaries


class CopilotAgentExecutor:
    """MCP-backed function handlers called by the Copilot SDK agent loop."""

    def __init__(self, client: Any, intent: dict, udid: str, tools: Any,
                 *, progress_callback: Any = None, reconnect_session: Any = None):
        self.client = client
        self.intent = copy.deepcopy(intent)
        self.udid = udid
        self.tools = tools
        self.progress_callback = progress_callback
        self.reconnect_session = reconnect_session
        self.case_context = self.intent.get("case_context") or {}
        self.all_steps = list(self.case_context.get("case_steps") or [])
        if not self.all_steps:
            self.all_steps = [{
                "step_no": self.intent.get("step_no", 1),
                "step_text": self.intent.get("step_text") or "",
                "expectation": self.intent.get("expectation") or "",
            }]
        first_no = str(self.intent.get("step_no") or "")
        start_index = next((i for i, item in enumerate(self.all_steps)
                            if str(item.get("step_no")) == first_no), 0)
        self.steps = self.all_steps[start_index:]
        self.step_index = 0
        self.test_credentials = llm_agent.credentials(self.intent)
        self.admin_credentials = llm_agent.intune_admin_credentials()
        self.all_credentials = [self.test_credentials, self.admin_credentials]
        self.case_memory = case_memory_store.load(self.intent, udid)
        self.case_results: list[dict] = []
        self.action_receipts: list[dict] = []
        self.actions: list[str] = []
        self.performed = 0
        self.progress = 0
        self.step_performed = 0
        self.input_attempted = False
        self.last_tool_failed = False
        self.inspected = False
        self.attached = False
        self.session_recoveries = 0
        self.observation: dict | None = None

    @property
    def active_step(self) -> dict | None:
        return self.steps[self.step_index] if self.step_index < len(self.steps) else None

    def _sync_active_intent(self) -> None:
        step = self.active_step
        if step is None:
            return
        self.intent["step_no"] = step.get("step_no")
        self.intent["step_text"] = step.get("step_text") or ""
        self.intent["expectation"] = step.get("expectation") or ""

    def tool_definitions(self) -> list[dict]:
        local_tools = copy.deepcopy(mcp_agent._LOCAL_TOOLS)
        finish = next(item for item in local_tools
                      if item["function"]["name"] == "finish_step")
        properties = finish["function"]["parameters"]["properties"]
        properties["step_kind"] = {
            "type": "string", "enum": ["action", "assertion", "not_applicable"],
            "description": "Classify this step's observed outcome.",
        }
        properties["absent_text"] = {
            "type": "string",
            "description": "Unwanted visible text for a negative assertion; otherwise empty.",
        }
        finish["function"]["parameters"]["required"] += ["step_kind", "absent_text"]
        return self.tools.definitions() + [_OBSERVE_TOOL] + local_tools

    async def observe(self, *, scan_screen: bool = False) -> dict:
        self._sync_active_intent()
        if mcp_agent._is_host_browser_step(self.intent):
            observation = await mcp_agent._observe_host(self.tools)
        elif self.client is not None and self.udid:
            if not self.attached:
                try:
                    await self.tools.attach(self.client)
                    self.attached = True
                except Exception as exc:
                    logger.warning("Appium MCP attach failed; Mobile MCP remains available: %s",
                                   type(exc).__name__)
            observation = await mcp_agent._observe(
                self.client, self.udid, scan_screen=scan_screen,
            )
            observation["content"].insert(0, {
                "type": "text",
                "text": "ACTIVE TARGET: Android device. Choose from the full advertised Mobile, "
                        "Appium, Playwright, and computer MCP tool set based on the current step and UI.",
            })
        else:
            observation = {
                "source": "", "web": None, "shot": None, "buttons": [],
                "foreground_user": None, "screen_size": None,
                "content": [{"type": "text", "text": (
                    "No Android session is attached. Use host-browser tools only if the active "
                    "step is host-browser work; otherwise report the device/session blocker."
                )}],
            }
        self.observation = observation
        return observation

    def _memory_hint(self, step: dict | None) -> tuple[str, dict | None]:
        if step is None:
            return "", None
        return case_memory_store.step_hint(self.case_memory, step.get("step_no"))

    def build_prompt(self, initial_observation: dict) -> tuple[str, list[dict]]:
        case = {
            "title": self.case_context.get("test_case_name") or self.case_context.get("case_name") or "",
            "precondition": self.case_context.get("precondition") or "",
            "instructions": self.case_context.get("instructions") or "",
            "expected_result": self.case_context.get("expected_result") or "",
            "steps": self.all_steps,
        }
        history = self.intent.get("step_history") or []
        prompt = (
            "Execute this complete test case as one continuous Copilot agent session.\n"
            "FULL CASE (preserve every authored step and expected result):\n"
            + json.dumps(case, ensure_ascii=False)
            + "\nRELEVANT COMPLETED RUN HISTORY:\n"
            + json.dumps(history, ensure_ascii=False)
            + "\nTEST ACCOUNT (device and user sign-in only on genuine sign-in forms):\n"
            + llm_agent._credentials_block(self.test_credentials)
            + "\nINTUNE ADMIN ACCOUNT (only for Intune admin-center portal steps):\n"
            + llm_agent._credentials_block(self.admin_credentials)
            + "\nStart with the current step shown below. You own the full observe, choose-tool, act, "
              "inspect, recover, and step-report loop. Do not stop after one tool result. Continue "
              "through every supplied step, including mixed Android and host-browser steps, use "
              "finish_step once per step, and call task_complete only after every step has an "
              "outcome. Provide a concise final report. A tool success is "
              "not proof that a step passed; use the fresh UI and the step expectation."
        )
        hint, memory_image = self._memory_hint(self.active_step)
        if hint:
            prompt += "\n" + hint
        observation_text, observation_images = _observation_payload(
            initial_observation, preface="INITIAL FRESH UI OBSERVATION",
        )
        prompt += "\n" + observation_text
        attachments = [{
            "type": "blob", "data": item["data"], "mimeType": item["mimeType"],
            "displayName": item.get("description") or "current UI screenshot",
        } for item in observation_images]
        if memory_image:
            memory_data = (memory_image.get("image_url") or {}).get("url", "")
            header, separator, encoded = str(memory_data).partition(",")
            if separator and len(encoded) <= 2_800_000:
                attachments.append({
                    "type": "blob", "mimeType": header.removeprefix("data:").removesuffix(";base64") or "image/png",
                    "data": encoded, "displayName": "Advisory prior-run screenshot memory",
                })
        return prompt, attachments[:4]

    async def _progress(self, event: str, *, tool: str | None = None,
                        action: str | None = None, screenshot: bytes | None = None) -> None:
        if self.progress_callback is None:
            return
        active = self.active_step
        completed = self.case_results[-1] if event == "passed" and self.case_results else None
        payload = {
            "event": event,
            "step_no": (completed or active or {}).get("step_no") or self.intent.get("step_no"),
            "step_status": (completed or {}).get("status"),
            "tool": tool, "action": action,
            "performed": self.performed, "progress": self.progress,
        }
        if screenshot:
            payload["screenshot_bytes"] = screenshot
        try:
            await asyncio.wait_for(self.progress_callback(payload), timeout=20.0)
        except Exception as exc:
            logger.debug("Copilot progress callback failed: %s", type(exc).__name__)

    async def on_sdk_event(self, event: dict) -> None:
        event_type = str(event.get("eventType") or "")
        if event_type == "tool.execution_start":
            await self._progress("tool_started", tool=event.get("toolName"))
        elif event_type == "session.idle":
            logger.info("Copilot SDK session reached idle")

    async def _finish_step(self, args: dict) -> dict:
        step = self.active_step
        if step is None:
            return _sdk_result("All case steps already have outcomes.")
        observation = await self.observe(scan_screen=True)
        diagnostic = mcp_agent._ui_diagnostics(
            observation, self.test_credentials,
            self.admin_credentials if mcp_agent._is_intune_admin_step(self.intent) else None,
        )
        kind = str(args.get("step_kind") or "action")
        active_text = str(step.get("step_text") or "")
        reason = _redact(str(args.get("reason") or ""), self.all_credentials).strip()
        if kind == "not_applicable" and not _conditional_step(active_text):
            return _sdk_result(
                "Step result not recorded: not_applicable is valid only for an explicitly "
                "conditional instruction. Continue working on the active step.", failed=True,
            )
        blocker = args.get("blocker")
        if not args.get("success"):
            check = mcp_agent._failure_rejection(
                {**args, "blocker": blocker or "goal_not_met"}, observation, diagnostic,
                inspected=self.inspected, input_attempted=self.input_attempted,
                tool_failed=self.last_tool_failed,
                is_assertion=kind in ("assertion", "not_applicable"),
            )
            if check:
                return _sdk_result(check + " Continue the current step and use the available MCP tools.", failed=True)
        status = "passed" if args.get("success") else "failed"
        result = {
            "step_no": step.get("step_no"), "status": status,
            "reason": reason or ("Agent reported the expected result" if status == "passed" else "Agent reported step failure"),
            "action_receipts": list(self.action_receipts),
        }
        if blocker:
            result["blocker"] = str(blocker)
        self.case_results.append(result)
        self.actions.append(f"finish_step:{step.get('step_no')}:{status}")
        if status == "passed":
            case_memory_store.record_passed_step(
                self.case_memory, step, self.action_receipts, observation.get("shot"),
            )
        screenshot = observation.get("shot")
        if not screenshot:
            screenshot = await mcp_agent._capture_copilot_trace_screenshot(
                self.client, self.tools,
                host_browser_step=mcp_agent._is_host_browser_step(self.intent),
            )
        await self._progress("passed" if status == "passed" else "blocked",
                             tool="finish_step", screenshot=screenshot)
        self.step_index += 1
        self.action_receipts.clear()
        self.step_performed = 0
        self.input_attempted = False
        self.last_tool_failed = False
        self.inspected = False
        if self.step_index >= len(self.steps):
            return _sdk_result(
                "Every authored case step now has an agent-reported outcome. Return the concise "
                "final summary; do not call tools for another case."
            )
        next_step = self.active_step
        self._sync_active_intent()
        hint, memory_image = self._memory_hint(next_step)
        next_observation = await self.observe(scan_screen=True)
        text, binaries = _observation_payload(
            next_observation,
            preface=(
                f"Step {step.get('step_no')} was recorded as {status}. Continue in this same "
                f"conversation with step {next_step.get('step_no')}: {next_step.get('step_text', '')}\n"
                f"Expected result: {next_step.get('expectation', '')}\n{hint}\nFRESH UI FOR THE NEXT STEP"
            ),
        )
        if memory_image:
            data_url = (memory_image.get("image_url") or {}).get("url", "")
            header, separator, encoded = str(data_url).partition(",")
            if separator and len(encoded) <= 2_800_000:
                binaries.append({
                    "type": "image", "mimeType": header.removeprefix("data:").removesuffix(";base64") or "image/png",
                    "data": encoded, "description": "Advisory screenshot memory from a prior successful run",
                })
        return _sdk_result(text, binaries=binaries)

    async def _inspect(self) -> dict:
        observation = await self.observe(scan_screen=True)
        diagnostic = mcp_agent._ui_diagnostics(
            observation, self.test_credentials,
            self.admin_credentials if mcp_agent._is_intune_admin_step(self.intent) else None,
        )
        text, binaries = _observation_payload(
            observation,
            preface="CURRENT INPUT DISCOVERY AND ACCOUNT AVAILABILITY (values stay in the account block): "
                    + json.dumps(diagnostic, ensure_ascii=False),
        )
        self.inspected = True
        return _sdk_result(text, binaries=binaries)

    async def _execute_mcp(self, name: str, args: dict) -> dict:
        observation = await self.observe(scan_screen=True)
        local_actions = {
            "native_act_on_index", "tap_measured_button",
            "browser_act_on_index", "mobile_tap_browser_index",
        }
        if name not in self.tools.tools and name not in local_actions:
            return _sdk_result("Tool is not in this agent's configured MCP allowlist.", failed=True)
        if name in {"native_act_on_index", "tap_measured_button", "browser_act_on_index", "mobile_tap_browser_index"}:
            local_schema = next(item["function"]["parameters"] for item in self.tool_definitions()
                                if item["function"]["name"] == name)
            jsonschema.validate(args, local_schema)
        if name == "native_act_on_index":
            text = await mcp_agent._native_act_on_index(self.client, args, observation)
            mutating = True
            result_text = text
            binaries = []
            failed = False
        elif name == "browser_act_on_index":
            snapshot = observation.get("web")
            if not snapshot or not any(el.get("index") == args.get("index") for el in snapshot.get("elements", [])):
                return _sdk_result("Current browser index is unavailable; inspect the refreshed UI and choose again.", failed=True)
            if args.get("action") == "fill" and "text" not in args:
                return _sdk_result("Browser fill requires text.", failed=True)
            acted = await mcp_agent.webview_cdp.act_on_index(
                self.udid, args["index"], args["action"], args.get("text", ""),
            )
            mutating = True
            failed = not bool(acted.get("success"))
            result_text = json.dumps(acted, ensure_ascii=False)
            binaries = []
        elif name == "mobile_tap_browser_index":
            x, y = mcp_agent._browser_native_tap_coordinates(args["index"], observation)
            result, mutating = await self.tools.call(
                "mobile__mobile_click_on_screen_at_coordinates", {"x": x, "y": y}, self.client, self.udid,
            )
            result_text, binaries = self._format_mcp(result)
            failed = bool(result.isError)
        elif name == "tap_measured_button":
            buttons = observation.get("buttons") or []
            index = args.get("index")
            if not isinstance(index, int) or index < 0 or index >= len(buttons):
                return _sdk_result("Measured button index is not present in the fresh screen observation.", failed=True)
            button = buttons[index]
            result, mutating = await self.tools.call(
                "mobile__mobile_click_on_screen_at_coordinates",
                {"x": button["x"], "y": button["y"]}, self.client, self.udid,
            )
            result_text, binaries = self._format_mcp(result)
            failed = bool(result.isError)
        else:
            mcp_agent._validate_coordinates(name, args, observation)
            result, mutating = await self.tools.call(name, args, self.client, self.udid)
            result_text, binaries = self._format_mcp(result)
            failed = bool(result.isError)
        if mutating and not failed:
            self.performed += 1
            self.step_performed += 1
            action = str(args.get("action") or name)
            receipt = {"tool": name, "action": action}
            self.action_receipts.append(receipt)
            if any(token in name for token in ("type_keys", "send_keys", "set_value")) or action in ("fill", "type"):
                self.input_attempted = True
        self.last_tool_failed = failed
        if not failed:
            self.progress += 1
        self.actions.append(f"{name}:{'failed' if failed else 'completed'}")
        # MCP handlers execute only the requested action. Attach a new observation
        # to its result so Copilot can decide the next action from current UI.
        try:
            fresh = await self.observe(scan_screen=mutating or failed)
            observation_text, observation_images = _observation_payload(
                fresh, preface="FRESH UI AFTER MCP TOOL CALL",
            )
            result_text += "\n" + observation_text
            binaries.extend(observation_images)
        except AppiumRestError as exc:
            if is_session_lost(exc) and self.reconnect_session and self.session_recoveries < 1:
                old_client = self.client
                self.client = await self.reconnect_session(old_client)
                self.session_recoveries += 1
                self.attached = False
                try:
                    await self.tools.attach(self.client)
                    self.attached = True
                except Exception as attach_exc:
                    logger.warning("Copilot could not reattach refreshed Appium session: %s",
                                   type(attach_exc).__name__)
                result_text += (
                    "\nThe Appium session was recreated. The last action may have taken effect; "
                    "it was not replayed. Inspect the fresh UI and continue this same case."
                )
            else:
                result_text += "\nFresh UI capture failed; the action was not repeated. Use observe_current_ui."
        except Exception as exc:
            logger.warning("Copilot post-tool observation failed: %s", type(exc).__name__)
            result_text += "\nFresh UI capture failed; use observe_current_ui before deciding."
        if failed:
            await self._progress("tool_error", tool=name, action=args.get("action"))
        else:
            screenshot = (self.observation or {}).get("shot") if self.observation else None
            if not screenshot:
                screenshot = await mcp_agent._capture_copilot_trace_screenshot(
                    self.client, self.tools,
                    host_browser_step=mcp_agent._is_host_browser_step(self.intent),
                )
            await self._progress("tool_success", tool=name, action=args.get("action"), screenshot=screenshot)
        result_text = _redact(result_text, self.all_credentials)
        return _sdk_result(result_text, failed=failed, binaries=binaries)

    @staticmethod
    def _format_mcp(result: Any) -> tuple[str, list[dict]]:
        return _mcp_payload(result)

    async def dispatch(self, name: str, args: dict) -> dict:
        if not isinstance(args, dict):
            return _sdk_result("Tool arguments must be an object.", failed=True)
        try:
            if name == "finish_step":
                schema = next(item["function"]["parameters"] for item in self.tool_definitions()
                              if item["function"]["name"] == name)
                jsonschema.validate(args, schema)
                return await self._finish_step(args)
            if name in ("inspect_current_ui", "observe_current_ui"):
                if name == "inspect_current_ui":
                    return await self._inspect()
                observation = await self.observe(scan_screen=True)
                text, binaries = _observation_payload(observation, preface="FRESH CURRENT UI")
                return _sdk_result(text, binaries=binaries)
            if name == "wait_for_ui":
                schema = next(item["function"]["parameters"] for item in self.tool_definitions()
                              if item["function"]["name"] == name)
                jsonschema.validate(args, schema)
                await asyncio.sleep(float(args["seconds"]))
                observation = await self.observe(scan_screen=True)
                text, binaries = _observation_payload(observation, preface="WAIT FINISHED; FRESH UI")
                return _sdk_result(text, binaries=binaries)
            return await self._execute_mcp(name, args)
        except asyncio.CancelledError:
            raise
        except (ValueError, jsonschema.ValidationError, McpError, AppiumRestError) as exc:
            self.last_tool_failed = True
            detail = _redact(str(exc), self.all_credentials)
            logger.info("Copilot tool rejected/failed name=%s type=%s", name, type(exc).__name__)
            await self._progress("tool_error", tool=name)
            recovery_note = ""
            if isinstance(exc, AppiumRestError) and is_session_lost(exc) \
                    and self.reconnect_session and self.session_recoveries < 1:
                try:
                    old_client = self.client
                    self.client = await self.reconnect_session(old_client)
                    self.session_recoveries += 1
                    self.attached = False
                    await self.tools.attach(self.client)
                    self.attached = True
                    fresh = await self.observe(scan_screen=True)
                    fresh_text, _ = _observation_payload(
                        fresh, preface="The Appium session was restored; the last action was not replayed. Fresh UI:",
                    )
                    recovery_note = "\n" + fresh_text
                except Exception as recovery_exc:
                    logger.warning("Appium case recovery failed: %s", type(recovery_exc).__name__)
            return _sdk_result(
                f"Tool {name} did not complete ({type(exc).__name__}): {detail[:600]}. "
                "The action was not automatically replayed. Refresh the UI and choose a suitable tool."
                + recovery_note,
                failed=True,
            )
        except Exception as exc:
            self.last_tool_failed = True
            logger.exception("Copilot tool handler failed name=%s type=%s", name, type(exc).__name__)
            await self._progress("tool_error", tool=name)
            return _sdk_result(
                f"Tool {name} failed ({type(exc).__name__}). Inspect the current UI and try another available route.",
                failed=True,
            )

    def final_outcome(self, completed: bool, final_text: str = "") -> dict:
        if not completed:
            mcp_agent.complete_case_results_on_abort(
                {**self.intent, "case_context": {**self.case_context,
                                                   "case_steps": self.steps},
                 "step_no": (self.active_step or {}).get("step_no")},
                {"case_step_results": self.case_results},
                "Copilot session ended before reporting this step",
            )
            self.case_results = list(({"case_step_results": self.case_results}).get("case_step_results") or [])
            done = {str(item.get("step_no")) for item in self.case_results}
            if self.active_step and str(self.active_step.get("step_no")) not in done:
                self.case_results.append({
                    "step_no": self.active_step.get("step_no"), "status": "failed",
                    "reason": "Copilot session ended before reporting this step",
                    "action_receipts": list(self.action_receipts),
                })
                done.add(str(self.active_step.get("step_no")))
            for item in self.steps[self.step_index + 1:]:
                if str(item.get("step_no")) not in done:
                    self.case_results.append({
                        "step_no": item.get("step_no"), "status": "blocked",
                        "reason": "Not attempted because the Copilot session ended before this step",
                        "action_receipts": [],
                    })
        all_reported = len(self.case_results) == len(self.steps)
        all_passed = all(item.get("status") == "passed" for item in self.case_results)
        return {
            "recovered": all_reported and all_passed,
            "verified": all_reported,
            "verified_by": "copilot_sdk_agent",
            "verification_mode": "llm_judged",
            "case_completed": all_reported,
            "case_run_success": all_reported and all_passed,
            "reason": _redact(final_text, self.all_credentials)[:4000]
                      or ("Copilot reported every case step" if all_reported else "Copilot ended before completing the case"),
            "actions": self.actions[-300:],
            "action_receipts": self.action_receipts,
            "performed": self.performed,
            "progress": self.progress,
            "mode": "copilot",
            "case_step_results": self.case_results,
        }

    async def close(self) -> None:
        if self.attached and self.client is not None:
            try:
                await asyncio.wait_for(self.tools.detach(self.client), timeout=3)
            except Exception as exc:
                logger.warning("Appium MCP detach failed after Copilot case: %s", type(exc).__name__)
