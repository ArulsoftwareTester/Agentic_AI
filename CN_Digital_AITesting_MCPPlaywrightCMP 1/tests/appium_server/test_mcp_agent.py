"""MCP tool dispatch and model protocol, without a device or paid model call."""
import asyncio
import copy
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import jsonschema
import httpx
import pytest
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, ErrorData, TextContent, Tool
from openai.types.chat import ChatCompletionMessage

from appium_server import appium_executor, llm_agent, mcp_agent, mcp_tools
from appium_server.appium_rest_client import AppiumRestClient


def _result(error=False):
    return CallToolResult(isError=error, content=[TextContent(type="text", text="tool response")])


def _reply(name, arguments, call_id):
    message = ChatCompletionMessage(
        role="assistant", content=None, tool_calls=[{
            "id": call_id, "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }],
    )
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _finish(text="Saved"):
    return {"success": True, "source": "native", "text": text, "reason": "Current UI confirms the result"}


def _observation(text):
    return {
        "source": f'<hierarchy><node text="{text}" bounds="[0,0][100,80]" enabled="true" clickable="true"/></hierarchy>',
        "web": None, "shot": None, "buttons": [],
        "content": [{"type": "text", "text": text}],
    }


def _tools():
    return SimpleNamespace(
        definitions=lambda: [], attach=AsyncMock(), detach=AsyncMock(),
        call=AsyncMock(return_value=(_result(), True)), device_locks={},
    )


@pytest.mark.parametrize("first_error", [False, True, "protocol"])
def test_real_tool_protocol_refresh_and_verified_completion(monkeypatch, first_error):
    tools = _tools()
    before = _observation("Save")
    after = _observation("Saved")
    replies = [_reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, "act1")]
    observations = [before, after]
    if first_error:
        tools.call.side_effect = [(_result(True), True), (_result(), True)]
        if first_error == "protocol":
            tools.call.side_effect = [
                McpError(ErrorData(code=-32603, message="test protocol failure")), (_result(), True),
            ]
        replies += [
            _reply("finish_step", _finish(), "premature"),
            _reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, "act2"),
        ]
        observations = [before, before, before, after]
    replies.append(_reply("finish_step", _finish(), "finish"))
    transcripts = []

    async def create(**kwargs):
        transcripts.append(copy.deepcopy(kwargs))
        return replies.pop(0)

    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    observe = AsyncMock(side_effect=observations)
    monkeypatch.setattr(mcp_agent, "_observe", observe)
    intent = {
        "action": "click", "label": "Save", "expectation": "Saved",
        "case_context": {"instructions": "Save this item"},
        "step_history": [{"step_no": 1, "step_text": "Open item", "status": "passed"}],
    }
    result = asyncio.run(mcp_agent._run(SimpleNamespace(), intent, "fixed-device", 5, tools, model))
    assert result["verified"] is True
    assert result["performed"] == 1
    assert result["verified_by"] == "llm"
    assert result["reason"] == "Current UI confirms the result"
    assert tools.call.await_count == (2 if first_error else 1)
    assert observe.await_count == len(transcripts)
    tools.detach.assert_awaited_once()
    assert "Save this item" in transcripts[0]["messages"][1]["content"]
    assert "Open item" in transcripts[0]["messages"][1]["content"]
    transcript = transcripts[-1]["messages"]
    for index, message in enumerate(transcript):
        if message["role"] == "assistant":
            assert transcript[index + 1]["role"] == "tool"
            assert transcript[index + 1]["tool_call_id"] == message["tool_calls"][0]["id"]
    if first_error:
        assert any("Rejected:" in msg.get("content", "") for msg in transcript if msg["role"] == "tool")


def test_llm_completion_cannot_override_missing_ui_progress(monkeypatch):
    tools = _tools()
    tools.call.return_value = (_result(), True)
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_observation("Save")))
    replies = [
        _reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, "act"),
        _reply("finish_step", _finish("Unobserved success"), "finish"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    result = asyncio.run(mcp_agent._run(SimpleNamespace(), {"action": "click"}, "device", 2, tools, model))
    assert result["recovered"] is False
    tools.detach.assert_awaited_once()


@pytest.mark.parametrize("legacy_evidence", [{}, {"source": "web", "text": "Get started"}])
def test_llm_judges_web_to_native_completion_without_exact_quote(monkeypatch, legacy_evidence):
    tools = _tools()
    before = _observation("Get started")
    before["web"] = {"text": "Get started", "elements": [{"index": 2}]}
    after = _observation("Set up your work profile")
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[before, after]))
    monkeypatch.setattr(mcp_agent.webview_cdp, "act_on_index", AsyncMock(return_value={"success": True}))
    reason = "The work-profile setup wizard is now visible"
    replies = [
        _reply("browser_act_on_index", {"action": "click", "index": 2}, "start"),
        _reply("finish_step", {"success": True, "reason": reason, **legacy_evidence}, "done"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "tap", "expectation": "Work-profile setup wizard"},
        "device", 2, tools, model,
    ))
    assert result["verified"] is True
    assert result["verified_by"] == "llm"
    assert result["verification_mode"] == "llm_judged"
    assert result["reason"] == reason
    assert "evidence" not in result
    assert result["performed"] == 1


@pytest.mark.parametrize("prompt_present", [False, True])
def test_llm_negative_assertion_still_checks_current_prompt(monkeypatch, prompt_present):
    observation = _observation(
        "Are you signing into Example?" if prompt_present else "How to set up your device and work profile"
    )
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(
        return_value=_reply("finish_step", {
            "success": True, "reason": "The unwanted prompt is absent",
        }, "done"),
    ))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {
            "action": "find_element", "label": "Are you signing into [AppName]?", "expected": False,
        }, "device", 1, _tools(), model,
    ))
    assert result["recovered"] is (not prompt_present)


