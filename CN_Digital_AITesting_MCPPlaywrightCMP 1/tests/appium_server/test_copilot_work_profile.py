import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from appium_server import appium_executor, copilot_work_profile as copilot, llm_agent, mcp_tools


ORIGIN = "https://example.test"
SETUP = "example.setup"
CONSENT = "example.consent"
CONFIG = (ORIGIN, SETUP, CONSENT)


def _source(package, heading, button, *, duplicate=False):
    node = (
        f'<node package="{package}" text="{button}" class="android.widget.Button" '
        'enabled="true" clickable="true" bounds="[10,20][110,80]"/>'
    )
    return (
        f'<hierarchy><node package="{package}" text="{heading}"/>'
        + node + (node if duplicate else "") + '<node text="private-example-value"/></hierarchy>'
    )


def _web(name="Get started", url=ORIGIN + "/enroll"):
    return {
        "url": url, "text": "How to set up your device and work profile private-example-value",
        "elements": [{"index": 2, "role": "button", "name": name, "disabled": False}],
    }


def _workflow(stage, source, tools=None):
    client = SimpleNamespace(page_source=AsyncMock(return_value=source))
    tools = tools or SimpleNamespace(call=AsyncMock())
    return copilot._Workflow(client, "device", tools, stage, CONFIG, 20)


def test_only_explicitly_supported_step_and_expectation_are_routed():
    assert copilot._stage({"action": "llm_step", "step_text": "Tap Get started"}) == "get_started"
    assert copilot._stage({"action": "llm_step", "step_text": "Tap Next"}) == "next"
    assert copilot._stage({"action": "llm_step", "step_text": "Tap Next", "expectation": "Another page"}) is None
    assert copilot._stage({"action": "llm_step", "step_text": "Tap Next and accept the terms"}) is None


@pytest.mark.parametrize("problem", ["origin", "package", "duplicate"])
def test_untrusted_or_ambiguous_screen_is_not_actionable(monkeypatch, problem):
    source = _source(SETUP if problem != "package" else "other.app",
                     "Set up your work profile", "Next", duplicate=problem == "duplicate")
    workflow = _workflow("next", source)
    if problem == "origin":
        workflow = _workflow("get_started", "<hierarchy/>")
        monkeypatch.setattr(copilot.webview_cdp, "snapshot", AsyncMock(return_value=_web(url="https://other.test/")))
    operation = "browser_click" if problem == "origin" else "appium_tap"
    assert asyncio.run(workflow.handle(operation)) == "rejected"
    workflow.tools.call.assert_not_awaited()


def test_native_action_requires_current_screen_and_verified_transition(monkeypatch):
    setup = _source(SETUP, "Set up your work profile", "Next")
    consent = _source(CONSENT, "Let's separate your work apps", "Accept &amp; continue")
    workflow = _workflow("next", setup)
    workflow.tools.call.return_value = (SimpleNamespace(isError=False), True)

    async def run():
        assert await workflow.handle("finish") == "rejected"
        assert await workflow.handle("appium_tap") == "acted"
        assert await workflow.handle("appium_tap") == "rejected"
        assert await workflow.handle("finish") == "rejected"
        workflow.client.page_source.return_value = consent
        assert await workflow.handle("observe") == "consent_ready"
        assert await workflow.handle("finish") == "verified"

    asyncio.run(run())
    workflow.tools.call.assert_awaited_once_with(
        "appium__appium_gesture", {"action": "tap", "x": 60, "y": 50},
        workflow.client, "device",
    )


def test_mobile_retry_requires_unchanged_screen_and_never_repeats(monkeypatch):
    setup = _source(SETUP, "Set up your work profile", "Next")
    workflow = _workflow("next", setup)
    workflow.tools.call.return_value = (SimpleNamespace(isError=False), True)
    monkeypatch.setattr(copilot.asyncio, "sleep", AsyncMock())

    async def run():
        assert await workflow.handle("mobile_tap") == "rejected"
        assert await workflow.handle("appium_tap") == "acted"
        assert await workflow.handle("mobile_tap") == "acted"
        assert await workflow.handle("mobile_tap") == "rejected"

    asyncio.run(run())
    assert workflow.tools.call.await_args_list[1].args[:2] == (
        "mobile__mobile_click_on_screen_at_coordinates", {"x": 60, "y": 50},
    )


def test_failed_action_neither_retries_nor_verifies(monkeypatch):
    setup = _source(SETUP, "Set up your work profile", "Next")
    consent = _source(CONSENT, "Let's separate your work apps", "Accept &amp; continue")
    workflow = _workflow("next", setup)
    workflow.tools.call.return_value = (SimpleNamespace(isError=True), True)

    async def run():
        assert await workflow.handle("appium_tap") == "failed"
        assert await workflow.handle("mobile_tap") == "rejected"
        workflow.client.page_source.return_value = consent
        assert await workflow.handle("finish") == "rejected"

    asyncio.run(run())
    workflow.tools.call.assert_awaited_once()


def test_wait_is_bounded_and_does_not_read_ui(monkeypatch):
    workflow = _workflow("next", "")
    monkeypatch.setattr(copilot.asyncio, "sleep", AsyncMock())

    async def run():
        for _ in range(10):
            assert await workflow.handle("wait") == "waited"
        assert await workflow.handle("wait") == "rejected"

    asyncio.run(run())
    workflow.client.page_source.assert_not_awaited()


