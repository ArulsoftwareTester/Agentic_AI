"""AppiumSelfHealingEngine LLM 兜底防误点。

真实运行证据：Outlook 被 Intune 拦截时，规则链找不到 'Open drawer'，LLM 以
confidence=0.42 选中 ``com.microsoft.windowsintune.companyportal:id/positive_button``
并点击 → 步骤假通过且触发了 Intune 登录。
"""
import asyncio
import sys
from pathlib import Path

import pytest
from unittest.mock import AsyncMock

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from appium_server import llm_locator  # noqa: E402
from appium_server.engine_self_healing_appium import (  # noqa: E402
    AppiumContextTransitionRequired, AppiumSelfHealingEngine,
)
from appium_server.appium_rest_client import AppiumRestError  # noqa: E402

OUTLOOK = "com.microsoft.office.outlook"
PORTAL_BUTTON = "com.microsoft.windowsintune.companyportal:id/positive_button"


class _RuleChainMiss(Exception):
    pass


class _StubDriver:
    """规则链全部 miss；仅 LLM 推断出的 selector 可命中。"""

    def __init__(self, element_package: str):
        self.element_package = element_package
        self.llm_finds = []

    async def find_element(self, *, using, value):
        if value == "Open drawer":
            raise _RuleChainMiss(f"{using}={value} not found")
        self.llm_finds.append((using, value))
        return "el-1"

    async def page_source(self):
        return "<hierarchy/>"

    async def attribute(self, element_id, name):
        assert name == "package"
        return self.element_package


def _engine(driver, app_package=OUTLOOK):
    intent = {"action": "tap", "selector": {"strategy": "accessibility_id", "value": "Open drawer"}}
    if app_package:
        intent["app_package"] = app_package
    return AppiumSelfHealingEngine(driver=driver, platform=1, intent=intent, timeout=1)


def _llm_returns(monkeypatch, value, confidence):
    async def _fake(**_kwargs):
        return {"using": "id", "value": value, "confidence": confidence}

    monkeypatch.setattr(llm_locator, "infer_selector_from_page_source", _fake)


def test_low_confidence_candidate_rejected(monkeypatch):
    _llm_returns(monkeypatch, PORTAL_BUTTON, 0.42)
    driver = _StubDriver(element_package="com.microsoft.windowsintune.companyportal")

    with pytest.raises(_RuleChainMiss):
        asyncio.run(_engine(driver).try_locate("Open drawer"))
    assert driver.llm_finds == []


def test_element_from_other_app_requires_context_aware_agent(monkeypatch):
    _llm_returns(monkeypatch, PORTAL_BUTTON, 0.9)
    driver = _StubDriver(element_package="com.microsoft.windowsintune.companyportal")

    with pytest.raises(AppiumContextTransitionRequired, match="element belongs to"):
        asyncio.run(_engine(driver).try_locate("Open drawer"))


def test_confident_candidate_in_app_accepted(monkeypatch):
    _llm_returns(monkeypatch, f"{OUTLOOK}:id/drawer_button", 0.9)
    driver = _StubDriver(element_package=OUTLOOK)

    assert asyncio.run(_engine(driver).try_locate("Open drawer")) == ("el-1", "llm")


def test_no_app_package_skips_package_check(monkeypatch):
    _llm_returns(monkeypatch, PORTAL_BUTTON, 0.9)
    driver = _StubDriver(element_package="com.microsoft.windowsintune.companyportal")

    assert asyncio.run(_engine(driver, app_package="").try_locate("Open drawer")) == ("el-1", "llm")


def test_label_is_not_reused_as_xpath_class_or_uiautomator(monkeypatch):
    _llm_returns(monkeypatch, f"{OUTLOOK}:id/drawer_button", 0.9)
    driver = _StubDriver(element_package=OUTLOOK)
    driver.find_element = AsyncMock(side_effect=driver.find_element)
    asyncio.run(_engine(driver).try_locate("Open drawer"))
    label_calls = [
        call.kwargs["using"] for call in driver.find_element.await_args_list
        if call.kwargs["value"] == "Open drawer"
    ]
    assert label_calls == ["accessibility id"]


@pytest.mark.parametrize("strategy,value", [
    ("xpath", "//android.widget.Button[@text='Next']"),
    ("class_name", "android.widget.Button"),
    ("class_name", "XCUIElementTypeButton"),
    ("uiautomator", 'new UiSelector().text("Next")'),
    ("predicate_string", "name = 'Next'"),
    ("predicate_string", "TRUEPREDICATE"),
])
def test_valid_locator_syntax_remains_eligible(strategy, value):
    assert AppiumSelfHealingEngine._supports_value(strategy, value)


@pytest.mark.parametrize("status,body", [
    (500, "server unavailable"),
    (404, "invalid session id"),
])
def test_driver_failure_is_not_swallowed_by_locator_fallback(monkeypatch, status, body):
    infer = AsyncMock()
    monkeypatch.setattr(llm_locator, "infer_selector_from_page_source", infer)
    driver = _StubDriver(element_package=OUTLOOK)
    driver.find_element = AsyncMock(side_effect=AppiumRestError(status, body, "POST /element"))
    with pytest.raises(AppiumRestError, match=body):
        asyncio.run(_engine(driver).try_locate("Open drawer"))
    infer.assert_not_awaited()