def test_llm_judgment_requires_an_available_current_observation(monkeypatch):
    observation = _observation("")
    observation["source"] = "<hierarchy/>"
    observation["web"] = {"text": "", "elements": []}
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(
        return_value=_reply("finish_step", {
            "success": True, "reason": "The unwanted prompt is absent",
        }, "done"),
    ))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "find_element", "label": "CMSI", "expected": False},
        "device", 1, _tools(), model,
    ))
    assert result["recovered"] is False


def test_llm_assertion_cannot_override_an_unresolved_tool_failure(monkeypatch):
    tools = _tools()
    tools.call.return_value = (_result(error=True), False)
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_observation("Saved")))
    replies = [
        _reply("appium__appium_find_elements", {"strategy": "id", "selector": "current"}, "failed"),
        _reply("finish_step", {"success": True, "reason": "The saved item is visible"}, "done"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "find_element", "label": "Saved"},
        "device", 2, tools, model,
    ))
    assert result["recovered"] is False
    tools.call.assert_awaited_once()


def test_three_unchanged_actions_stop_before_a_fourth(monkeypatch):
    tools = _tools()
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[
        _observation("Save") for _ in range(4)
    ]))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=[
        _reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, str(i))
        for i in range(4)
    ]))))
    result = asyncio.run(mcp_agent._run(SimpleNamespace(), {"action": "click"}, "device", 5, tools, model))
    assert result["recovered"] is False
    assert "No UI progress" in result["error"]
    assert tools.call.await_count == 3
    tools.detach.assert_awaited_once()


def test_guessed_coordinate_taps_never_reach_mcp(monkeypatch):
    tools = _tools()
    observation = _observation("Next")
    observation["source"] = observation["source"].replace(
        "</hierarchy>", '<node bounds="[0,0][0,0]"/></hierarchy>',
    )
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=[
        _reply("mobile__mobile_click_on_screen_at_coordinates", {"x": 540, "y": 1845}, "guess"),
        _reply("mobile__mobile_click_on_screen_at_coordinates", {"x": 50, "y": 40}, "exact"),
    ]))))
    result = asyncio.run(mcp_agent._run(SimpleNamespace(), {"action": "click"}, "device", 2, tools, model))
    assert result["performed"] == 1
    tools.call.assert_awaited_once()
    assert tools.call.await_args.args[1] == {"x": 50, "y": 40}


def test_browser_click_can_fall_back_to_mobile_on_unique_current_native_match(monkeypatch):
    tools = _tools()
    before = _observation("Get started")
    before["source"] = before["source"].replace(
        "<hierarchy>", '<hierarchy><node class="android.webkit.WebView">',
    ).replace("</hierarchy>", "</node></hierarchy>")
    before["web"] = {
        "text": "Get started",
        "elements": [{"index": 2, "name": "Get started", "disabled": False}],
    }
    after = _observation("Work profile setup")
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[before, before, after]))
    monkeypatch.setattr(mcp_agent.webview_cdp, "act_on_index", AsyncMock(return_value={"success": True}))
    replies = [
        _reply("browser_act_on_index", {"action": "click", "index": 2}, "browser"),
        _reply("mobile_tap_browser_index", {"index": 2}, "mobile"),
        _reply("finish_step", _finish("Work profile setup"), "finish"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    client = SimpleNamespace()
    state = {"actions": [], "performed": 0, "progress": 0}

    result = asyncio.run(mcp_agent._run(client, {
        "action": "tap", "expectation": "Work profile setup",
    }, "device", 3, tools, model, state))

    assert result["verified"] is True
    assert result["performed"] == 2
    tools.call.assert_awaited_once_with(
        "mobile__mobile_click_on_screen_at_coordinates", {"x": 50, "y": 40},
        client, "device",
    )
    assert state["action_receipts"][-1]["target"] == "Get started"


@pytest.mark.parametrize(
    "condition", ["missing", "ambiguous_native", "ambiguous_web", "disabled", "nonclickable", "no_webview"],
)
def test_browser_mobile_fallback_rejects_unreliable_target(monkeypatch, condition):
    tools = _tools()
    observation = _observation("Get started")
    observation["source"] = observation["source"].replace(
        "<hierarchy>", '<hierarchy><node class="android.webkit.WebView">',
    ).replace("</hierarchy>", "</node></hierarchy>")
    observation["web"] = {
        "text": "Get started",
        "elements": [{"index": 2, "name": "Get started", "disabled": False}],
    }
    if condition == "missing":
        observation["source"] = observation["source"].replace("Get started", "Other")
    elif condition == "ambiguous_native":
        observation["source"] = observation["source"].replace(
            "</node></hierarchy>",
            '<node text="Get started" clickable="true" bounds="[100,0][200,80]"/></node></hierarchy>',
        )
    elif condition == "ambiguous_web":
        observation["web"]["elements"].append({"index": 3, "name": "Get started"})
    elif condition == "disabled":
        observation["web"]["elements"][0]["disabled"] = True
    elif condition == "nonclickable":
        observation["source"] = observation["source"].replace('clickable="true"', 'clickable="false"')
    else:
        observation["source"] = observation["source"].replace("android.webkit.WebView", "android.widget.FrameLayout")
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    monkeypatch.setattr(mcp_agent.webview_cdp, "act_on_index", AsyncMock(return_value={"success": True}))
    replies = [
        _reply("browser_act_on_index", {"action": "click", "index": 2}, "browser"),
        _reply("mobile_tap_browser_index", {"index": 2}, "fallback"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))

    result = asyncio.run(mcp_agent._run(SimpleNamespace(), {"action": "tap"}, "device", 2, tools, model))

    assert result["recovered"] is False
    assert result["performed"] == 1
    tools.call.assert_not_awaited()


def test_browser_mobile_fallback_requires_unchanged_ui_after_browser_click(monkeypatch):
    tools = _tools()
    before = _observation("Get started")
    before["web"] = {"text": "Get started", "elements": [{"index": 2, "name": "Get started"}]}
    after = _observation("Changed screen")
    after["web"] = before["web"]
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[before, after]))
    monkeypatch.setattr(mcp_agent.webview_cdp, "act_on_index", AsyncMock(return_value={"success": True}))
    replies = [
        _reply("browser_act_on_index", {"action": "click", "index": 2}, "browser"),
        _reply("mobile_tap_browser_index", {"index": 2}, "fallback"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))

    result = asyncio.run(mcp_agent._run(SimpleNamespace(), {"action": "tap"}, "device", 2, tools, model))

    assert result["recovered"] is False
    tools.call.assert_not_awaited()


