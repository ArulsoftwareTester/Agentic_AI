import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from appium_server import copilot_generic as agent, copilot_work_profile, llm_agent


ORIGIN = "https://example.test"
PACKAGE = "example.app"
CONFIG = ({ORIGIN}, {PACKAGE}, {11})


def _source(text, *, package=PACKAGE, extra=""):
    return (
        f'<hierarchy><node package="{package}" text="{text}" resource-id="{package}:id/control" '
        f'class="android.widget.Button" clickable="true" bounds="[0,0][100,80]"/>{extra}</hierarchy>'
    )


def _workflow(step, source):
    client = SimpleNamespace(page_source=AsyncMock(return_value=source))
    tools = SimpleNamespace(call=AsyncMock())
    return agent._Workflow(client, "device", tools, step, CONFIG, 20)


@pytest.fixture
def trusted(monkeypatch):
    monkeypatch.setattr(agent.webview_cdp, "foreground_package", AsyncMock(return_value=PACKAGE))
    monkeypatch.setattr(agent.webview_cdp, "foreground_user", AsyncMock(return_value=11))
    monkeypatch.setattr(agent.webview_cdp, "snapshot", AsyncMock(return_value=None))


def test_steps_accept_arbitrary_local_labels_but_reject_compound_or_unknown_steps():
    step = agent._parse_step({
        "action": "llm_step", "step_text": 'Click "A fictional control"',
        "expectation": '"A fictional result"',
    })
    assert (step.action, step.target, step.expected) == ("click", "A fictional control", "A fictional result")
    assert agent._parse_step({"action": "llm_step", "step_text": 'Click "A" and click "B"'}) is None
    assert agent._parse_step({"action": "llm_step", "step_text": 'Click "A"'}) is None
    assert agent._parse_step({"action": "llm_step", "step_text": 'Verify " " is visible'}) is None
    assert agent._parse_step({"action": "llm_step", "step_text": "Sign in"}) is None


def test_navigation_and_explicit_ordered_compound_steps_parse_locally():
    navigation = agent._parse_steps({
        "action": "llm_step", "step_text": "Navigate Microsoft Edge to https://example.test/start",
        "expectation": '"Ready"',
    })
    assert navigation == [agent._Step("navigate", "https://example.test/start", "Ready")]
    compound = agent._parse_steps({
        "action": "llm_step", "step_text": 'Click "First" then tap "Second"',
        "expectation": '"Done"',
    })
    assert compound == [agent._Step("click", "First", "Second"), agent._Step("click", "Second", "Done")]
    for text in (
        "Navigate Edge to https://example.test/start?token=secret",
        "Navigate Edge to https://user:secret@example.test/start",
        "Navigate Edge to https://example.test/start#fragment",
        'Click "First" and then complete setup',
    ):
        assert agent._parse_steps({"action": "llm_step", "step_text": text}) is None


def test_navigation_checks_trust_and_requires_verified_result(trusted, monkeypatch):
    edge = agent._EDGE_PACKAGE
    step = agent._Step("navigate", ORIGIN + "/start", "Ready")
    client = SimpleNamespace(page_source=AsyncMock(return_value=_source("Home")))
    tools = SimpleNamespace(call=AsyncMock(return_value=(SimpleNamespace(isError=False), True)))
    workflow = agent._Workflow(client, "device", tools, step, ({ORIGIN}, {PACKAGE, edge}, {11}), 20)
    snap = {"url": ORIGIN + "/old", "text": "Old page", "elements": []}
    monkeypatch.setattr(agent.webview_cdp, "snapshot", AsyncMock(return_value=snap))

    async def run():
        assert await workflow.handle("observe") == "navigation_ready"
        assert await workflow.handle("navigate") == "acted"
        assert await workflow.handle("navigate") == "rejected"
        assert await workflow.handle("finish") == "rejected"
        monkeypatch.setattr(agent.webview_cdp, "foreground_package", AsyncMock(return_value=edge))
        client.page_source.return_value = _source("Browser", package=edge)
        snap.update(url=ORIGIN + "/landing", text="Ready")
        monkeypatch.setattr(agent.webview_cdp, "foreground_user", AsyncMock(return_value=0))
        assert await workflow.handle("finish") == "rejected"
        monkeypatch.setattr(agent.webview_cdp, "foreground_user", AsyncMock(return_value=11))
        assert await workflow.handle("observe") == "goal_met"
        assert await workflow.handle("finish") == "verified"

    asyncio.run(run())
    tools.call.assert_awaited_once_with(
        "appium__appium_app_lifecycle",
        {"action": "deep_link", "id": edge, "url": ORIGIN + "/start"}, client, "device",
    )


