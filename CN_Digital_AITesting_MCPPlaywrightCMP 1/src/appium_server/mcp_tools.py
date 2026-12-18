"""Local Mobile/Appium MCP connections shared by the test-agent runtime."""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import jsonschema
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
_RUNTIME: MobileMcpTools | None = None

# The harness owns the Appium session. Mobile's Android hierarchy/ref lookup
# uses a second UiAutomator dump, so native discovery stays with Appium.
_MOBILE_TOOLS = {
    "mobile_get_screen_size", "mobile_get_orientation", "mobile_take_screenshot",
    "mobile_get_foreground_app", "mobile_list_apps", "mobile_launch_app",
    "mobile_click_on_screen_at_coordinates", "mobile_double_tap_on_screen",
    "mobile_long_press_on_screen_at_coordinates",
    "mobile_press_button", "mobile_open_url", "mobile_swipe_on_screen",
    "mobile_type_keys",
}
_APPIUM_TOOLS = {
    "appium_gesture", "appium_drag_and_drop", "appium_find_element",
    "appium_find_elements", "appium_set_value", "appium_get_text",
    "appium_get_element_attribute", "appium_get_active_element",
    "appium_get_page_source", "appium_screenshot", "appium_get_window_size",
    "appium_mobile_press_key", "appium_mobile_keyboard", "appium_alert",
    "appium_context", "appium_app_lifecycle", "generate_locators",
}
_READ_ONLY = {
    "mobile_get_screen_size", "mobile_get_orientation", "mobile_take_screenshot",
    "mobile_get_foreground_app", "mobile_list_apps", "appium_find_element",
    "appium_find_elements", "appium_get_text", "appium_get_element_attribute",
    "appium_get_active_element", "appium_get_page_source", "appium_screenshot",
    "appium_get_window_size", "generate_locators", "appium_context",
    "browser_snapshot", "browser_find", "browser_take_screenshot",
    "browser_wait_for", "computer_get_foreground_window", "computer_screenshot",
}
_ENV_KEYS = {
    "PATH", "SystemRoot", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "USERPROFILE",
    "HOME", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
    "ANDROID_HOME", "ANDROID_SDK_ROOT",
    "JAVA_HOME", "ADB_SERVER_SOCKET",
}

# Keep this list intentionally small. The desktop MCP is a bounded fallback
# for browser chrome and native dialogs; ordinary Intune page work belongs to
# Playwright's semantic browser tools.
_SERVER_TOOL_ALLOWLIST = {
    "mobile-mcp": _MOBILE_TOOLS,
    "appium-mcp": _APPIUM_TOOLS,
    "playwright-mcp": {
        "browser_navigate", "browser_navigate_back", "browser_snapshot",
        "browser_find", "browser_click", "browser_hover", "browser_type",
        "browser_fill_form", "browser_select_option", "browser_press_key",
        "browser_take_screenshot", "browser_tabs", "browser_handle_dialog",
        "browser_wait_for", "browser_resize", "browser_mouse_move_xy",
        "browser_mouse_click_xy", "browser_mouse_drag_xy", "browser_mouse_down",
        "browser_mouse_up", "browser_mouse_wheel",
    },
    "computer-mcp": {
        "computer_get_foreground_window", "computer_screenshot",
        "computer_click", "computer_type_text", "computer_press_key",
        "computer_scroll", "computer_drag",
    },
}
_TOOL_PREFIX = {
    "mobile-mcp": "mobile", "appium-mcp": "appium",
    "playwright-mcp": "playwright", "computer-mcp": "computer",
}
_COPILOT_CONFIG_PATH = Path.home() / ".copilot" / "mcp-config.json"


def config_path() -> Path:
    return Path(os.getenv("APPIUM_LLM_MCP_CONFIG") or ROOT / "mcp.json")


def enabled() -> bool:
    override = os.getenv("APPIUM_LLM_MCP")
    if override is not None:
        return override.strip().lower() not in ("0", "false", "no")
    return config_path().is_file()


@dataclass(frozen=True)
class ToolSpec:
    server: str
    name: str
    definition: dict[str, Any]
    original_schema: dict[str, Any]


