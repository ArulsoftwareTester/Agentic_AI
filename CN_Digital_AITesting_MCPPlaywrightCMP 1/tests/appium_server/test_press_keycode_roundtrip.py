"""press_keycode hints: keycode + metastate must survive schema validation and
reach the executor intent (Ctrl+A / Ctrl+C / Ctrl+V on Android)."""
from src.appium_server.appium_intent_adapter import hint_to_appium_intent
from src.mcp_server.intent_models import validate_schema_or_get_failure

CTRL_C_FLAT = {
    "context": "page",
    "action": "press_keycode",
    "label": "Ctrl+C",
    "keycode": 31,
    "metastate": 4096,
}


def test_strict_schema_accepts_keycode_and_metastate():
    assert validate_schema_or_get_failure(dict(CTRL_C_FLAT), strict=True) is None


def test_adapter_maps_keycode_and_metastate():
    intent = hint_to_appium_intent(dict(CTRL_C_FLAT), platform_num=1)
    assert intent["action"] == "press_keycode"
    assert intent["keycode"] == 31
    assert intent["metastate"] == 4096


def test_fill_reads_flat_root_text_from_csharp_payload():
    hint = {
        "action": "fill",
        "label": "Email body",
        "text": "AITest copy paste 750117",
        "target": {"value": {"strategy": "xpath", "value": "//android.widget.EditText"}},
    }
    intent = hint_to_appium_intent(hint, platform_num=1)
    assert intent["action"] == "input"
    assert intent["text"] == "AITest copy paste 750117"


def test_fill_prefers_semantic_locator_text():
    hint = {
        "action": "fill",
        "text": "root",
        "target": {
            "value": {"strategy": "id", "value": "x"},
            "semantic_locator": {"text": "nested"},
        },
    }
    assert hint_to_appium_intent(hint, platform_num=1)["text"] == "nested"


def test_clear_sends_empty_text_even_with_root_text():
    hint = {"action": "clear", "text": "ignored", "target": {"value": {"strategy": "id", "value": "x"}}}
    assert hint_to_appium_intent(hint, platform_num=1)["text"] == ""


def test_selector_actions_get_default_find_wait():
    hint = {"action": "fill", "text": "x", "target": {"value": {"strategy": "id", "value": "x"}}}
    assert hint_to_appium_intent(hint, platform_num=1)["wait"] == 15.0


def test_hint_wait_overrides_default_and_zero_disables():
    base = {"action": "click", "target": {"value": {"strategy": "id", "value": "x"}}}
    assert hint_to_appium_intent({**base, "wait": 12}, platform_num=1)["wait"] == 12.0
    assert hint_to_appium_intent({**base, "wait": 0}, platform_num=1)["wait"] == 0.0
    assert hint_to_appium_intent({**base, "wait": True}, platform_num=1)["wait"] == 15.0


def test_non_selector_actions_have_no_wait():
    assert "wait" not in hint_to_appium_intent(dict(CTRL_C_FLAT), platform_num=1)
    assert "wait" not in hint_to_appium_intent({"action": "back"}, platform_num=1)


def test_adapter_without_metastate_sends_plain_key():
    hint = {k: v for k, v in CTRL_C_FLAT.items() if k != "metastate"}
    intent = hint_to_appium_intent(hint, platform_num=1)
    assert intent["keycode"] == 31
    assert "metastate" not in intent