def test_deadline_cancels_running_tool_and_detaches(monkeypatch):
    tools = _tools()
    canceled = []

    async def slow_call(*args):
        try:
            await asyncio.sleep(10)
        finally:
            canceled.append(True)

    tools.call.side_effect = slow_call
    monkeypatch.setattr(mcp_tools, "get_runtime", lambda: tools)
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_observation("Save")))
    monkeypatch.setenv("APPIUM_LLM_MCP_TIMEOUT_SECONDS", "0.05")
    monkeypatch.setenv("OPENAI_API_BASE", "https://example.test")
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=
        _reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, "act")
    ))))
    context = MagicMock()
    context.__aenter__.return_value = model
    monkeypatch.setattr(mcp_agent, "AsyncAzureOpenAI", lambda **kwargs: context)
    result = asyncio.run(mcp_agent.recover_to_goal(SimpleNamespace(), {"action": "click"}, udid="device"))
    assert result["recovered"] is False
    assert "deadline exceeded" in result["error"]
    assert canceled == [True]
    tools.detach.assert_awaited_once()


def test_dispatch_pins_identity_and_blocks_unsafe_tools():
    pool = mcp_tools.MobileMcpTools()
    session = SimpleNamespace(call_tool=AsyncMock(return_value=_result()))
    pool.sessions = {"mobile-mcp": session, "appium-mcp": session}
    pool._register("mobile-mcp", Tool(
        name="mobile_type_keys", inputSchema={
            "type": "object", "properties": {"device": {"type": "string"}, "text": {"type": "string"}},
            "required": ["device", "text"],
        },
    ))
    pool._register("appium-mcp", Tool(
        name="appium_app_lifecycle", inputSchema={
            "type": "object", "properties": {
                "action": {"type": "string", "enum": ["activate", "clear", "uninstall"]},
                "sessionId": {"type": "string"},
            }, "required": ["action"],
        },
    ))
    client = SimpleNamespace(base_url="http://127.0.0.1:4723", session_id="owned-session")

    async def run():
        await pool.call("mobile__mobile_type_keys", {"text": "test input"}, client, "owned-device")
        assert session.call_tool.await_args.args == ("mobile_type_keys", {"text": "test input", "device": "owned-device"})
        await pool.call("appium__appium_app_lifecycle", {"action": "activate"}, client, "owned-device")
        assert session.call_tool.await_args.args == ("appium_app_lifecycle", {"action": "activate", "sessionId": "owned-session"})
        for name, args in [
            ("mobile__mobile_type_keys", {"text": "test", "device": "another-device"}),
            ("appium__appium_app_lifecycle", {"action": "clear"}),
            ("appium__appium_app_lifecycle", {"action": "uninstall"}),
        ]:
            with pytest.raises(jsonschema.ValidationError):
                await pool.call(name, args, client, "owned-device")
        with pytest.raises(ValueError):
            await pool.call("mobile__mobile_batch_commands", {}, client, "owned-device")
        assert session.call_tool.await_count == 2
        await pool.attach(client)
        await pool.detach(client)
        lifecycle = [call.args[1]["action"] for call in session.call_tool.await_args_list[2:]]
        assert lifecycle == ["attach", "detach"]

    asyncio.run(run())


def test_startup_discovers_schemas_without_device_calls_or_secret_environment(monkeypatch, tmp_path):
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"servers": {
        name: {"command": "node", "args": [name]}
        for name in ("mobile-mcp", "appium-mcp")
    }}))
    child_envs = []
    sessions = {}
    for name, tool in (("mobile-mcp", "mobile_get_screen_size"), ("appium-mcp", "appium_get_window_size")):
        sessions[name] = SimpleNamespace(
            initialize=AsyncMock(), call_tool=AsyncMock(),
            list_tools=AsyncMock(return_value=SimpleNamespace(
                tools=[Tool(name=tool, inputSchema={"type": "object", "properties": {}})],
                nextCursor=None,
            )),
        )

    @asynccontextmanager
    async def stdio(params, **kwargs):
        child_envs.append(params.env)
        yield params.args[0], None

    @asynccontextmanager
    async def session(read, write, **kwargs):
        yield sessions[read]

    monkeypatch.setattr(mcp_tools, "ROOT", tmp_path)
    monkeypatch.setattr(mcp_tools, "stdio_client", stdio)
    monkeypatch.setattr(mcp_tools, "ClientSession", session)
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("APPIUM_TEST_PASSWORD", "unit-test-placeholder")

    async def run():
        async with mcp_tools.MobileMcpTools(path) as pool:
            assert len(pool.definitions()) == 2
            for value in sessions.values():
                value.initialize.assert_awaited_once()
                value.call_tool.assert_not_awaited()

    asyncio.run(run())
    assert all("OPENAI_API_KEY" not in env and "APPIUM_TEST_PASSWORD" not in env for env in child_envs)