class MobileMcpTools:
    def __init__(self, path: Path | None = None):
        self.path = path or config_path()
        self.sessions: dict[str, ClientSession] = {}
        self.tools: dict[str, ToolSpec] = {}
        self.device_locks: dict[str, asyncio.Lock] = {}
        self.stack = AsyncExitStack()

    def _resolve_config(self, name: str, cfg: dict[str, Any]) -> dict[str, Any]:
        """Resolve a named, pre-existing Copilot MCP config without copying secrets.

        Only the Playwright server is imported from Copilot's config. That
        preserves the user's installed CLI path and authenticated browser
        profile while keeping unrelated Copilot MCP servers out of this agent.
        """
        if cfg.get("type") != "copilot-config":
            return cfg
        source = Path(os.getenv("COPILOT_MCP_CONFIG") or _COPILOT_CONFIG_PATH)
        payload = json.loads(source.read_text(encoding="utf-8"))
        configured = payload.get("servers", payload.get("mcpServers", {}))
        selected = configured.get(cfg.get("name"))
        if not isinstance(selected, dict):
            if cfg.get("optional"):
                return {}
            raise ValueError(f"Copilot MCP server {cfg.get('name')!r} is not configured")
        resolved = dict(selected)
        if name == "playwright-mcp":
            args = list(resolved.get("args") or [])
            if "--caps=vision" not in args:
                args.append("--caps=vision")
            resolved["args"] = args
        for field in ("allow_tools", "optional"):
            if field in cfg:
                resolved[field] = cfg[field]
        return resolved

    async def __aenter__(self) -> MobileMcpTools:
        try:
            config = json.loads(self.path.read_text(encoding="utf-8"))
            servers = config.get("servers", config.get("mcpServers", {}))
            logdir = ROOT / "logs"
            logdir.mkdir(exist_ok=True)
            errlog = self.stack.enter_context(
                (logdir / "mobile-mcp-servers.log").open("a", encoding="utf-8")
            )
            for name in ("mobile-mcp", "appium-mcp", "playwright-mcp", "computer-mcp"):
                source_cfg = servers.get(name)
                if not isinstance(source_cfg, dict) or source_cfg.get("disabled"):
                    continue
                try:
                    cfg = self._resolve_config(name, source_cfg)
                except (OSError, json.JSONDecodeError, ValueError) as exc:
                    if source_cfg.get("optional"):
                        logger.warning("Optional agent MCP server %s is unavailable: %s", name, exc)
                        continue
                    raise
                if not cfg or cfg.get("disabled"):
                    continue
                logger.info("Starting agent MCP server %s", name)
                if cfg.get("type", "stdio") != "stdio":
                    raise ValueError(f"{name} must use a local stdio transport")
                if not isinstance(cfg.get("command"), str) or not isinstance(cfg.get("args", []), list):
                    raise ValueError(f"{name} requires a command and argument list")
                command = cfg["command"].replace("${python}", sys.executable)
                args = [arg.replace("${workspaceFolder}", str(ROOT)).replace("${python}", sys.executable)
                        for arg in cfg.get("args", [])]
                env = {key: value for key, value in os.environ.items() if key in _ENV_KEYS}
                env.update(cfg.get("env", {}))
                params = StdioServerParameters(
                    command=command, args=args, cwd=str(ROOT), env=env,
                )
                try:
                    read, write = await self.stack.enter_async_context(
                        stdio_client(params, errlog=errlog)
                    )
                    session = await self.stack.enter_async_context(
                        ClientSession(read, write, read_timeout_seconds=timedelta(seconds=90))
                    )
                    await session.initialize()
                    self.sessions[name] = session
                    cursor = None
                    while True:
                        response = await session.list_tools(cursor=cursor)
                        for tool in response.tools:
                            self._register(name, tool, cfg.get("allow_tools"))
                        cursor = response.nextCursor
                        if not cursor:
                            break
                    if not any(spec.server == name for spec in self.tools.values()):
                        raise ValueError(f"{name} advertised no allowed interaction tools")
                    logger.info("Agent connected to MCP server %s", name)
                except Exception as exc:
                    if cfg.get("optional"):
                        logger.warning("Optional agent MCP server %s failed to start: %s", name, exc)
                        self.sessions.pop(name, None)
                        continue
                    raise
            if not any(spec.server == "mobile-mcp" for spec in self.tools.values()):
                raise ValueError("Mobile MCP advertised no supported interaction tools")
            if not any(spec.server == "appium-mcp" for spec in self.tools.values()):
                raise ValueError("Appium MCP advertised no supported interaction tools")
            return self
        except BaseException:
            await self.stack.aclose()
            raise

    async def __aexit__(self, *exc):
        await self.stack.aclose()

    def _register(self, server: str, tool: Any, configured_allowlist: list[str] | None = None) -> None:
        allowed = set(configured_allowlist or _SERVER_TOOL_ALLOWLIST.get(server, set()))
        if tool.name not in allowed:
            return
        schema = copy.deepcopy(tool.inputSchema)
        properties = schema.setdefault("properties", {})
        if server in ("mobile-mcp", "appium-mcp"):
            for field in ("device", "sessionId", "ref", "fromRef", "toRef"):
                properties.pop(field, None)
                if field in schema.get("required", []):
                    schema["required"].remove(field)
        if server == "appium-mcp" and tool.name == "appium_app_lifecycle":
            properties["action"]["enum"] = ["activate", "background", "deep_link", "query_state"]
        if server == "appium-mcp" and tool.name == "appium_get_page_source":
            properties["saveToFile"] = {"type": "boolean", "const": False}
        if server == "appium-mcp" and tool.name == "appium_screenshot":
            properties["returnRawBase64"] = {"type": "boolean", "const": True}
        description = tool.description or tool.name
        if server == "mobile-mcp" and tool.name in {
            "mobile_click_on_screen_at_coordinates", "mobile_double_tap_on_screen",
            "mobile_long_press_on_screen_at_coordinates",
        }:
            schema.setdefault("required", []).extend(
                field for field in ("x", "y") if field not in schema.get("required", [])
            )
            description = (
                f"{tool.name}: use exact x,y centres from current native bounds or "
                "measured rectangles. Device is fixed by the harness. Element refs are disabled."
            )
        schema["additionalProperties"] = False
        prefix = _TOOL_PREFIX[server]
        name = f"{prefix}__{tool.name}"
        if name in self.tools or len(name) > 64:
            raise ValueError(f"Duplicate or invalid MCP tool name: {name}")
        self.tools[name] = ToolSpec(server, tool.name, {
            "type": "function",
            "function": {
                "name": name, "description": description,
                "parameters": schema,
            },
        }, tool.inputSchema)

    def definitions(self) -> list[dict[str, Any]]:
        return [spec.definition for spec in self.tools.values()]

    async def attach(self, client: Any) -> None:
        result = await self.sessions["appium-mcp"].call_tool(
            "appium_session_management", {
                "action": "attach", "remoteServerUrl": client.base_url,
                "sessionId": client.session_id,
            }, read_timeout_seconds=timedelta(seconds=30),
        )
        if result.isError:
            raise RuntimeError("Appium MCP could not attach to the harness-owned session")

    async def detach(self, client: Any) -> None:
        result = await self.sessions["appium-mcp"].call_tool(
            "appium_session_management", {"action": "detach", "sessionId": client.session_id},
            read_timeout_seconds=timedelta(seconds=3),
        )
        if result.isError:
            raise RuntimeError("Appium MCP could not detach from the harness-owned session")

    async def call(self, name: str, arguments: dict, client: Any, udid: str):
        spec = self.tools.get(name)
        if spec is None:
            raise ValueError("Tool is not exposed to this mobile agent")
        jsonschema.validate(arguments, spec.definition["function"]["parameters"])
        args = dict(arguments)
        if spec.server == "mobile-mcp":
            args["device"] = udid
        elif spec.server == "appium-mcp":
            args["sessionId"] = client.session_id
        if spec.server == "appium-mcp" and spec.name == "appium_screenshot":
            args["returnRawBase64"] = True
        jsonschema.validate(args, spec.original_schema)
        result = await self.sessions[spec.server].call_tool(
            spec.name, args, read_timeout_seconds=timedelta(seconds=30),
        )
        mutating = spec.name not in _READ_ONLY
        if spec.server == "appium-mcp" and spec.name in ("appium_alert", "appium_mobile_keyboard"):
            mutating = args.get("action") not in ("list", "get_text", "is_shown")
        if spec.server == "appium-mcp" and spec.name == "appium_app_lifecycle":
            mutating = args.get("action") != "query_state"
        if not result.isError and spec.server == "computer-mcp" and mutating:
            try:
                fresh = await self.sessions[spec.server].call_tool(
                    "computer_screenshot", {}, read_timeout_seconds=timedelta(seconds=30),
                )
                if fresh.isError:
                    raise RuntimeError("computer_screenshot returned an MCP error")
                result.content.extend(fresh.content)
            except Exception as exc:
                result.content.append(TextContent(
                    type="text",
                    text=("POST_ACTION_OBSERVATION_FAILED: the computer action may have taken effect, "
                          f"but a fresh host screenshot was unavailable ({type(exc).__name__}). "
                          "Inspect the current host UI before continuing."),
                ))
        elif not result.isError and spec.server == "playwright-mcp" and mutating:
            try:
                fresh = await self.sessions[spec.server].call_tool(
                    "browser_snapshot", {}, read_timeout_seconds=timedelta(seconds=30),
                )
                if fresh.isError:
                    raise RuntimeError("browser_snapshot returned an MCP error")
                result.content.extend(fresh.content)
            except Exception as exc:
                result.content.append(TextContent(
                    type="text",
                    text=("POST_ACTION_OBSERVATION_FAILED: the browser action may have taken effect, "
                          f"but a fresh Playwright snapshot was unavailable ({type(exc).__name__}). "
                          "Inspect the current host UI before continuing."),
                ))
        logger.info("Mobile agent MCP tool=%s success=%s", name, not result.isError)
        return result, mutating


def get_runtime() -> MobileMcpTools:
    if _RUNTIME is None:
        raise RuntimeError("Mobile MCP tools are not initialized; restart the MCP service")
    return _RUNTIME


@asynccontextmanager
async def runtime():
    global _RUNTIME
    async with MobileMcpTools() as tools:
        _RUNTIME = tools
        try:
            yield tools
        finally:
            _RUNTIME = None
