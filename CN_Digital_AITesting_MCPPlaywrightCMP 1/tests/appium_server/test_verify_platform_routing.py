"""App-platform verify must reach the Appium executor, not the web VerifyEngine.

The VerifyEngine only emits Playwright scripts; C# rejects that file payload
as an Appium result-contract violation. structured_intent_executor therefore
routes verify to VerifyEngine only for platform 0.
"""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from src.mcp_server import nl_tools_registry as registry  # noqa: E402


def test_web_verify_routes_to_verify_engine():
    assert registry._should_route_to_verify_engine({"action": "verify"}) is True
    assert registry._should_route_to_verify_engine({"action": "verify", "platform": 0}) is True


def test_app_verify_skips_verify_engine():
    for platform in (1, 2, "1"):
        assert registry._should_route_to_verify_engine(
            {"action": "verify", "platform": platform}
        ) is False


def test_non_verify_never_routes_to_verify_engine():
    assert registry._should_route_to_verify_engine({"action": "click"}) is False
    assert registry._should_route_to_verify_engine({"action": "click", "platform": 1}) is False


def test_android_step_ignores_generated_navigation_and_routes_original_goal_to_agent():
    parsed = {
        "action": "navigate", "platform": 1, "session_id": "test",
        "step_text": "Open the browser and continue setup",
        "expectation": "Setup is visible",
        "target": {"resolved_url": "app://main"},
    }
    manager = MagicMock()
    manager.get_or_create_session = AsyncMock(return_value=MagicMock())
    manager.release_session = AsyncMock()
    execute = AsyncMock(return_value={"success": True})
    with patch.object(registry, "get_appium_manager", AsyncMock(return_value=manager)), \
            patch.object(registry, "parse_device_profile", return_value={"udid": "device"}), \
            patch.object(registry, "appium_execute_intent", execute), \
            patch.object(registry, "_attach_step_screenshot", AsyncMock()):
        result = asyncio.run(registry._execute_normal_path(parsed, "", "appiumtest", "page"))

    assert result["success"] is True
    intent = execute.await_args.args[1]
    assert intent["action"] == "llm_step"
    assert intent["step_text"] == parsed["step_text"]
    assert intent["expectation"] == parsed["expectation"]
    assert "url" not in intent


def test_copilot_android_step_does_not_upload_screenshot(monkeypatch):
    monkeypatch.setenv("APPIUM_AGENT_BACKEND", "copilot")
    parsed = {"action": "click", "platform": 1, "session_id": "test", "step_text": "Tap Next"}
    manager = MagicMock()
    manager.get_or_create_session = AsyncMock(return_value=MagicMock())
    manager.release_session = AsyncMock()
    upload = AsyncMock()
    with patch.object(registry, "get_appium_manager", AsyncMock(return_value=manager)), \
            patch.object(registry, "parse_device_profile", return_value={"udid": "device"}), \
            patch.object(registry, "appium_execute_intent", AsyncMock(return_value={"success": True})), \
            patch.object(registry, "_attach_step_screenshot", upload):
        result = asyncio.run(registry._execute_normal_path(parsed, "", "appiumtest", "page"))
    assert result["success"] is True
    upload.assert_not_awaited()


def test_android_structured_entry_skips_schema_and_generated_dna_dispatch():
    class ToolRegistry:
        def __init__(self):
            self.tools = {}

        def tool(self):
            def register(function):
                self.tools[function.__name__] = function
                return function
            return register

    tools = ToolRegistry()
    registry.register_nl_tools(tools)
    parsed = {
        "platform": 1, "step_text": "Check the page",
        "action": "wrong-generated-action", "dna_id": "stale-id",
    }
    execute = AsyncMock(return_value={"success": True})
    dna = AsyncMock()
    with patch.object(registry, "_execute_request_path", execute), \
            patch.object(registry, "_execute_via_dna", dna):
        result = asyncio.run(tools.tools["structured_intent_executor"](json.dumps(parsed)))
    assert result["success"] is True
    assert execute.await_args.args[0] == parsed
    dna.assert_not_awaited()


def test_android_missing_step_text_fails_before_session_creation():
    manager = AsyncMock()
    with patch.object(registry, "get_appium_manager", manager):
        result = asyncio.run(registry._execute_normal_path(
            {"platform": 1, "action": "navigate"}, "", "appiumtest", "page",
        ))
    assert result["success"] is False
    assert "step_text" in result["error"]
    manager.assert_not_awaited()