def test_recovery_routes_to_mcp_when_enabled(monkeypatch):
    monkeypatch.setenv("APPIUM_LLM_MCP", "1")
    monkeypatch.setenv("APPIUM_LLM_RECOVERY", "1")
    recover = AsyncMock(return_value={"recovered": True, "verified": True, "mode": "mcp"})
    monkeypatch.setattr(mcp_agent, "recover_to_goal", recover)
    client = SimpleNamespace()
    intent = {"action": "click", "label": "Next"}
    result = asyncio.run(llm_agent.recover_to_goal(client, intent, udid="device", max_steps=4))
    assert result["mode"] == "mcp"
    recover.assert_awaited_once_with(client, intent, udid="device", max_steps=4)


@pytest.mark.parametrize("action", [
    "tap", "input", "find_element", "scroll_to_element", "long_press",
    "scroll", "swipe", "back", "home", "press_keycode", "drag", "llm_step",
])
@pytest.mark.parametrize("verification_mode", ["evidence", "llm_judged"])
def test_mobile_ui_steps_observe_before_any_stored_locator_or_fast_path(monkeypatch, action, verification_mode):
    monkeypatch.setenv("APPIUM_LLM_MCP", "1")
    monkeypatch.setenv("APPIUM_LLM_RECOVERY", "1")
    outcome = {"recovered": True, "verified": True, "verified_by": "llm"}
    if verification_mode == "llm_judged":
        outcome.update(verification_mode="llm_judged", reason="Enrollment advanced")
    else:
        outcome["evidence"] = {"source": "native", "text": "Enrollment advanced"}
    recover = AsyncMock(return_value=outcome)
    monkeypatch.setattr(llm_agent, "recover_to_goal", recover)
    client = SimpleNamespace(find_element=AsyncMock(), click=AsyncMock(), send_keys=AsyncMock())
    browser_lookup = AsyncMock()
    monkeypatch.setattr(appium_executor.webview_cdp, "find_element_by_label", browser_lookup)
    intent = {
        "action": action, "udid": "device", "label": "Continue",
        "selector": {"strategy": "accessibility_id", "value": "Next"},
        "step_text": "Complete the setup prerequisites and continue enrollment",
        "expectation": "Enrollment advanced",
    }

    result = asyncio.run(appium_executor.execute_intent(client, intent))

    assert result["success"] is True
    if verification_mode == "llm_judged":
        assert result["verification_mode"] == "llm_judged"
        assert result["reason"] == "Enrollment advanced"
        assert "evidence" not in result
    recover.assert_awaited_once_with(client, intent, udid="device")
    client.find_element.assert_not_awaited()
    client.click.assert_not_awaited()
    browser_lookup.assert_not_awaited()


def test_ui_first_failure_does_not_fall_back_to_the_stale_locator(monkeypatch):
    monkeypatch.setenv("APPIUM_LLM_MCP", "1")
    monkeypatch.setenv("APPIUM_LLM_RECOVERY", "1")
    monkeypatch.setattr(llm_agent, "recover_to_goal", AsyncMock(return_value={
        "recovered": True, "performed": 2, "error": "Goal not verified",
    }))
    client = SimpleNamespace(find_element=AsyncMock())
    monkeypatch.setattr(appium_executor, "_capture_failure_artifacts", AsyncMock(return_value={}))

    result = asyncio.run(appium_executor.execute_intent(client, {
        "action": "tap", "udid": "device",
        "selector": {"strategy": "accessibility_id", "value": "Next"},
    }))

    assert result["success"] is False
    assert "Goal not verified" in result["error"]
    client.find_element.assert_not_awaited()


@pytest.mark.parametrize("flag", ["APPIUM_LLM_MCP", "APPIUM_LLM_RECOVERY"])
def test_android_llm_step_fails_without_agent_instead_of_direct_execution(monkeypatch, flag):
    monkeypatch.setenv("APPIUM_LLM_MCP", "1")
    monkeypatch.setenv("APPIUM_LLM_RECOVERY", "1")
    monkeypatch.setenv(flag, "0")
    recover = AsyncMock()
    monkeypatch.setattr(llm_agent, "recover_to_goal", recover)
    result = asyncio.run(appium_executor.execute_intent(
        SimpleNamespace(), {"action": "llm_step", "udid": "device", "step_text": "Open browser"},
    ))
    assert result["success"] is False
    assert "requires" in result["error"]
    recover.assert_not_awaited()


@pytest.mark.parametrize("kind,absent_text,screen,success", [
    ("assertion", "", "Setup complete", True),
    ("action", "", "Setup complete", False),
    ("assertion", "Unwanted prompt", "Unwanted prompt", False),
])
def test_llm_classifies_original_step_for_completion_guards(monkeypatch, kind, absent_text, screen, success):
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_observation(screen)))
    reply = _reply("finish_step", {
        "success": True, "reason": "Current UI confirms the result",
        "step_kind": kind, "absent_text": absent_text,
    }, "finish")
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=AsyncMock(return_value=reply),
    )))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "llm_step", "step_text": "Check the current screen"},
        "device", 1, _tools(), model,
    ))
    assert result["recovered"] is success


