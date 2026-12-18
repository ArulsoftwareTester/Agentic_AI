"""AppiumIntentAdapter unit tests — spec ``adapt-appium-to-harness`` Task 5.

Covers the harness IntentHint → appium_executor intent conversion (design
doc G1 + G2):
  1. Full mobile-vocabulary mapping table (14 harness words → the executor's
     12-action chain), including the field carriers: input text from
     ``target.semantic_locator.text``, deep-link URL from ``hint.url`` /
     ``target.semantic_locator.url``, keycode from the step wording.
  2. Selector construction: ``target.value`` = {"strategy","value"} used
     directly (target.value passthrough), label fallback to
     accessibility_id, unknown strategy → loud error (Web CSS leak guard).
  3. Executor contract alignment: output keys ⊆ execute_intent's documented
     input keys (appium_executor.py L156-165); NO ``percent`` key ever
     (percent is executor-internal per the scroll hard constraint).
  4. Loud failures: unknown action word / non-dict hint / selector-bearing
     action without a selector / deep_link without url / press_keycode
     without keycode → AppiumIntentMappingError, never a silent skip.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from appium_server.appium_executor import _STRATEGY_TO_USING
from appium_server.appium_intent_adapter import (
    STRATEGY_WHITELIST,
    AppiumIntentMappingError,
    hint_to_appium_intent,
    to_executor_intent,
)


def _hint(action: str, **extra) -> dict:
    hint = {"action": action, "llm_fallback_eligible": False}
    hint.update(extra)
    return hint


def _element_hint(action: str, strategy: str = "accessibility_id",
                  value: str = "Login", label: str = "Login", **extra) -> dict:
    target = {
        "type": "element",
        "value": {"strategy": strategy, "value": value},
        "semantic_locator": {"label": label},
    }
    extra.pop("target", None)
    extra.pop("semantic_locator", None)
    return _hint(action, target=target, label=label, **extra)


# ── 1. Action vocabulary mapping table ──────────────────────────────────────

class TestActionMapping:
    def test_click_and_submit_map_to_tap(self):
        for action in ("click", "submit"):
            intent = hint_to_appium_intent(_element_hint(action))
            assert intent["action"] == "tap"
            assert intent["selector"] == {"strategy": "accessibility_id", "value": "Login"}

    def test_fill_carries_text_from_semantic_locator(self):
        hint = _element_hint(
            "fill", strategy="android_uiautomator",
            value='new UiSelector().text("Username")', label="Username",
        )
        hint["target"]["semantic_locator"]["text"] = "user01"
        intent = hint_to_appium_intent(hint)
        assert intent["action"] == "input"
        assert intent["text"] == "user01"
        assert intent["selector"]["strategy"] == "android_uiautomator"

    def test_clear_maps_to_input_with_empty_text(self):
        hint = _element_hint("clear", label="Search box")
        hint["target"]["semantic_locator"]["text"] = "stale"
        intent = hint_to_appium_intent(hint)
        assert intent["action"] == "input"
        # clear must NOT carry the stale text — the executor's send_keys("")
        # clears the field.
        assert intent["text"] == ""

    def test_navigate_maps_to_deep_link_with_semantic_url(self):
        hint = _element_hint("navigate", label="Orders")
        hint["target"]["semantic_locator"]["url"] = "app://orders"
        intent = hint_to_appium_intent(hint)
        assert intent["action"] == "deep_link"
        assert intent["url"] == "app://orders"

    def test_navigate_hint_root_url_wins_when_present(self):
        intent = hint_to_appium_intent(_hint("navigate", url="myapp://product/42"))
        assert intent["action"] == "deep_link"
        assert intent["url"] == "myapp://product/42"

    def test_navigate_without_url_is_launch_to_home(self):
        """无 url 的 navigate = 启动即达 → None（调用方跳过该步，design doc G1）。"""
        assert hint_to_appium_intent(_hint("navigate")) is None

    def test_deep_link_without_url_fails_loud(self):
        """显式 deep_link 步骤缺 url 是映射缺陷 → 响亮失败（与 navigate 不同）。"""
        with pytest.raises(AppiumIntentMappingError, match="no url"):
            hint_to_appium_intent(_hint("deep_link"))

    def test_deep_link_package_passthrough(self):
        intent = hint_to_appium_intent(
            _hint("deep_link", url="app://orders"), package="com.example.app",
        )
        assert intent["url"] == "app://orders"
        assert intent["package"] == "com.example.app"

    def test_verify_downgrades_to_find_element(self):
        """G11: verify → find_element 弱存在性断言 + verify_downgraded 标记。"""
        intent = hint_to_appium_intent(_element_hint("verify"))
        assert intent["action"] == "find_element"
        assert intent["verify_downgraded"] is True
        assert intent["selector"] == {"strategy": "accessibility_id", "value": "Login"}

    def test_scroll_direction_from_explicit_field(self):
        intent = hint_to_appium_intent(_hint("scroll", direction="up"))
        assert intent["action"] == "scroll"
        assert intent["direction"] == "up"

    def test_scroll_direction_from_step_wording(self):
        """mobile prompt: direction lives in the step wording — the fallback
        hint path puts the wording remainder into label ('scroll up' →
        label='up')."""
        intent = hint_to_appium_intent(_hint("scroll", label="up"))
        assert intent["direction"] == "up"

    def test_scroll_without_direction_omits_field(self):
        """方向缺省 → 不产 direction 键（executor 内置 down 默认值）。"""
        intent = hint_to_appium_intent(_hint("scroll"))
        assert intent["action"] == "scroll"
        assert "direction" not in intent

    def test_scroll_to_element_carries_selector_and_label(self):
        intent = hint_to_appium_intent(
            _element_hint("scroll_to_element", value="Settings row", label="Settings"),
        )
        assert intent["action"] == "scroll_to_element"
        assert intent["selector"] == {"strategy": "accessibility_id", "value": "Settings row"}
        assert intent["label"] == "Settings"

    def test_drag_start_end_passthrough(self):
        hint = _hint("drag", target={
            "type": "element",
            "value": {
                "start": {"strategy": "id", "value": "src"},
                "end": {"strategy": "id", "value": "dst"},
            },
        })
        intent = hint_to_appium_intent(hint)
        assert intent["action"] == "drag"
        assert intent["start"] == {"strategy": "id", "value": "src"}
        assert intent["end"] == {"strategy": "id", "value": "dst"}

    def test_drag_coordinate_passthrough(self):
        hint = _hint("drag", target={
            "type": "element",
            "value": {"start_xy": {"x": 1, "y": 2}, "end_xy": {"x": 3, "y": 4}},
        })
        intent = hint_to_appium_intent(hint)
        assert intent["start_xy"] == {"x": 1, "y": 2}
        assert intent["end_xy"] == {"x": 3, "y": 4}

    def test_drag_plain_locator_becomes_start(self):
        """单 target 的 drag → start=selector（缺 end 由 executor 结构化报错）。"""
        intent = hint_to_appium_intent(_element_hint("drag", value="card"))
        assert intent["action"] == "drag"
        assert intent["start"] == {"strategy": "accessibility_id", "value": "card"}
        assert "end" not in intent

    def test_system_navigation_passthrough(self):
        assert hint_to_appium_intent(_hint("back"))["action"] == "back"
        assert hint_to_appium_intent(_hint("home"))["action"] == "home"
        # back/home 不需要 selector — 无 target 也合法。
        for action in ("back", "home"):
            intent = hint_to_appium_intent(_hint(action))
            assert "selector" not in intent

    def test_press_keycode_explicit_field(self):
        intent = hint_to_appium_intent(
            _hint("press_keycode", keycode=25, metastate=1),
        )
        assert intent["action"] == "press_keycode"
        assert intent["keycode"] == 25
        assert intent["metastate"] == 1

    def test_press_keycode_from_step_wording(self):
        """mobile prompt: keycode number in the step wording — first integer
        in the action/label text is used."""
        intent = hint_to_appium_intent(_hint("press_keycode", label="keycode 4"))
        assert intent["keycode"] == 4

    def test_press_keycode_without_keycode_fails_loud(self):
        with pytest.raises(AppiumIntentMappingError, match="keycode"):
            hint_to_appium_intent(_hint("press_keycode", label="volume down"))

    def test_long_press_duration_passthrough(self):
        intent = hint_to_appium_intent(_element_hint("long_press", duration=2500))
        assert intent["action"] == "long_press"
        assert intent["duration"] == 2500

    def test_platform_num_branch_selector(self):
        assert hint_to_appium_intent(_hint("scroll"))["platform"] == 1
        assert hint_to_appium_intent(_hint("scroll"), platform_num=2)["platform"] == 2


# ── 2. Selector construction (G2) ───────────────────────────────────────────

class TestSelectorConstruction:
    def test_strategy_whitelist_matches_executor(self):
        assert STRATEGY_WHITELIST == frozenset(_STRATEGY_TO_USING)

    def test_target_value_dict_passthrough(self):
        intent = hint_to_appium_intent(_element_hint(
            "click", strategy="id", value="com.app:id/login_button",
        ))
        assert intent["selector"] == {
            "strategy": "id", "value": "com.app:id/login_button",
        }

    def test_missing_strategy_defaults_to_accessibility_id(self):
        hint = _hint("click", target={"type": "element",
                                      "value": {"value": "Login"}})
        intent = hint_to_appium_intent(hint)
        assert intent["selector"]["strategy"] == "accessibility_id"

    def test_unknown_strategy_fails_loud(self):
        """Web CSS 语义泄漏进 mobile hint → 映射期响亮失败（不落到运行时 404）。"""
        with pytest.raises(AppiumIntentMappingError, match="strategy"):
            hint_to_appium_intent(_element_hint("click", strategy="css", value=".btn"))

    def test_non_dict_value_degrades_to_label(self):
        """target.value 非 dict（遗留 string 等）→ 降级 accessibility_id + label。"""
        hint = _hint("click", target={"type": "element", "value": ".btn"},
                     label="Login")
        intent = hint_to_appium_intent(hint)
        assert intent["selector"] == {"strategy": "accessibility_id", "value": "Login"}

    def test_missing_value_uses_semantic_label(self):
        hint = _hint("click", target={
            "type": "element", "semantic_locator": {"label": "登录"},
        })
        intent = hint_to_appium_intent(hint)
        assert intent["selector"] == {"strategy": "accessibility_id", "value": "登录"}

    def test_no_selector_no_label_fails_loud(self):
        hint = _hint("click", target={"type": "element"})
        with pytest.raises(AppiumIntentMappingError, match="selector"):
            hint_to_appium_intent(hint)


# ── 3. Executor contract alignment ──────────────────────────────────────────

class TestExecutorContract:
    # appium_executor.execute_intent docstring (L156-165) documented input keys
    # + the action-specific extras its _do_* branches read.
    _EXECUTOR_KEYS = {
        "action", "selector", "text", "direction", "platform", "url",
        "package", "label", "wait", "keycode", "metastate", "duration",
        "start", "end", "start_xy", "end_xy", "include_screenshot",
    }

    @pytest.mark.parametrize("action", [
        "click", "submit", "fill", "clear", "navigate", "deep_link", "verify",
        "scroll", "scroll_to_element", "drag", "back", "home",
        "press_keycode", "long_press",
    ])
    def test_output_keys_within_executor_contract(self, action: str):
        hint = _element_hint(
            action,
            value="Login", label="Login", url="app://orders",
            keycode=4, duration=1500, direction="up",
        )
        hint.setdefault("target", {}).setdefault("semantic_locator", {})["text"] = "user01"
        intent = hint_to_appium_intent(hint)
        if intent is None:  # navigate without usable url → launch-to-home
            return
        assert set(intent) <= self._EXECUTOR_KEYS | {"verify_downgraded"}

    @pytest.mark.parametrize("action", ["click", "scroll", "drag", "verify"])
    def test_never_produces_percent(self, action: str):
        """scroll 硬约束：percent 由 executor 内置 0.75（appium_executor.py
        L259/L281），adapter 绝不产出 — 防硬约束漂移。"""
        intent = hint_to_appium_intent(_element_hint(action))
        assert intent is not None
        assert "percent" not in intent


# ── 4. Loud failures ────────────────────────────────────────────────────────

class TestLoudFailures:
    def test_unknown_action_word_raises(self):
        with pytest.raises(AppiumIntentMappingError, match="unknown action word"):
            hint_to_appium_intent(_hint("hover"))

    def test_executor_only_words_are_forbidden_as_hints(self):
        """tap/input/swipe/find_element 是执行层专属（mobile prompt FORBIDDEN
        列表）— 出现在 hint 里即词表违规。"""
        for action in ("tap", "input", "swipe", "find_element"):
            with pytest.raises(AppiumIntentMappingError):
                hint_to_appium_intent(_hint(action))

    def test_error_message_carries_vocabulary(self):
        with pytest.raises(AppiumIntentMappingError, match="click"):
            hint_to_appium_intent(_hint("double_click"))

    def test_empty_action_raises(self):
        with pytest.raises(AppiumIntentMappingError):
            hint_to_appium_intent(_hint(""))

    def test_non_dict_hint_raises(self):
        with pytest.raises(AppiumIntentMappingError, match="dict"):
            hint_to_appium_intent("click Login")  # type: ignore[arg-type]


# ── 5. Live-execution entry (MCP structured intent, platform>0) ─────────────

def _live_intent(action: str, label: str = "Outlook") -> dict:
    """Shape of ``parsed`` after nl_tools_registry flat→nested normalization
    (C# GetIntentHintJson → MCP), as recorded in a real run."""
    return {
        "context": "app",
        "action": action,
        "label": label,
        "value": {"strategy": "accessibility_id", "value": label},
        "wait_navigation": True,
        "project": "appiumtest",
        "platform": 1,
        "target": {
            "type": "element",
            "value": {"strategy": "accessibility_id", "value": label},
            "semantic_locator": {"label": label, "context": "app"},
            "resolved_url": "app://main",
        },
    }


class TestToExecutorIntent:
    def test_navigate_without_url_is_launch_to_home(self):
        """resolved_url (app://main) is not a deep-link url → None, the
        session entry (appPackage launch) already reached the app."""
        assert to_executor_intent(_live_intent("navigate"), platform_num=1,
                                  package="com.microsoft.office.outlook") is None

    def test_click_maps_to_tap_with_locator(self):
        intent = to_executor_intent(_live_intent("click", "New mail"), platform_num=1)
        assert intent["action"] == "tap"
        assert intent["selector"] == {"strategy": "accessibility_id", "value": "New mail"}

    def test_verify_maps_to_weak_find_element(self):
        intent = to_executor_intent(_live_intent("verify"), platform_num=1)
        assert intent["action"] == "find_element"
        assert intent["verify_downgraded"] is True

    def test_executor_only_action_passes_through(self):
        raw = {"action": "tap", "selector": {"strategy": "id", "value": "btn"}, "platform": 1}
        assert to_executor_intent(raw, platform_num=1) is raw

    def test_unknown_action_still_raises(self):
        with pytest.raises(AppiumIntentMappingError, match="unknown action word"):
            to_executor_intent(_live_intent("hover"), platform_num=1)