def test_mobile_retry_rechecks_screen_after_wait(monkeypatch):
    setup = _source(SETUP, "Set up your work profile", "Next")
    consent = _source(CONSENT, "Let's separate your work apps", "Accept &amp; continue")
    workflow = _workflow("next", setup)
    workflow.tools.call.return_value = (SimpleNamespace(isError=False), True)

    async def transition(_seconds):
        workflow.client.page_source.return_value = consent

    monkeypatch.setattr(copilot.asyncio, "sleep", transition)

    async def run():
        assert await workflow.handle("appium_tap") == "acted"
        assert await workflow.handle("mobile_tap") == "rejected"
        assert await workflow.handle("finish") == "verified"

    asyncio.run(run())
    workflow.tools.call.assert_awaited_once()


def test_browser_action_only_exposes_fixed_status_and_revalidates(monkeypatch):
    workflow = _workflow("get_started", "<hierarchy/>")
    monkeypatch.setattr(copilot.webview_cdp, "snapshot", AsyncMock(return_value=_web()))
    click = AsyncMock(return_value={"success": True, "private": "private-example-value"})
    monkeypatch.setattr(copilot.webview_cdp, "act_on_index", click)

    async def run():
        assert await workflow.handle("observe") == "browser_ready"
        assert await workflow.handle("browser_click") == "acted"
        assert await workflow.handle("finish") == "rejected"
    asyncio.run(run())
    assert click.await_args.kwargs["expected_label"] == "Get started"
    assert click.await_args.kwargs["expected_origin"] == ORIGIN


@pytest.mark.parametrize("change", ["origin", "heading", "target", "role", "none"])
def test_cdp_rechecks_browser_context_before_click(monkeypatch, change):
    target = SimpleNamespace(wait_for=AsyncMock(), click=AsyncMock())
    target.first = target
    body = SimpleNamespace(inner_text=AsyncMock(return_value=(
        "Different page" if change == "heading" else copilot._HEADINGS[0]
    )))
    page = SimpleNamespace(
        url="https://other.test/" if change == "origin" else ORIGIN + "/enroll",
        evaluate=AsyncMock(return_value=[{
            "index": 2, "name": "Other" if change == "target" else "Get started",
            "role": "textbox" if change == "role" else "button",
        }]),
        locator=lambda selector: body if selector == "body" else target,
    )

    @asynccontextmanager
    async def current_page(_udid):
        yield page

    monkeypatch.setattr(copilot.webview_cdp, "_page", current_page)
    result = asyncio.run(copilot.webview_cdp.act_on_index(
        "device", 2, "click", expected_origin=ORIGIN, expected_label="Get started",
        expected_headings=copilot._HEADINGS,
    ))
    assert result["success"] is (change == "none")
    assert target.click.await_count == (1 if change == "none" else 0)


def test_bridge_sends_only_fixed_statuses_to_child(monkeypatch):
    workflow = _workflow("next", _source(SETUP, "Set up your work profile", "Next"))
    workflow.tools.call.return_value = (SimpleNamespace(isError=False, content="private-example-value"), True)
    frames = [
        {"id": 1, "operation": "observe"},
        {"id": 2, "operation": "appium_tap"},
        {"done": True},
    ]
    stdout = SimpleNamespace(readline=AsyncMock(side_effect=[
        (json.dumps(frame) + "\n").encode() for frame in frames
    ]))
    stdin = SimpleNamespace(write=MagicMock(), drain=AsyncMock(), close=MagicMock())
    process = SimpleNamespace(
        stdin=stdin, stdout=stdout, stderr=SimpleNamespace(read=AsyncMock(return_value=b"")),
        wait=AsyncMock(return_value=0), returncode=0,
    )
    monkeypatch.setattr(copilot.asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    with pytest.raises(RuntimeError, match="did not verify"):
        asyncio.run(copilot._bridge(workflow))
    sent = b"".join(call.args[0] for call in stdin.write.call_args_list)
    assert b"private-example-value" not in sent
    assert [json.loads(line) for line in sent.splitlines()] == [
        {"id": 1, "status": "setup_ready"},
        {"id": 2, "status": "acted"},
    ]


def test_copilot_routing_is_opt_in_and_does_not_fall_back(monkeypatch):
    monkeypatch.setenv("APPIUM_AGENT_BACKEND", "copilot")
    legacy = AsyncMock()
    monkeypatch.setattr(copilot.mcp_agent, "recover_to_goal", legacy)
    result = asyncio.run(llm_agent.recover_to_goal(
        SimpleNamespace(), {"action": "llm_step", "step_text": "Sign in"}, udid="device",
    ))
    assert result["recovered"] is False
    assert result["mode"] == "copilot"
    legacy.assert_not_awaited()


def test_copilot_failure_does_not_capture_failure_ui(monkeypatch):
    monkeypatch.setenv("APPIUM_AGENT_BACKEND", "copilot")
    monkeypatch.setattr(mcp_tools, "enabled", lambda: True)
    monkeypatch.setattr(llm_agent, "recovery_enabled", lambda: True)
    monkeypatch.setattr(llm_agent, "recover_to_goal", AsyncMock(return_value={
        "mode": "copilot", "recovered": False, "error": "paused",
    }))
    capture = AsyncMock(return_value={"page_source": "private-example-value"})
    monkeypatch.setattr(appium_executor, "_capture_failure_artifacts", capture)
    result = asyncio.run(appium_executor.execute_intent(
        SimpleNamespace(), {"action": "llm_step", "udid": "device"},
    ))
    assert result["fallback"] == "copilot_ui_first"
    assert "failure_artifacts" not in result
    capture.assert_not_awaited()