def test_llm_classified_action_succeeds_after_action_and_ui_progress(monkeypatch):
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[
        _observation("Continue"), _observation("Setup"),
    ]))
    replies = [
        _reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, "act"),
        _reply("finish_step", {
            "success": True, "reason": "Setup is visible",
            "step_kind": "action", "absent_text": "",
        }, "finish"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=AsyncMock(side_effect=replies),
    )))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "llm_step", "step_text": "Click Continue"},
        "device", 2, _tools(), model,
    ))
    assert result["verified"] is True
    assert result["performed"] == 1


@pytest.mark.parametrize("flag", ["APPIUM_LLM_MCP", "APPIUM_LLM_RECOVERY"])
def test_explicit_legacy_mode_preserves_direct_execution(monkeypatch, flag):
    monkeypatch.setenv("APPIUM_LLM_MCP", "1")
    monkeypatch.setenv("APPIUM_LLM_RECOVERY", "1")
    monkeypatch.setenv(flag, "0")
    client = SimpleNamespace()
    direct = AsyncMock(return_value={"success": True, "element_id": "legacy"})
    recover = AsyncMock()
    monkeypatch.setattr(appium_executor, "_do_tap", direct)
    monkeypatch.setattr(llm_agent, "recover_to_goal", recover)
    intent = {"action": "tap", "udid": "device"}

    result = asyncio.run(appium_executor.execute_intent(client, intent))

    assert result["element_id"] == "legacy"
    direct.assert_awaited_once_with(client, intent)
    recover.assert_not_awaited()


def test_native_index_uses_live_resource_id_and_handles_prerequisites(monkeypatch):
    tools = _tools()
    before = _observation("Welcome to Chrome")
    before["source"] = (
        '<hierarchy><node text="Welcome to Chrome"/>'
        '<node text="Continue" resource-id="com.android.chrome:id/signin_fre_continue_button" '
        'class="android.widget.Button" enabled="true" clickable="true" '
        'bounds="[63,2027][1017,2153]"/></hierarchy>'
    )
    intermediate = _observation("Accept setup")
    intermediate["source"] = intermediate["source"].replace(
        'text="Accept setup"', 'text="Accept setup" resource-id="com.example:id/consent"',
    )
    after = _observation("Enrollment advanced")
    sources = iter(item["source"] for item in [before, intermediate, intermediate, after])
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path.endswith("/source"):
            return httpx.Response(200, json={"value": next(sources)})
        if request.url.path.endswith("/element"):
            return httpx.Response(200, json={
                "value": {"element-6066-11e4-a52e-4f735466cecf": "live-element"},
            })
        if request.url.path.endswith("/element/live-element/click"):
            return httpx.Response(200, json={"value": None})
        raise AssertionError(f"Unexpected Appium request: {request.method} {request.url.path}")

    monkeypatch.setattr(mcp_agent.webview_cdp, "snapshot", AsyncMock(return_value=None))
    monkeypatch.setattr(mcp_agent.webview_cdp, "foreground_user", AsyncMock(return_value=0))
    monkeypatch.setattr(llm_agent, "_screenshot", AsyncMock(return_value=None))
    monkeypatch.setattr(llm_agent, "screen_scan_enabled", lambda: False)
    replies = [
        _reply("native_act_on_index", {"action": "click", "index": 1}, "chrome"),
        _reply("inspect_current_ui", {}, "inspect-prerequisite"),
        _reply("native_act_on_index", {"action": "click", "index": 0}, "consent"),
        _reply("finish_step", _finish("Enrollment advanced"), "verified"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    intent = {
        "action": "tap", "label": "Continue",
        "selector": {"strategy": "accessibility_id", "value": "Next"},
        "step_text": "Complete prerequisites and continue enrollment",
        "expectation": "Enrollment advanced",
    }

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            client = AppiumRestClient("http://appium.test", "session", http)
            return await mcp_agent._run(client, intent, "device", 4, tools, model)

    result = asyncio.run(run())

    assert result["verified"] is True
    assert result["performed"] == 2
    assert result["verified_by"] == "llm"
    finds = [json.loads(request.content) for request in requests if request.url.path.endswith("/element")]
    assert finds[0] == {
        "using": "id", "value": "com.android.chrome:id/signin_fre_continue_button",
    }
    assert finds[1] == {
        "using": "id", "value": "com.example:id/consent",
    }
    assert sum(request.url.path.endswith("/element/live-element/click") for request in requests) == 2
    tools.call.assert_not_awaited()


@pytest.mark.parametrize("source", ["<hierarchy/>", "invalid source"])
def test_observation_exposes_unreadable_source_without_proving_absence(monkeypatch, source, caplog):
    monkeypatch.setattr(mcp_agent.webview_cdp, "snapshot", AsyncMock(return_value=None))
    monkeypatch.setattr(mcp_agent.webview_cdp, "foreground_user", AsyncMock(return_value=0))
    monkeypatch.setattr(llm_agent, "_screenshot", AsyncMock(return_value=None))
    monkeypatch.setattr(llm_agent, "screen_scan_enabled", lambda: False)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"value": source}),
        )) as http:
            client = AppiumRestClient("http://appium.test", "session", http)
            return await mcp_agent._observe(client, "device")

    with caplog.at_level("INFO"):
        observation = asyncio.run(run())
    ui = json.loads(observation["content"][0]["text"].split("\n", 1)[1])
    assert ui["native_error"]
    assert caplog.records
    assert llm_agent._verification_evidence(
        {"action": "find_element", "label": "Not on screen", "expected": False},
        None, observation["source"], None,
        {"evidence": {"source": "native", "text": "absent"}}, 0,
    ) is None