def test_ios_verify_executes_find_element_on_device():
    selector = {
        "strategy": "android_uiautomator",
        "value": 'new UiSelector().text("default_policy@example.com")',
    }
    parsed = {
        "action": "verify",
        "context": "page",
        "platform": 2,
        "label": "default_policy@example.com",
        "target": {"type": "element", "label": "default_policy@example.com", "value": selector},
    }
    manager = MagicMock()
    manager.get_or_create_session = AsyncMock(return_value=MagicMock())
    manager.release_session = AsyncMock()
    execute = AsyncMock(return_value={"success": True, "element_id": "el-1"})

    with patch.object(registry, "get_appium_manager", AsyncMock(return_value=manager)), \
            patch.object(registry, "appium_execute_intent", execute), \
            patch.object(registry, "_attach_step_screenshot", AsyncMock()):
        result = asyncio.run(
            registry._execute_normal_path(parsed, "", "appiumtest", "page")
        )

    assert result == {"success": True, "element_id": "el-1"}
    exec_intent = execute.await_args.args[1]
    assert exec_intent["action"] == "find_element"
    assert exec_intent["selector"] == selector


def test_host_deadline_reaches_device_intent_and_survives_session_retry():
    parsed = {"action": "click", "platform": 1, "step_text": "Click Continue", "label": "Continue", "target": {"type": "button"}}
    manager = MagicMock()
    manager.get_or_create_session = AsyncMock(return_value=MagicMock())
    manager.release_session = AsyncMock()
    manager.invalidate_session = AsyncMock()
    execute = AsyncMock(side_effect=[
        registry.AppiumRestError(404, "invalid session id", "test-session"),
        {"success": True},
    ])
    deadline = 1234567890000
    with patch.object(registry, "get_appium_manager", AsyncMock(return_value=manager)), \
            patch.object(registry, "appium_execute_intent", execute), \
            patch.object(registry, "_attach_step_screenshot", AsyncMock()):
        asyncio.run(registry._execute_normal_path(
            parsed, "", "appiumtest", "page", deadline_unix_ms=deadline,
        ))
    assert execute.await_count == 2
    assert [call.args[1]["step_deadline_unix_ms"] for call in execute.await_args_list] == [deadline, deadline]
    assert "step_deadline_unix_ms" not in parsed
    manager.release_session.assert_awaited_once()


def test_request_metadata_reaches_executor_without_becoming_a_model_argument():
    deadline = 1234567890000
    ctx = SimpleNamespace(request_context=SimpleNamespace(
        meta=SimpleNamespace(step_deadline_unix_ms=deadline), request=None,
    ))
    with patch.object(registry.time, "time", return_value=deadline / 1000 - 120), \
            patch.object(registry, "_execute_normal_path", AsyncMock(return_value={"success": True})) as execute:
        asyncio.run(registry._execute_request_path({"platform": 1}, "", "appiumtest", "page", ctx))
    assert execute.await_args.kwargs["deadline_unix_ms"] == deadline

    mcp = registry.FastMCP("deadline-test")
    registry.register_nl_tools(mcp)
    tools = asyncio.run(mcp.list_tools())
    tool = next(tool for tool in tools if tool.name == "structured_intent_executor")
    assert set(tool.inputSchema["properties"]) == {"intent"}


def test_mobile_http_disconnect_cancels_pending_execution():
    started = asyncio.Event()
    canceled = []

    async def execute(*args, **kwargs):
        started.set()
        try:
            await asyncio.sleep(10)
        finally:
            canceled.append(True)

    async def disconnected():
        await started.wait()
        return True

    ctx = SimpleNamespace(request_context=SimpleNamespace(
        meta=None, request=SimpleNamespace(is_disconnected=disconnected),
    ))
    with patch.object(registry, "_execute_normal_path", execute):
        result = asyncio.run(registry._execute_request_path({"platform": 1}, "", "appiumtest", "page", ctx))
    assert result["success"] is False
    assert "disconnected" in result["error"]
    assert canceled == [True]


def test_expired_request_never_creates_appium_session():
    ctx = SimpleNamespace(request_context=SimpleNamespace(
        meta=SimpleNamespace(step_deadline_unix_ms=1), request=None,
    ))
    with patch.object(registry, "_execute_normal_path", AsyncMock()) as execute:
        result = asyncio.run(registry._execute_request_path({"platform": 1}, "", "appiumtest", "page", ctx))
    assert "deadline" in result["error"]
    execute.assert_not_awaited()