def test_navigation_rejects_untrusted_target_and_unverified_redirect(trusted, monkeypatch):
    edge = agent._EDGE_PACKAGE
    client = SimpleNamespace(page_source=AsyncMock(return_value=_source("Home")))
    tools = SimpleNamespace(call=AsyncMock(return_value=(SimpleNamespace(isError=False), True)))
    workflow = agent._Workflow(
        client, "device", tools, agent._Step("navigate", "https://untrusted.test/path", ""),
        ({ORIGIN}, {PACKAGE, edge}, {11}), 20,
    )
    assert asyncio.run(workflow.handle("navigate")) == "rejected"
    tools.call.assert_not_awaited()

    workflow = agent._Workflow(
        client, "device", tools, agent._Step("navigate", ORIGIN + "/start", ""),
        ({ORIGIN}, {PACKAGE, edge}, {11}), 20,
    )
    assert asyncio.run(workflow.handle("navigate")) == "acted"
    client.page_source.return_value = _source("Browser", package=edge)
    monkeypatch.setattr(agent.webview_cdp, "foreground_package", AsyncMock(return_value=edge))
    monkeypatch.setattr(agent.webview_cdp, "snapshot", AsyncMock(return_value={
        "url": ORIGIN + "/different", "text": "Other", "elements": [],
    }))
    assert asyncio.run(workflow.handle("finish")) == "rejected"


def test_navigation_does_not_verify_an_empty_page(trusted, monkeypatch):
    edge = agent._EDGE_PACKAGE
    client = SimpleNamespace(page_source=AsyncMock(return_value=_source("Home")))
    tools = SimpleNamespace(call=AsyncMock(return_value=(SimpleNamespace(isError=False), True)))
    workflow = agent._Workflow(
        client, "device", tools, agent._Step("navigate", ORIGIN + "/start", ""),
        ({ORIGIN}, {PACKAGE, edge}, {11}), 20,
    )
    assert asyncio.run(workflow.handle("navigate")) == "acted"
    client.page_source.return_value = _source("Browser", package=edge)
    monkeypatch.setattr(agent.webview_cdp, "foreground_package", AsyncMock(return_value=edge))
    monkeypatch.setattr(agent.webview_cdp, "snapshot", AsyncMock(return_value={
        "url": ORIGIN + "/start", "text": "", "elements": [],
    }))
    assert asyncio.run(workflow.handle("finish")) == "rejected"


def test_compound_steps_advance_only_after_each_expected_transition(trusted):
    steps = [agent._Step("click", "First", "Second"), agent._Step("click", "Second", "Done")]
    workflow = _workflow(steps, _source("First"))
    calls = []

    async def dispatch(name, args, client, udid):
        if name == "appium__appium_find_element":
            return SimpleNamespace(isError=False, content=[
                SimpleNamespace(type="text", text="elementId 'local-id'\n"),
            ]), False
        calls.append(name)
        client.page_source.return_value = _source("Second" if len(calls) == 1 else "Done")
        return SimpleNamespace(isError=False), True

    workflow.tools.call.side_effect = dispatch

    async def run():
        assert await workflow.handle("advance") == "rejected"
        assert await workflow.handle("appium_tap") == "acted"
        assert await workflow.handle("finish") == "rejected"
        assert await workflow.handle("observe") == "next_ready"
        assert await workflow.handle("advance") == "advanced"
        assert await workflow.handle("appium_tap") == "acted"
        assert await workflow.handle("finish") == "verified"

    asyncio.run(run())
    assert len(calls) == 2
    assert workflow.performed == 2


def test_compound_never_advances_after_uncertain_action(trusted):
    steps = [agent._Step("click", "First", "Second"), agent._Step("click", "Second", "Done")]
    workflow = _workflow(steps, _source("First"))
    workflow.tools.call.side_effect = [
        (SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text="elementId 'id'\n")]), False),
        (SimpleNamespace(isError=True), True),
    ]

    async def run():
        assert await workflow.handle("appium_tap") == "failed"
        workflow.client.page_source.return_value = _source("Second")
        assert await workflow.handle("advance") == "rejected"
        assert await workflow.handle("appium_tap") == "rejected"

    asyncio.run(run())
    assert workflow.tools.call.await_count == 2


def test_native_mcp_click_requires_new_expected_state(trusted):
    workflow = _workflow(agent._Step("click", "Launch", "Ready"), _source("Launch"))

    async def dispatch(name, args, client, udid):
        if name == "appium__appium_find_element":
            return SimpleNamespace(isError=False, content=[
                SimpleNamespace(type="text", text="elementId 'local-id'\nprivate details"),
            ]), False
        assert name == "appium__appium_gesture"
        assert args == {"action": "tap", "elementUUID": "local-id"}
        client.page_source.return_value = _source("Ready")
        return SimpleNamespace(isError=False), True

    workflow.tools.call.side_effect = dispatch

    async def run():
        assert await workflow.handle("observe") == "native_ready"
        assert await workflow.handle("finish") == "rejected"
        assert await workflow.handle("appium_tap") == "acted"
        assert await workflow.handle("observe") == "goal_met"
        assert await workflow.handle("finish") == "verified"

    asyncio.run(run())
    assert workflow.tools.call.await_count == 2