def test_native_index_fill_uses_live_field_without_logging_its_value(monkeypatch, caplog):
    tools = _tools()
    before = _observation("Account")
    before["source"] = before["source"].replace(
        'text="Account"', 'text="Account" resource-id="com.example:id/account"',
    )
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[before, _observation("Saved")]))
    client = SimpleNamespace(
        find_element=AsyncMock(return_value="live-field"),
        clear=AsyncMock(), send_keys=AsyncMock(),
    )
    value = "sensitive-test-input"
    replies = [
        _reply("native_act_on_index", {"action": "fill", "index": 0, "text": value}, "fill"),
        _reply("finish_step", _finish(), "verified"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    with caplog.at_level("INFO"):
        result = asyncio.run(mcp_agent._run(client, {
            "action": "input", "label": "Account", "expectation": "Saved",
        }, "device", 2, tools, model))

    assert result["verified"] is True
    client.find_element.assert_awaited_once_with(using="id", value="com.example:id/account")
    client.clear.assert_awaited_once_with("live-field")
    client.send_keys.assert_awaited_once_with("live-field", value)
    assert value not in caplog.text


@pytest.mark.parametrize("condition", ["disabled", "hidden", "missing", "fill_without_text"])
def test_native_index_rejects_unavailable_or_incomplete_targets(monkeypatch, condition):
    tools = _tools()
    observation = _observation("Continue")
    args = {"action": "click", "index": 0}
    if condition == "disabled":
        observation["source"] = observation["source"].replace('enabled="true"', 'enabled="false"')
    elif condition == "hidden":
        observation["source"] = observation["source"].replace("<node ", '<node displayed="false" ')
    elif condition == "missing":
        args["index"] = 99
    else:
        args["action"] = "fill"
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    client = SimpleNamespace(find_element=AsyncMock(), click=AsyncMock(), send_keys=AsyncMock())
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=
        _reply("native_act_on_index", args, "unavailable")
    ))))

    result = asyncio.run(mcp_agent._run(client, {"action": "tap"}, "device", 1, tools, model))

    assert result["performed"] == 0
    client.find_element.assert_not_awaited()
    client.click.assert_not_awaited()
    client.send_keys.assert_not_awaited()


def test_coordinate_tap_on_layout_centre_is_rejected(monkeypatch):
    tools = _tools()
    observation = _observation("Continue")
    observation["source"] = observation["source"].replace(
        "<hierarchy>", '<hierarchy><node class="android.widget.FrameLayout" bounds="[0,0][1000,2000]"/>',
    )
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=
        _reply("mobile__mobile_click_on_screen_at_coordinates", {"x": 500, "y": 1000}, "layout")
    ))))

    result = asyncio.run(mcp_agent._run(SimpleNamespace(), {"action": "tap"}, "device", 1, tools, model))

    assert result["performed"] == 0
    tools.call.assert_not_awaited()


def test_successful_tool_with_unchanged_ui_cannot_finish_step(monkeypatch):
    tools = _tools()
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_observation("Continue")))
    replies = [
        _reply("mobile__mobile_click_on_screen_at_coordinates", {"x": 50, "y": 40}, "tap"),
        _reply("finish_step", _finish("Continue"), "not-proof"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))

    result = asyncio.run(mcp_agent._run(SimpleNamespace(), {"action": "tap"}, "device", 2, tools, model))

    assert result["recovered"] is False
    assert result["performed"] == 1


def test_deadline_retains_completed_actions(monkeypatch):
    tools = _tools()
    monkeypatch.setattr(mcp_tools, "get_runtime", lambda: tools)
    calls = 0

    async def observe(*args):
        nonlocal calls
        calls += 1
        if calls > 1:
            await asyncio.sleep(10)
        return _observation("Continue")

    monkeypatch.setattr(mcp_agent, "_observe", observe)
    monkeypatch.setenv("APPIUM_LLM_MCP_TIMEOUT_SECONDS", "0.05")
    monkeypatch.setenv("OPENAI_API_BASE", "https://example.test")
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=
        _reply("mobile__mobile_click_on_screen_at_coordinates", {"x": 50, "y": 40}, "tap")
    ))))
    context = MagicMock()
    context.__aenter__.return_value = model
    monkeypatch.setattr(mcp_agent, "AsyncAzureOpenAI", lambda **kwargs: context)

    result = asyncio.run(mcp_agent.recover_to_goal(SimpleNamespace(), {"action": "tap"}, udid="device"))

    assert result["recovered"] is False
    assert result["performed"] == 1
    assert len(result["actions"]) == 1
    tools.detach.assert_awaited_once()


def test_host_deadline_uses_remaining_budget_without_45_second_cap(monkeypatch):
    monkeypatch.delenv("APPIUM_LLM_MCP_TIMEOUT_SECONDS", raising=False)
    monkeypatch.setattr(mcp_agent.time, "time", lambda: 1000)
    intent = {"step_deadline_unix_ms": 1210000}
    assert mcp_agent._timeout_seconds(intent) == pytest.approx(210)
    monkeypatch.setattr(mcp_agent.time, "time", lambda: 1060)
    assert mcp_agent._timeout_seconds(intent) == pytest.approx(150)


@pytest.mark.parametrize("cap,expected", [("60", 60), ("300", 210)])
def test_configured_cap_cannot_extend_host_deadline(monkeypatch, cap, expected):
    monkeypatch.setattr(mcp_agent.time, "time", lambda: 1000)
    monkeypatch.setenv("APPIUM_LLM_MCP_TIMEOUT_SECONDS", cap)
    assert mcp_agent._timeout_seconds({"step_deadline_unix_ms": 1210000}) == expected


