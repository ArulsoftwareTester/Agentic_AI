"""Appium 2.x W3C vendor-prefix 归一：非标准键无前缀 → POST /session 400
("All non-standard capabilities should have a vendor prefix")。"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from appium_server.appium_rest_client import to_w3c_capabilities  # noqa: E402


def test_android_installed_app_caps_get_appium_prefix():
    caps = {
        "platformName": "Android",
        "automationName": "uiautomator2",
        "udid": "emulator-5554",
        "appPackage": "com.microsoft.office.outlook",
        "noReset": True,
        "appium:options": {"udid": "emulator-5554", "systemPort": 8200},
    }

    assert to_w3c_capabilities(caps) == {
        "platformName": "Android",
        "appium:automationName": "uiautomator2",
        "appium:udid": "emulator-5554",
        "appium:appPackage": "com.microsoft.office.outlook",
        "appium:noReset": True,
        "appium:options": {"udid": "emulator-5554", "systemPort": 8200},
    }


def test_standard_and_already_prefixed_keys_unchanged():
    caps = {
        "platformName": "iOS",
        "browserName": "Safari",
        "appium:wdaPort": 8300,
        "custom:flag": 1,
    }

    assert to_w3c_capabilities(caps) == caps


def test_input_dict_not_mutated():
    caps = {"automationName": "XCUITest"}

    to_w3c_capabilities(caps)

    assert caps == {"automationName": "XCUITest"}
