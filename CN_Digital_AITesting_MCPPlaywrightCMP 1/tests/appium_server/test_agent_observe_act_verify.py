"""Shared agent behavior, without a live device or model service."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from appium_server import appium_executor as executor
from appium_server import llm_agent as agent
from appium_server import webview_cdp as cdp
from appium_server.appium_intent_adapter import to_executor_intent
from appium_server.appium_rest_client import AppiumRestError


@pytest.fixture(autouse=True)
def legacy_action_protocol(monkeypatch):
    monkeypatch.setenv("APPIUM_LLM_MCP", "0")


def _client(source="<hierarchy/>"):
    return SimpleNamespace(
        page_source=AsyncMock(return_value=source),
        screenshot=AsyncMock(return_value=b"screen"),
        find_element=AsyncMock(),
        click=AsyncMock(),
        send_keys=AsyncMock(),
        execute_script=AsyncMock(),
    )


@pytest.fixture
def observation(monkeypatch):
    snapshot = AsyncMock(return_value={
        "url": "https://example.test/items", "title": "Items",
        "text": "Items", "elements": [{"index": 0, "name": "Open"}],
    })
    monkeypatch.setattr(cdp, "snapshot", snapshot)
    monkeypatch.setattr(cdp, "foreground_user", AsyncMock(return_value=0))
    monkeypatch.setattr(agent.screen_scan, "scan", AsyncMock(return_value=[]))
    monkeypatch.setattr(agent.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(agent, "recovery_enabled", lambda: True)
    monkeypatch.setattr(agent, "vision_enabled", lambda: True)
    return snapshot


def test_visible_tab_wins_over_background_login():
    login = SimpleNamespace(
        url="https://login.microsoftonline.com/old",
        evaluate=AsyncMock(return_value=False),
    )
    visible = SimpleNamespace(
        url="https://example.test/items",
        evaluate=AsyncMock(return_value=True),
    )
    browser = SimpleNamespace(contexts=[SimpleNamespace(pages=[visible, login])])
    assert asyncio.run(cdp._pick_page(browser)) is visible


@pytest.mark.parametrize(
    ("user", "expected"),
    [(0, "localabstract:chrome_devtools_remote_17316"),
     (17, "localabstract:chrome_devtools_remote_14384")],
)
def test_cdp_discovers_foreground_user_process_socket(monkeypatch, user, expected):
    ps = (
        b"USER PID NAME\nu0_a310 17316 com.microsoft.emmx\n"
        b"u17_a310 14384 com.microsoft.emmx\n"
    )
    sockets = (
        b"Num RefCount Protocol Flags Type St Inode Path\n"
        b"0: 2 0 00010000 0001 01 1 @chrome_devtools_remote_17316\n"
        b"0: 2 0 00010000 0001 01 2 @chrome_devtools_remote_14384\n"
    )
    processes = [
        SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(ps, b""))),
        SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(sockets, b""))),
    ]
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", AsyncMock(side_effect=processes))

    assert asyncio.run(cdp._foreground_browser_socket("device", "com.microsoft.emmx", user)) == (expected, False)


@pytest.mark.parametrize(
    "ps",
    [
        b"USER PID NAME\nu17_a310 14384 com.microsoft.emmx\n",
        b"USER PID NAME\nu0_a310 1 com.microsoft.emmx\nu0_a310 2 com.microsoft.emmx\n",
    ],
)
def test_cdp_does_not_choose_another_user_or_ambiguous_process(monkeypatch, ps):
    proc = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(ps, b"")))
    create = AsyncMock(return_value=proc)
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", create)

    assert asyncio.run(cdp._foreground_browser_socket("device", "com.microsoft.emmx", 0)) == (None, False)
    assert create.await_count == 1


def test_cdp_allows_generic_for_single_process_without_specific_socket(monkeypatch):
    ps = b"USER PID NAME\nu0_a310 17316 com.microsoft.emmx\n"
    sockets = b"Num RefCount Protocol Flags Type St Inode Path\n"
    processes = [
        SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(ps, b""))),
        SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(sockets, b""))),
    ]
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", AsyncMock(side_effect=processes))

    assert asyncio.run(cdp._foreground_browser_socket("device", "com.microsoft.emmx", 0)) == (None, True)


@pytest.mark.parametrize("specific", [True, False])
def test_cdp_uses_foreground_socket_or_generic_fallback(monkeypatch, specific):
    monkeypatch.setattr(cdp, "foreground_package", AsyncMock(return_value="com.microsoft.emmx"))
    monkeypatch.setattr(cdp, "foreground_user", AsyncMock(return_value=0))
    socket = "localabstract:chrome_devtools_remote_17316" if specific else None
    monkeypatch.setattr(cdp, "_foreground_browser_socket", AsyncMock(return_value=(socket, True)))
    proc = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(b"", None)))
    forward = AsyncMock(return_value=proc)
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", forward)
    response = SimpleNamespace(
        status_code=200,
        json=lambda: {"Browser": "EdgA/158", "Android-Package": "com.microsoft.emmx"},
    )
    http = SimpleNamespace(get=AsyncMock(return_value=response))
    context = MagicMock()
    context.__aenter__.return_value = http
    monkeypatch.setattr(cdp.httpx, "AsyncClient", lambda **kwargs: context)

    assert asyncio.run(cdp.ensure_endpoint("device")) == f"http://127.0.0.1:{cdp._local_port('device')}"
    assert forward.await_args.args[-1] == (socket or cdp._SOCKET)


def test_cdp_tries_generic_socket_when_specific_endpoint_is_unreachable(monkeypatch):
    monkeypatch.setattr(cdp, "foreground_package", AsyncMock(return_value="com.microsoft.emmx"))
    monkeypatch.setattr(cdp, "foreground_user", AsyncMock(return_value=0))
    specific = "localabstract:chrome_devtools_remote_17316"
    monkeypatch.setattr(cdp, "_foreground_browser_socket", AsyncMock(return_value=(specific, True)))
    proc = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(b"", None)))
    forward = AsyncMock(return_value=proc)
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", forward)
    response = SimpleNamespace(
        status_code=200,
        json=lambda: {"Browser": "EdgA/158", "Android-Package": "com.microsoft.emmx"},
    )
    get = AsyncMock(side_effect=[cdp.httpx.ConnectError("unreachable"), response])
    context = MagicMock()
    context.__aenter__.return_value = SimpleNamespace(get=get)
    monkeypatch.setattr(cdp.httpx, "AsyncClient", lambda **kwargs: context)

    assert asyncio.run(cdp.ensure_endpoint("device")) == f"http://127.0.0.1:{cdp._local_port('device')}"
    assert [call.args[-1] for call in forward.await_args_list] == [specific, cdp._SOCKET]
    assert get.await_count == 2


def test_cdp_rejects_an_endpoint_for_a_different_foreground_app(monkeypatch):
    monkeypatch.setattr(cdp, "foreground_package", AsyncMock(return_value="com.microsoft.emmx"))
    monkeypatch.setattr(cdp, "foreground_user", AsyncMock(return_value=0))
    monkeypatch.setattr(cdp, "_foreground_browser_socket", AsyncMock(return_value=(None, True)))
    proc = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(b"", None)))
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    response = SimpleNamespace(
        status_code=200, json=lambda: {"Browser": "Chrome/158", "Android-Package": "com.android.chrome"},
    )
    context = MagicMock()
    get = AsyncMock(return_value=response)
    context.__aenter__.return_value = SimpleNamespace(get=get)
    monkeypatch.setattr(cdp.httpx, "AsyncClient", lambda **kwargs: context)

    assert asyncio.run(cdp.ensure_endpoint("device")) is None
    get.assert_awaited_once()


@pytest.mark.parametrize("changed", ["package", "user"])
def test_cdp_rejects_foreground_change_during_connection(monkeypatch, changed):
    packages = ["com.microsoft.emmx", "com.android.chrome" if changed == "package" else "com.microsoft.emmx"]
    users = [0, 17 if changed == "user" else 0]
    monkeypatch.setattr(cdp, "foreground_package", AsyncMock(side_effect=packages))
    monkeypatch.setattr(cdp, "foreground_user", AsyncMock(side_effect=users))
    monkeypatch.setattr(cdp, "_foreground_browser_socket", AsyncMock(return_value=(None, True)))
    proc = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(b"", None)))
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    response = SimpleNamespace(
        status_code=200,
        json=lambda: {"Browser": "EdgA/158", "Android-Package": "com.microsoft.emmx"},
    )
    context = MagicMock()
    context.__aenter__.return_value = SimpleNamespace(get=AsyncMock(return_value=response))
    monkeypatch.setattr(cdp.httpx, "AsyncClient", lambda **kwargs: context)

    assert asyncio.run(cdp.ensure_endpoint("device")) is None


@pytest.mark.parametrize("user,discovery", [(0, (None, False)), (None, (None, False))])
def test_cdp_does_not_fallback_to_unverified_generic_socket(monkeypatch, user, discovery):
    monkeypatch.setattr(cdp, "foreground_package", AsyncMock(return_value="com.microsoft.emmx"))
    monkeypatch.setattr(cdp, "foreground_user", AsyncMock(return_value=user))
    monkeypatch.setattr(cdp, "_foreground_browser_socket", AsyncMock(return_value=discovery))
    forward = AsyncMock()
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", forward)

    assert asyncio.run(cdp.ensure_endpoint("device")) is None
    forward.assert_not_awaited()


def test_cdp_rejects_generic_socket_without_package_identity(monkeypatch):
    monkeypatch.setattr(cdp, "foreground_package", AsyncMock(return_value="com.microsoft.emmx"))
    monkeypatch.setattr(cdp, "foreground_user", AsyncMock(return_value=0))
    monkeypatch.setattr(cdp, "_foreground_browser_socket", AsyncMock(return_value=(None, True)))
    proc = SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(b"", None)))
    monkeypatch.setattr(cdp.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    response = SimpleNamespace(status_code=200, json=lambda: {"Browser": "EdgA/158"})
    context = MagicMock()
    context.__aenter__.return_value = SimpleNamespace(get=AsyncMock(return_value=response))
    monkeypatch.setattr(cdp.httpx, "AsyncClient", lambda **kwargs: context)

    assert asyncio.run(cdp.ensure_endpoint("device")) is None


def test_hidden_web_tab_is_not_context_for_visible_blank_tab():
    hidden = SimpleNamespace(
        url="https://example.test/old",
        evaluate=AsyncMock(return_value=False),
    )
    blank = SimpleNamespace(
        url="about:blank",
        evaluate=AsyncMock(return_value=True),
    )
    browser = SimpleNamespace(contexts=[SimpleNamespace(pages=[hidden, blank])])
    assert asyncio.run(cdp._pick_page(browser)) is None


def test_agent_refreshes_both_surfaces_and_carries_history(monkeypatch, observation):
    observation.side_effect = [
        {"url": "https://example.test/items", "text": "Items", "elements": []},
        {"url": "https://example.test/done", "text": "Saved", "elements": []},
    ]
    client = _client('<hierarchy><node text="Native permission" bounds="[0,0][100,80]"/></hierarchy>')
    ask = AsyncMock(side_effect=[
        {"action": "click", "native_index": 0, "reason": "Allow"},
        {"action": "verify_ok", "reason": "Saved is visible"},
    ])
    monkeypatch.setattr(agent, "_ask_llm", ask)
    intent = {
        "action": "find_element", "label": "Saved",
        "step_history": [{"step": "Open items", "success": True}],
    }
    result = asyncio.run(agent.recover_to_goal(client, intent, udid="device", max_steps=3))
    assert result["verified"] is True
    assert result["verified_by"] == "web"
    assert result["evidence"]["url"] == "https://example.test/done"
    assert client.page_source.await_count == 2
    assert observation.await_count == 2
    prompt = ask.await_args_list[0].args[0]
    assert "Native permission" in prompt
    assert "Open items" in prompt
    assert "https://example.test/items" in prompt
    assert "Allow" in ask.await_args_list[1].args[0]


def test_verified_recovery_does_not_repeat_native_locator(monkeypatch):
    client = _client()
    monkeypatch.setattr(executor, "webview_contains_text", AsyncMock(return_value=False))
    locate = AsyncMock(side_effect=AssertionError("must not retry stale native selector"))
    monkeypatch.setattr(executor, "_locate_with_self_healing", locate)
    monkeypatch.setattr(agent, "recover_to_goal", AsyncMock(return_value={
        "recovered": True, "verified": True, "verified_by": "vision",
        "evidence": {"source": "vision", "text": "Saved"}, "actions": [],
    }))
    result = asyncio.run(executor._do_find_element(client, {
        "action": "find_element", "label": "Saved", "udid": "device", "wait": 15,
        "selector": {"strategy": "id", "value": "obsolete"},
    }))
    assert result["success"] is True
    assert result["fallback"] == "vision_verify"
    locate.assert_not_awaited()


def test_readable_wrong_page_does_not_verify_goal(monkeypatch, observation):
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(return_value={
        "action": "verify_ok", "reason": "Looks done",
    }))
    result = asyncio.run(agent.recover_to_goal(
        _client(), {"action": "find_element", "label": "Saved"}, udid="device", max_steps=1,
    ))
    assert result.get("verified") is not True
    assert result["recovered"] is False


@pytest.mark.parametrize("expected,text", [(True, "Items"), (False, "Saved")])
def test_verify_requires_evidence_matching_polarity(monkeypatch, observation, expected, text):
    observation.return_value["text"] = text
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(return_value={
        "action": "verify_ok", "reason": "Done",
        "evidence": {"source": "web", "text": "Saved"},
    }))
    result = asyncio.run(agent.recover_to_goal(
        _client(), {"action": "find_element", "label": "Saved", "expected": expected},
        udid="device", max_steps=1,
    ))
    assert result.get("verified") is not True


def test_vision_evidence_is_not_limited_to_work_profiles(monkeypatch, observation):
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(return_value={
        "action": "verify_ok", "reason": "Screenshot shows Saved",
        "evidence": {"source": "vision", "text": "Saved"},
    }))
    result = asyncio.run(agent.recover_to_goal(
        _client(), {"action": "find_element", "label": "Saved"}, udid="device", max_steps=1,
    ))
    assert result["verified"] is True
    assert result["verified_by"] == "vision"
    assert result["evidence"]["text"] == "Saved"


@pytest.mark.parametrize("action", ["tap", "input"])
def test_progress_without_verified_outcome_is_not_success(monkeypatch, action):
    missing = AppiumRestError(404, "no such element", "POST /element")
    monkeypatch.setattr(executor, "_locate_with_self_healing", AsyncMock(side_effect=missing))
    monkeypatch.setattr(agent, "recover_to_goal", AsyncMock(return_value={
        "recovered": False, "verified": False, "progress": 3,
        "actions": ["back", "home"], "error": "goal not reached",
    }))
    result = asyncio.run(executor.execute_intent(_client(), {
        "action": action, "label": "Save",
        "selector": {"strategy": "id", "value": "missing"},
    }))
    assert result["success"] is False


def test_adapter_preserves_context_and_account_for_recovery():
    history = [{"step": "Open items", "success": True}]
    intent = to_executor_intent({
        "action": "verify", "label": "Saved", "step_text": "Verify saved items",
        "step_history": history, "account": {"username": "test", "password": "test"},
        "expectation": "Saved confirmation is visible", "expected": True,
    })
    assert intent["step_history"] == history
    assert intent["account"] == {"username": "test", "password": "test"}
    assert intent["expectation"] == "Saved confirmation is visible"
    assert intent["expected"] is True
    assert "Saved confirmation is visible" in agent.goal_text(intent)


def test_history_limit_keeps_newest_completed_results():
    history = [
        {"step_no": 1, "result": "x" * 5900},
        {"step_no": 2, "step_text": "Open settings", "status": "passed"},
        {"step_no": 3, "step_text": "Start account setup", "status": "warning"},
    ]
    context = agent._step_history({"step_history": history})
    assert len(context) <= 6000
    assert json.loads(context) == history[1:]


def test_invalid_action_refreshes_instead_of_aborting(monkeypatch, observation):
    observation.side_effect = [
        {"url": "https://example.test/items", "text": "Items", "elements": []},
        {"url": "https://example.test/done", "text": "Saved", "elements": []},
    ]
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(side_effect=[
        {"action": "click", "index": 999, "reason": "Open"},
        {"action": "verify_ok", "reason": "Saved is visible"},
    ]))
    monkeypatch.setattr(agent, "_execute", AsyncMock(side_effect=agent.LLMRecoveryError("stale index")))
    result = asyncio.run(agent.recover_to_goal(
        _client(), {"action": "find_element", "label": "Saved"}, udid="device", max_steps=3,
    ))
    assert result["verified"] is True
    assert "stale index" in " ".join(result["actions"])


def test_native_screen_does_not_poll_for_browser_document(monkeypatch, observation):
    observation.return_value = None
    client = _client('<hierarchy><node text="Your changes were saved successfully"/></hierarchy>')
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(return_value={
        "action": "verify_ok", "reason": "Saved confirmation visible",
    }))
    result = asyncio.run(agent.recover_to_goal(
        client, {"action": "find_element", "label": "changes were saved"},
        udid="device", max_steps=1,
    ))
    assert result["verified_by"] == "native"
    observation.assert_awaited_once()
    agent.asyncio.sleep.assert_not_awaited()


def test_negative_verify_cannot_ignore_native_overlay(monkeypatch, observation):
    client = _client('<hierarchy><node text="Saved"/></hierarchy>')
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(return_value={
        "action": "verify_ok", "reason": "Absent on web",
        "evidence": {"source": "vision", "text": "No Saved message"},
    }))
    result = asyncio.run(agent.recover_to_goal(
        client, {"action": "find_element", "label": "Saved", "expected": False},
        udid="device", max_steps=1,
    ))
    assert result["recovered"] is False


def test_click_goal_is_verified_after_action_without_double_click(monkeypatch, observation):
    missing = AppiumRestError(404, "no such element", "POST /element")
    client = _client()
    locate = AsyncMock(side_effect=missing)
    monkeypatch.setattr(executor, "_locate_with_self_healing", locate)
    monkeypatch.setattr(agent, "recover_to_goal", AsyncMock(return_value={
        "recovered": True, "verified": True, "performed": 1,
        "verified_by": "web", "evidence": {"source": "web", "text": "Saved"},
        "actions": ["click Save", "verify Saved"],
    }))
    result = asyncio.run(executor._do_tap(client, {
        "action": "tap", "label": "Save",
        "selector": {"strategy": "id", "value": "old-save"},
    }))
    assert result["success"] is True
    locate.assert_awaited_once()
    client.click.assert_not_awaited()


def test_session_loss_reaches_dispatcher(monkeypatch, observation):
    client = _client()
    client.page_source.side_effect = AppiumRestError(
        500, "instrumentation process is not running", "GET /source",
    )
    with pytest.raises(AppiumRestError, match="instrumentation"):
        asyncio.run(agent.recover_to_goal(
            client, {"action": "find_element", "label": "Saved"},
            udid="device", max_steps=1,
        ))


def test_click_goal_cannot_pass_before_requested_action(monkeypatch, observation):
    observation.return_value["text"] = "Saved"
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(return_value={
        "action": "verify_ok", "reason": "Saved already visible",
        "evidence": {"source": "web", "text": "Saved"},
    }))
    result = asyncio.run(agent.recover_to_goal(
        _client(), {"action": "tap", "label": "Save"}, udid="device", max_steps=1,
    ))
    assert result["recovered"] is False
    assert "within 1 actions" in result["error"]


def test_unlisted_index_is_rejected_before_tool_call(monkeypatch):
    action = AsyncMock()
    monkeypatch.setattr(cdp, "act_on_index", action)
    with pytest.raises(agent.LLMRecoveryError, match="current observation"):
        asyncio.run(agent._execute(
            _client(), "device", {"elements": [{"index": 0}]},
            {"action": "click", "index": 7}, [],
        ))
    action.assert_not_awaited()


@pytest.mark.parametrize("decision", [
    {"action": "click", "using": "accessibility id", "value": "Sign in"},
    {"action": "fill", "using": "id", "value": "invented-password", "text": "test"},
    {"action": "tap_xy", "x": 540, "y": 1800},
    {"action": "click", "native_index": 99},
])
def test_ungrounded_decisions_never_reach_device(monkeypatch, observation, decision):
    client = _client()
    device_action = AsyncMock()
    monkeypatch.setattr(agent, "_device_action", device_action)
    with pytest.raises(agent.LLMRecoveryError):
        asyncio.run(agent._execute(
            client, "device", observation.return_value, decision, [],
            source='<hierarchy><node text="Sign in" bounds="[10,20][110,80]"/></hierarchy>',
        ))
    client.find_element.assert_not_awaited()
    client.click.assert_not_awaited()
    device_action.assert_not_awaited()


def test_native_index_uses_observed_bounds_not_model_coordinates(monkeypatch):
    execute = AsyncMock(return_value=(True, "tap_bounds"))
    monkeypatch.setattr(agent, "_device_action", execute)
    source = '<hierarchy><node text="Next" bounds="[62,2190][1017,2316]"/></hierarchy>'
    assert "[native:0]" in agent._native_summary(source)
    asyncio.run(agent._execute(
        _client(), "device", None, {"action": "click", "native_index": 0}, [],
        source=source, cross_user=True,
    ))
    assert execute.await_args.args[1]["bounds"] == "[62,2190][1017,2316]"
    assert execute.await_args.kwargs["cross_user"] is True


def test_native_fill_uses_observed_input(monkeypatch):
    client = _client()
    client.clear = AsyncMock()
    client.find_element.return_value = "field"
    asyncio.run(agent._execute(
        client, "device", None, {"action": "fill", "native_index": 0, "text": "test"}, [],
        source='<hierarchy><node text="" resource-id="example:id/input" bounds="[0,0][100,80]"/></hierarchy>',
    ))
    client.find_element.assert_awaited_once_with(using="id", value="example:id/input")
    client.send_keys.assert_awaited_once_with("field", "test")


def test_bounds_in_page_text_are_not_an_observed_target(monkeypatch, observation):
    observation.return_value = None
    client = _client()
    client.page_source.side_effect = [
        '<hierarchy><node text="Target [1,2][3,4]" bounds="[0,0][100,80]"/></hierarchy>',
        '<hierarchy><node text="Saved"/></hierarchy>',
    ]
    execute = AsyncMock()
    monkeypatch.setattr(agent, "_device_action", execute)
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(side_effect=[
        {"action": "tap_bounds", "bounds": "[1,2][3,4]"},
        {"action": "verify_ok", "evidence": {"source": "native", "text": "Saved"}},
    ]))
    result = asyncio.run(agent.recover_to_goal(
        client, {"action": "find_element", "label": "Saved"}, udid="device", max_steps=2,
    ))
    assert result["verified"] is True
    execute.assert_not_awaited()
    assert "not on the current screen" in " ".join(result["actions"])


def test_first_locator_miss_enters_agent_without_polling(monkeypatch):
    client = _client()
    client.find_element.side_effect = AppiumRestError(404, "no such element", "POST /element")
    slow = AsyncMock(side_effect=AssertionError("must not spend recovery budget polling"))
    monkeypatch.setattr(executor, "_locate_with_self_healing", slow)
    monkeypatch.setattr(agent, "recovery_enabled", lambda: True)
    recovery = AsyncMock(return_value={"verified": True, "evidence": {"source": "web", "text": "Saved"}})
    monkeypatch.setattr(agent, "recover_to_goal", recovery)
    result = asyncio.run(executor._locate_or_recover(
        client, {"udid": "device", "wait": 15}, "accessibility id", "Continue",
    ))
    assert result[2]["verified"] is True
    slow.assert_not_awaited()
    recovery.assert_awaited_once()


def test_original_case_context_survives_adapter_and_reaches_prompt():
    context = {
        "instructions": "Open settings. Complete the account setup wizard.",
        "expected_result": "Account registration completes without a second sign-in.",
        "preconditions": "Use the existing test session.",
    }
    intent = to_executor_intent({
        "action": "click", "label": "Continue", "case_context": context,
        "step_text": "Click Continue", "expectation": "",
    })
    prompt = agent._web_prompt(intent, {"text": "Account", "elements": []}, [], {})
    assert intent["case_context"] == context
    assert context["instructions"] in prompt
    assert context["expected_result"] in prompt
    assert "not permission to execute later steps" in prompt


def test_rejected_guesses_refresh_then_use_real_web_inputs(monkeypatch, observation):
    observation.return_value = {
        "text": "Sign in", "elements": [
            {"index": 0, "name": "Password", "type": "password"},
            {"index": 1, "name": "Sign in", "tag": "button"},
        ],
    }

    async def act(udid, index, action, text):
        if action == "click":
            observation.return_value = {"text": "Saved", "elements": []}
        return {"success": True}

    execute = AsyncMock(side_effect=act)
    monkeypatch.setattr(cdp, "act_on_index", execute)
    monkeypatch.setattr(agent, "_ask_llm", AsyncMock(side_effect=[
        {"action": "tap_xy", "x": 540, "y": 1800},
        {"action": "fill", "using": "id", "value": "password", "text": "test"},
        {"action": "click", "using": "accessibility id", "value": "Sign in"},
        {"action": "fill", "index": 0, "text": "test"},
        {"action": "click", "index": 1},
        {"action": "verify_ok", "evidence": {"source": "web", "text": "Saved"}},
    ]))
    client = _client()
    result = asyncio.run(agent.recover_to_goal(
        client, {"action": "tap", "label": "Saved"}, udid="device", max_steps=6,
    ))
    assert result["verified"] is True
    assert result["performed"] == 2
    assert execute.await_args_list[0].args == ("device", 0, "fill", "test")
    assert execute.await_args_list[1].args == ("device", 1, "click", "")
    client.find_element.assert_not_awaited()
    assert observation.await_count == 6


@pytest.mark.parametrize("body", [
    '{"value":{"error":"invalid selector","message":"Bad XPath"}}',
    "Could not parse selector expression new UiSelector().Continue",
])
def test_invalid_selector_reaches_agent(monkeypatch, body):
    error = AppiumRestError(400, body, "POST /element")
    monkeypatch.setattr(executor, "_locate_with_self_healing", AsyncMock(side_effect=error))
    recovery = AsyncMock(return_value={
        "verified": True, "evidence": {"source": "native", "text": "Saved"},
    })
    monkeypatch.setattr(agent, "recover_to_goal", recovery)
    result = asyncio.run(executor._locate_or_recover(
        _client(), {"action": "tap", "label": "Save"}, "xpath", "broken",
    ))
    assert result[2]["verified"] is True
    recovery.assert_awaited_once()


@pytest.mark.parametrize("status,body", [
    (400, "invalid argument: unsupported command"),
    (500, "server unavailable"),
    (404, "invalid session id"),
])
def test_non_locator_error_does_not_start_agent(monkeypatch, status, body):
    error = AppiumRestError(status, body, "POST /element")
    monkeypatch.setattr(executor, "_locate_with_self_healing", AsyncMock(side_effect=error))
    recovery = AsyncMock()
    monkeypatch.setattr(agent, "recover_to_goal", recovery)
    with pytest.raises(AppiumRestError):
        asyncio.run(executor._locate_or_recover(
            _client(), {"action": "tap"}, "id", "save",
        ))
    recovery.assert_not_awaited()


def test_verify_invalid_selector_reaches_agent(monkeypatch):
    error = AppiumRestError(400, "invalid selector", "POST /element")
    monkeypatch.setattr(executor, "webview_contains_text", AsyncMock(return_value=None))
    monkeypatch.setattr(executor, "_locate_with_self_healing", AsyncMock(side_effect=error))
    recovery = AsyncMock(return_value={
        "verified": True, "evidence": {"source": "native", "text": "Saved"},
    })
    monkeypatch.setattr(agent, "recover_to_goal", recovery)
    result = asyncio.run(executor._do_find_element(_client(), {
        "action": "find_element", "label": "Saved",
        "selector": {"strategy": "xpath", "value": "broken"},
    }))
    assert result["success"] is True
    recovery.assert_awaited_once()


def test_system_transition_is_observed_before_action(monkeypatch, observation):
    observation.return_value = None
    next_ui = '<hierarchy><node text="Set up account" package="example.system.setup" bounds="[0,0][100,80]"/></hierarchy>'
    client = _client()
    client.page_source.side_effect = [
        next_ui, '<hierarchy><node text="Saved"/></hierarchy>',
    ]
    client.attribute = AsyncMock(return_value="example.system.setup")

    async def find(*, using, value):
        if value == "Continue":
            if using == "-android uiautomator":
                raise AppiumRestError(400, "Could not parse selector expression", "POST /element")
            raise AppiumRestError(404, "no such element", "POST /element")
        return "next-button"

    client.find_element.side_effect = find
    monkeypatch.setattr(cdp, "find_element_by_label", AsyncMock(return_value=None))
    ask = AsyncMock(side_effect=[
        {"action": "click", "native_index": 0,
         "reason": "Account setup is required to complete the step"},
        {"action": "verify_ok", "reason": "Saved confirmation is visible",
         "evidence": {"source": "native", "text": "Saved"}},
    ])
    monkeypatch.setattr(agent, "_ask_llm", ask)
    result = asyncio.run(executor._do_tap(client, {
        "action": "tap", "label": "Continue", "udid": "device",
        "app_package": "example.app", "step_text": "Complete account setup",
        "expectation": "Saved confirmation is visible",
        "step_history": [{"step_text": "Open settings", "status": "passed"}],
        "selector": {"strategy": "accessibility_id", "value": "Continue"},
    }))
    assert result["success"] is True
    assert result["fallback"] == "llm_verified"
    client.click.assert_not_awaited()
    client.execute_script.assert_awaited_once()
    prompt = ask.await_args_list[0].args[0]
    assert "Complete account setup" in prompt
    assert "Saved confirmation is visible" in prompt
    assert "Open settings" in prompt
    assert "example.system.setup" in prompt