@pytest.mark.parametrize("deadline", [True, "1210000", float("nan"), float("inf"), 0])
def test_invalid_host_deadline_is_rejected(monkeypatch, deadline):
    monkeypatch.delenv("APPIUM_LLM_MCP_TIMEOUT_SECONDS", raising=False)
    with pytest.raises(ValueError, match="deadline"):
        mcp_agent._timeout_seconds({"step_deadline_unix_ms": deadline})


def test_expired_deadline_does_not_acquire_device_or_call_model(monkeypatch):
    monkeypatch.setattr(mcp_agent.time, "time", lambda: 1000)
    runtime = MagicMock()
    monkeypatch.setattr(mcp_tools, "get_runtime", runtime)
    result = asyncio.run(mcp_agent.recover_to_goal(
        SimpleNamespace(), {"step_deadline_unix_ms": 999000}, udid="device",
    ))
    assert result["recovered"] is False
    assert "deadline" in result["error"]
    runtime.assert_not_called()


def test_progressing_agent_can_finish_after_twenty_turns(monkeypatch):
    tools = _tools()
    observations = [_observation(f"Screen {i}") for i in range(22)] + [_observation("Saved")]
    replies = [
        _reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, f"act{i}")
        for i in range(22)
    ] + [_reply("finish_step", _finish(), "done")]
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=observations))
    completions = SimpleNamespace(create=AsyncMock(side_effect=replies))
    model = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "click", "expectation": "Saved"}, "device", None, tools, model,
    ))
    assert result["verified"] is True
    assert result["performed"] == 22
    last_request = completions.create.await_args.kwargs["messages"]
    assert sum(message["role"] == "user" for message in last_request) <= 10
    for index, message in enumerate(last_request):
        if message["role"] == "tool":
            assert last_request[index - 1]["role"] == "assistant"
            assert last_request[index - 1]["tool_calls"][0]["id"] == message["tool_call_id"]


def _login_observation():
    observation = _observation("Sign in")
    observation["source"] = observation["source"].replace(
        "</hierarchy>",
        '<node class="android.widget.EditText" resource-id="example:id/current_account" '
        'enabled="true" bounds="[10,100][300,160]"/></hierarchy>',
    )
    return observation


def _failure(blocker, text="Sign in"):
    return {
        "success": False, "source": "native", "text": text,
        "reason": "The required outcome is not complete", "blocker": blocker,
    }


def test_pending_signin_requires_investigation_instead_of_immediate_failure(monkeypatch, caplog):
    tools = _tools()
    before = _login_observation()
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[
        before, before, before, before, _observation("Saved"),
    ]))
    premature = _failure("goal_not_met")
    del premature["blocker"]
    replies = [
        _reply("finish_step", premature, "premature"),
        _reply("inspect_current_ui", {}, "inspect"),
        _reply("finish_step", _failure("unavailable_controls"), "still-premature"),
        _reply("native_act_on_index", {
            "action": "fill", "index": 1, "text": "test-account-value",
        }, "fill"),
        _reply("finish_step", _finish(), "done"),
    ]
    transcripts = []

    async def create(**kwargs):
        transcripts.append(copy.deepcopy(kwargs["messages"]))
        return replies.pop(0)

    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client = SimpleNamespace(
        find_element=AsyncMock(return_value="current-field"),
        clear=AsyncMock(), send_keys=AsyncMock(),
    )
    with caplog.at_level("INFO"):
        result = asyncio.run(mcp_agent._run(client, {
            "action": "tap", "expectation": "Saved",
            "credentials": {"username": "test-account-value", "password": "test-secret-value"},
        }, "device", 5, tools, model))

    assert result["verified"] is True
    client.send_keys.assert_awaited_once_with("current-field", "test-account-value")
    rejections = [
        message["content"] for message in transcripts[-1]
        if message["role"] == "tool" and message["content"].startswith("Rejected:")
    ]
    assert len(rejections) == 2
    assert "inspect_current_ui" in rejections[0]
    assert "input" in rejections[1].lower()
    assert "test-account-value" not in caplog.text
    assert "test-secret-value" not in caplog.text


@pytest.mark.parametrize("blocker,text", [
    ("authentication_error", "Incorrect password"),
    ("user_action_required", "Approve the sign-in request"),
    ("assertion_failed", "Unexpected prompt"),
])
def test_specific_observed_blockers_stop_without_repeated_login_attempts(monkeypatch, caplog, blocker, text):
    tools = _tools()
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_observation(text)))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(
        return_value=_reply("finish_step", _failure(blocker, text), "blocked"),
    ))))
    with caplog.at_level("INFO"):
        result = asyncio.run(mcp_agent._run(SimpleNamespace(), {
            "action": "find_element" if blocker == "assertion_failed" else "tap",
            "label": "Unexpected prompt", "expected": False,
        }, "device", 2, tools, model))

    assert result["recovered"] is False
    assert result["blocker"] == blocker
    assert f'"blocker": "{blocker}"' in caplog.text
    assert model.chat.completions.create.await_count == 1
    tools.call.assert_not_awaited()
    tools.detach.assert_awaited_once()


