import asyncio
from unittest.mock import AsyncMock

from appium_server import copilot_full, llm_agent


def test_copilot_adapter_keeps_goal_and_uses_fresh_ui_and_previous_result():
    bridge = AsyncMock()
    bridge.turn.return_value = {"proposal": {
        "name": "native_act_on_index", "arguments": {"action": "click", "index": 2},
    }}
    adapter = copilot_full._Completions(bridge)
    messages = [
        {"role": "system", "content": "Observe, act, verify"},
        {"role": "user", "content": "Step goal and completed case history"},
        {"role": "tool", "content": "Previous click was rejected"},
        {"role": "user", "content": [
            {"type": "text", "text": "CURRENT UI has Next at native index 2"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}},
        ]},
    ]
    result = asyncio.run(adapter.create(messages=messages, tools=[{"type": "function"}]))
    bridge.start.assert_awaited_once_with("Observe, act, verify",
                                           "Step goal and completed case history",
                                           [{"type": "function"}])
    prompt, image = bridge.turn.await_args.args
    assert "Previous click was rejected" in prompt
    assert "CURRENT UI has Next" in prompt
    assert image == "QUJD"
    call = result.choices[0].message.tool_calls[0]
    assert call.function.name == "native_act_on_index"
    assert '"index": 2' in call.function.arguments


def test_copilot_adapter_rejects_malformed_proposal():
    bridge = AsyncMock()
    bridge.turn.return_value = {"proposal": {"name": "finish_step", "arguments": "yes"}}
    adapter = copilot_full._Completions(bridge)
    messages = [{"role": "system", "content": "system"},
                {"role": "user", "content": "goal"},
                {"role": "user", "content": [{"type": "text", "text": "UI"}]}]
    try:
        asyncio.run(adapter.create(messages=messages, tools=[]))
    except RuntimeError as exc:
        assert "Invalid Copilot tool proposal" in str(exc)
    else:
        raise AssertionError("Malformed proposal was accepted")


def test_full_backend_dispatches_without_step_text_parser(monkeypatch):
    outcome = {"recovered": True, "verified": True, "mode": "copilot"}
    mock = AsyncMock(return_value=outcome)
    monkeypatch.setenv("APPIUM_AGENT_BACKEND", "copilot_full")
    monkeypatch.setattr(copilot_full, "recover_to_goal", mock)
    intent = {"action": "llm_step", "step_text": "Complete work profile enrollment",
              "expectation": "CMSI does not appear", "step_history": [{"status": "passed"}]}
    assert asyncio.run(llm_agent.recover_to_goal(object(), intent, udid="device")) == outcome
    assert mock.await_args.args[1] is intent