def test_mobile_mcp_uses_fresh_native_bounds_without_retry(trusted):
    workflow = _workflow(agent._Step("click", "Launch", "Ready"), _source("Launch"))
    workflow.client.get_window_size = AsyncMock(return_value={"width": 100, "height": 80})

    async def dispatch(name, args, client, udid):
        assert name == "mobile__mobile_click_on_screen_at_coordinates"
        assert args == {"x": 50, "y": 40}
        client.page_source.return_value = _source("Ready")
        return SimpleNamespace(isError=False), True

    workflow.tools.call.side_effect = dispatch

    async def run():
        assert await workflow.handle("mobile_tap") == "acted"
        assert await workflow.handle("mobile_tap") == "rejected"
        assert await workflow.handle("finish") == "verified"

    asyncio.run(run())
    workflow.tools.call.assert_awaited_once()


def test_mobile_mcp_rejects_out_of_screen_and_stale_bounds(trusted):
    workflow = _workflow(agent._Step("click", "Launch", "Ready"), _source("Launch"))
    workflow.client.get_window_size = AsyncMock(return_value={"width": 99, "height": 80})
    assert asyncio.run(workflow.handle("mobile_tap")) == "rejected"
    workflow.tools.call.assert_not_awaited()

    async def change_screen():
        workflow.client.page_source.return_value = _source("Different")
        return {"width": 100, "height": 80}

    workflow.client.get_window_size.side_effect = change_screen
    assert asyncio.run(workflow.handle("mobile_tap")) == "rejected"
    workflow.tools.call.assert_not_awaited()


def test_existing_expected_text_cannot_verify_a_click(trusted):
    workflow = _workflow(agent._Step("click", "Launch", "Ready"), _source("Launch", extra='<node text="Ready"/>'))
    assert asyncio.run(workflow.handle("observe")) == "unavailable"
    assert asyncio.run(workflow.handle("appium_tap")) == "rejected"
    workflow.tools.call.assert_not_awaited()


def test_untrusted_or_ambiguous_targets_are_not_actioned(trusted, monkeypatch):
    workflow = _workflow(agent._Step("click", "Launch", "Ready"), _source("Launch", extra=_source("Launch")))
    assert asyncio.run(workflow.handle("observe")) == "unavailable"
    monkeypatch.setattr(agent.webview_cdp, "foreground_user", AsyncMock(return_value=0))
    workflow.client.page_source.return_value = _source("Launch")
    assert asyncio.run(workflow.handle("observe")) == "unavailable"


def test_observation_rejects_foreground_switch(trusted, monkeypatch):
    workflow = _workflow(agent._Step("click", "Launch", "Ready"), _source("Launch"))
    monkeypatch.setattr(
        agent.webview_cdp, "foreground_package",
        AsyncMock(side_effect=[PACKAGE, "example.other"]),
    )
    assert asyncio.run(workflow.handle("observe")) == "unavailable"
    workflow.tools.call.assert_not_awaited()


def test_negative_assertion_requires_complete_browser_evidence(trusted, monkeypatch):
    workflow = _workflow(agent._Step("assert", "Forbidden", "Forbidden", True), _source("Visible"))
    assert asyncio.run(workflow.handle("observe")) == "unavailable"
    snap = {"url": ORIGIN + "/page", "text": "Visible", "elements": []}
    monkeypatch.setattr(agent.webview_cdp, "snapshot", AsyncMock(return_value=snap))
    assert asyncio.run(workflow.handle("observe")) == "goal_met"
    snap["text"] = "x" * agent.webview_cdp._TEXT_LIMIT
    assert asyncio.run(workflow.handle("observe")) == "unavailable"


def test_bridge_output_never_contains_local_ui_or_step_text(trusted, monkeypatch):
    private = "private-example-value"
    workflow = _workflow(agent._Step("assert", private, private), _source(private))
    frames = [{"id": 1, "operation": "observe"}, {"id": 2, "operation": "finish"}, {"done": True}]
    stdin = SimpleNamespace(write=MagicMock(), drain=AsyncMock(), close=MagicMock())
    process = SimpleNamespace(
        stdin=stdin,
        stdout=SimpleNamespace(readline=AsyncMock(side_effect=[
            (json.dumps(frame) + "\n").encode() for frame in frames
        ])),
        stderr=SimpleNamespace(read=AsyncMock(return_value=b"")),
        wait=AsyncMock(return_value=0), returncode=0,
    )
    monkeypatch.setattr(copilot_work_profile.asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    asyncio.run(copilot_work_profile._bridge(workflow))
    sent = b"".join(call.args[0] for call in stdin.write.call_args_list)
    assert private.encode() not in sent
    assert [json.loads(line)["status"] for line in sent.splitlines()] == ["goal_met", "verified"]


def test_generic_route_halts_without_falling_back(monkeypatch):
    monkeypatch.setenv("APPIUM_AGENT_BACKEND", "copilot_generic")
    result = asyncio.run(llm_agent.recover_to_goal(
        SimpleNamespace(), {"action": "llm_step", "step_text": "Open the enrollment page"}, udid="device",
    ))
    assert result["recovered"] is False
    assert result["mode"] == "copilot"
    assert "Unsupported" in result["error"]