@pytest.mark.parametrize("configured", [False, True])
def test_missing_credentials_claim_is_checked_without_logging_values(monkeypatch, caplog, configured):
    tools = _tools()
    monkeypatch.setattr(llm_agent, "credentials", lambda intent: {
        "username": "private-account" if configured else "",
        "password": "private-password" if configured else "",
    })
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_login_observation()))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(
        return_value=_reply("finish_step", _failure("missing_credentials"), "blocked"),
    ))))
    with caplog.at_level("INFO"):
        result = asyncio.run(mcp_agent._run(
            SimpleNamespace(), {"action": "tap"}, "device", 1, tools, model,
        ))

    assert result["recovered"] is False
    assert (result.get("blocker") == "missing_credentials") is not configured
    diagnostics = [
        json.loads(record.getMessage().split("data=", 1)[1])
        for record in caplog.records if "Mobile MCP diagnostic" in record.getMessage()
    ]
    assert diagnostics
    assert diagnostics[0]["credentials"] == {"username": configured, "password": configured}
    assert diagnostics[0]["fields"] == [{
        "source": "native", "index": 1, "enabled": True, "protected": False,
    }]
    assert "private-account" not in caplog.text
    assert "private-password" not in caplog.text


def test_diagnostics_discover_fields_beyond_summary_cap_without_logging_ui(monkeypatch, caplog):
    tools = _tools()
    observation = _login_observation()
    scaffolding = "".join(f'<node text="private-ui-{i}"/>' for i in range(90))
    observation["source"] = observation["source"].replace("<hierarchy>", "<hierarchy>" + scaffolding)
    observation["web"] = {
        "url": "https://private.example/?token=do-not-log",
        "text": "private-page-text",
        "elements": [{
            "index": 4, "role": "textbox", "type": "password",
            "name": "private-field-value", "id": "private-field-id", "disabled": False,
        }],
    }
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(
        return_value=_reply("inspect_current_ui", {}, "inspect"),
    ))))
    with caplog.at_level("INFO"):
        asyncio.run(mcp_agent._run(
            SimpleNamespace(), {"action": "tap"}, "device", 1, tools, model,
        ))

    records = [
        json.loads(record.getMessage().split("data=", 1)[1])
        for record in caplog.records if "Mobile MCP diagnostic" in record.getMessage()
    ]
    assert any(field["source"] == "native" and field["index"] == 91 for field in records[0]["fields"])
    assert any(field["source"] == "web" and field["protected"] for field in records[0]["fields"])
    assert "private-" not in caplog.text
    assert "do-not-log" not in caplog.text
    assert "[native:91]" in llm_agent._native_summary(observation["source"])


def test_browser_prerequisite_can_fill_current_input_and_verify_new_page(monkeypatch):
    tools = _tools()
    before = _observation("")
    before["source"] = "<hierarchy/>"
    before["web"] = {
        "text": "Sign in", "elements": [
            {"index": 2, "tag": "input", "role": "textbox", "type": "email"},
        ],
    }
    after = copy.deepcopy(before)
    after["web"] = {"text": "Saved", "elements": []}
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(side_effect=[before, before, after]))
    act = AsyncMock(return_value={"success": True})
    monkeypatch.setattr(mcp_agent.webview_cdp, "act_on_index", act)
    replies = [
        _reply("inspect_current_ui", {}, "inspect"),
        _reply("browser_act_on_index", {"action": "fill", "index": 2, "text": "test-account"}, "fill"),
        _reply("finish_step", {**_finish(), "source": "web"}, "done"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "tap", "expectation": "Saved"}, "device", 3, tools, model,
    ))
    assert result["verified"] is True
    assert result["verified_by"] == "llm"
    act.assert_awaited_once_with("device", 2, "fill", "test-account")


@pytest.mark.parametrize("screenshot", [None, b"current-screen"])
def test_unavailable_observation_blocker_checks_actual_sources(monkeypatch, screenshot):
    tools = _tools()
    observation = _observation("")
    observation.update(source="<hierarchy/>", shot=screenshot)
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(
        return_value=_reply("finish_step", _failure("observation_unavailable", ""), "blocked"),
    ))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "tap"}, "device", 1, tools, model,
    ))
    assert (result.get("blocker") == "observation_unavailable") == (screenshot is None)
    assert result["recovered"] is False


def test_tool_error_requires_an_actual_tool_failure(monkeypatch):
    tools = _tools()
    tools.call.return_value = (_result(error=True), True)
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=_observation("Sign in")))
    replies = [
        _reply("finish_step", _failure("tool_error"), "invented"),
        _reply("appium__appium_gesture", {"action": "tap", "elementUUID": "observed"}, "act"),
        _reply("finish_step", _failure("tool_error"), "actual"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "tap"}, "device", 3, tools, model,
    ))
    assert result["blocker"] == "tool_error"
    assert result["performed"] == 0
    assert model.chat.completions.create.await_count == 3


def test_unrelated_search_field_does_not_force_input_to_report_missing_goal(monkeypatch):
    tools = _tools()
    observation = _login_observation()
    observation["source"] = observation["source"].replace('text="Sign in"', 'text="Search catalog"')
    monkeypatch.setattr(mcp_agent, "_observe", AsyncMock(return_value=observation))
    replies = [
        _reply("inspect_current_ui", {}, "inspect"),
        _reply("finish_step", {
            "success": False, "blocker": "goal_not_met",
            "reason": "The catalog is visible, but the enrolled device is not",
        }, "missing"),
    ]
    model = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=replies))))
    result = asyncio.run(mcp_agent._run(
        SimpleNamespace(), {"action": "tap", "expectation": "Device enrolled"},
        "device", 2, tools, model,
    ))
    assert result["recovered"] is False
    assert result["blocker"] == "goal_not_met"
    tools.call.assert_not_awaited()
