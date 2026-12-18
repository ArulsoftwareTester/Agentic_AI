"""Appium source wire contract and downstream native assertion evidence."""
import asyncio

import httpx
import pytest

from appium_server import llm_agent
from appium_server.appium_rest_client import (
    AppiumRestClient,
    AppiumRestError,
    AppiumSessionLost,
)


def _read_source(response):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: response),
        ) as http:
            return await AppiumRestClient("http://appium.test", "session", http).page_source()

    return asyncio.run(run())


@pytest.mark.parametrize("source", [
    '<?xml version="1.0"?><hierarchy><node text="Continue"/></hierarchy>',
    '<?xml version="1.0"?><AppiumAUT><XCUIElementTypeButton label="Continue"/></AppiumAUT>',
])
def test_source_unwraps_w3c_xml_and_preserves_legacy_xml(source):
    assert _read_source(httpx.Response(200, json={"value": source})) == source
    assert _read_source(httpx.Response(200, text=source, headers={"content-type": "text/xml"})) == source


@pytest.mark.parametrize("payload", [
    None, [], {}, {"value": None}, {"value": 42}, {"value": ""},
    {"value": "   "}, {"value": "<hierarchy>"}, {"value": "not XML"},
])
def test_invalid_source_is_an_explicit_appium_error(payload):
    with pytest.raises(AppiumRestError, match="source") as exc:
        _read_source(httpx.Response(200, json=payload))
    assert exc.value.status_code == 200


@pytest.mark.parametrize("status,body,error", [
    (500, {"value": {"error": "unknown error", "message": "source unavailable"}}, AppiumRestError),
    (404, {"value": {"error": "invalid session id"}}, AppiumSessionLost),
])
def test_source_preserves_server_and_lost_session_errors(status, body, error):
    with pytest.raises(error) as exc:
        _read_source(httpx.Response(status, json=body))
    assert exc.value.status_code == status


def test_source_transport_failure_is_an_appium_error():
    def timeout(request):
        raise httpx.ReadTimeout("source request timed out", request=request)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as http:
            client = AppiumRestClient("http://appium.test", "session", http)
            with pytest.raises(AppiumRestError, match="source request timed out"):
                await client.page_source()

    asyncio.run(run())


@pytest.mark.parametrize("prompt_present", [False, True])
def test_w3c_source_reaches_negative_assertion_without_weakening_evidence(prompt_present):
    source = (
        '<hierarchy><node text="How to set up your device and install your required work apps"/>'
        + ('<node text="Are you signing into Example?"/>' if prompt_present else "")
        + '<node text="Get started"/></hierarchy>'
    )
    decoded = _read_source(httpx.Response(200, json={"value": source}))
    assert "[native:0]" in llm_agent._native_summary(decoded)
    evidence = llm_agent._verification_evidence(
        {"action": "find_element", "label": "Are you signing into [AppName]?", "expected": False},
        {"text": "How to set up your device. Get started.", "url": "https://example.test/enroll"},
        decoded, None, {"evidence": {"source": "native", "text": "absent"}}, 0,
    )
    assert bool(evidence) is not prompt_present
    if evidence:
        assert evidence["source"] == "web+native"
