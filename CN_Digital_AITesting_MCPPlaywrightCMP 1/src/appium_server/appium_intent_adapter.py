"""AppiumIntentAdapter — harness IntentHint → appium_executor intent dict.

Spec ``adapt-appium-to-harness`` Task 5 (design doc: G1 + G2). Converts a
harness case step's IntentHint (mobile prompt vocabulary — see
``config/prompts/01-StandardizeTestSteps-Mobile-System.txt``) into the intent
dict consumed by ``appium_executor.execute_intent`` (the 12-action chain).

This module is the SINGLE conversion outlet: both the harness dry-run
(``scripts/semantic_harness/_65_dryrun/appium_dry_run.py``) and the C#
execution side (appendix of the design doc — reference implementation)
must use the same mapping table. ``appium_executor.py`` is NOT modified —
this adapter only produces its input shape.

Mapping table (harness action → executor action):

    click / submit        → tap
    fill / clear          → input   (text from target.semantic_locator.text;
                                     clear maps to input with empty text)
    navigate / deep_link  → deep_link (url from hint["url"] or
                                     target.semantic_locator.url; navigate
                                     WITHOUT url → None = launch-to-home,
                                     the session itself reaches the entry)
    verify                → find_element (weak presence check, G11 — the
                                     result is marked verify_downgraded)
    scroll                → scroll  (direction from hint["direction"] or
                                     direction words in the action text;
                                     omitted → executor default "down")
    scroll_to_element     → scroll_to_element
    drag                  → drag    (target.value carrying start/end or
                                     start_xy/end_xy passes through; a plain
                                     locator dict becomes ``start`` — the
                                     executor reports the missing end)
    back / home / press_keycode / long_press → passthrough

Target shape (G2): ``target.value`` is the Appium locator container —
``{"strategy": ..., "value": ...}`` used directly (strategy whitelist =
``appium_executor._STRATEGY_TO_USING`` keys, unknown strategy → loud error so
Web CSS semantics leaking into a mobile hint surface at map time); anything
else degrades to ``{"strategy": "accessibility_id", "value": <label>}``.

Failure philosophy: an UNKNOWN action word or a hint that can never execute
(missing selector / missing keycode) raises :class:`AppiumIntentMappingError`
— never a silent skip. Callers decide per-case policy (the harness dry-run
marks the case ``failed_stage="intent_map"``).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from .appium_executor import _STRATEGY_TO_USING

#: Strategy whitelist (same key set as appium_executor._STRATEGY_TO_USING) —
#: re-exported so callers can validate without touching the executor module.
STRATEGY_WHITELIST = frozenset(_STRATEGY_TO_USING)

#: harness action words (mobile prompt vocabulary) → executor action.
#: The vocabulary mirrors the mobile prompt's ACTION VOCABULARY table;
#: tap/input/swipe/find_element are executor-only and FORBIDDEN as hint
#: actions (the prompt states this — enforced by the unknown-word raise).
_ACTION_MAP = {
    "click": "tap",
    "submit": "tap",
    "fill": "input",
    "clear": "input",
    "navigate": "deep_link",
    "deep_link": "deep_link",
    "verify": "find_element",
    "scroll": "scroll",
    "scroll_to_element": "scroll_to_element",
    "drag": "drag",
    "back": "back",
    "home": "home",
    "press_keycode": "press_keycode",
    "long_press": "long_press",
}

#: Executor-only verbs (never valid in a hint): an intent already carrying one
#: was built for the executor directly and passes through unmapped.
_EXECUTOR_ONLY_ACTIONS = frozenset({"tap", "input", "swipe", "find_element"})

#: Actions that require an element selector (tap/input/find_element/
#: long_press/scroll_to_element). drag needs start/end — validated separately.
_SELECTOR_ACTIONS = ("tap", "input", "find_element", "long_press",
                     "scroll_to_element")

#: Default explicit wait (seconds) for selector actions. Elements that render
#: late (Outlook's WebView compose body takes 6–12 s to appear in the
#: accessibility tree, popup menu items) otherwise miss the
#: single no-wait find and drop straight into self-healing. A hint may override
#: with a numeric ``wait`` (0 disables).
DEFAULT_FIND_WAIT_S = 15.0

#: Direction words (EN + CN) scanned from the step wording for scroll steps.
_DIRECTION_WORDS = {
    "up": "up", "down": "down", "left": "left", "right": "right",
    "上": "up", "下": "down", "左": "left", "右": "right",
}

_KEYCODE_RE = re.compile(r"\d+")


class AppiumIntentMappingError(ValueError):
    """A harness IntentHint cannot be mapped to an executor intent.

    Raised for: unknown action word (vocabulary violation), selector-bearing
    action without any derivable selector, strategy outside the whitelist
    (Web CSS semantics leak), press_keycode without a derivable keycode.
    """


def _hint_target(hint: Dict[str, Any]) -> Dict[str, Any]:
    target = hint.get("target")
    return target if isinstance(target, dict) else {}


def _hint_label(hint: Dict[str, Any]) -> str:
    """Visible element label: hint.label → target.semantic_locator.label."""
    target = _hint_target(hint)
    semantic = target.get("semantic_locator")
    sl_label = semantic.get("label", "") if isinstance(semantic, dict) else ""
    return str(hint.get("label") or sl_label or "").strip()


def _build_selector(hint: Dict[str, Any]) -> Dict[str, str]:
    """Extract the Appium locator from a hint (design doc G2).

    ``target.value`` as ``{"strategy", "value"}`` → used directly (strategy
    validated against the executor whitelist); anything else degrades to
    accessibility_id + label (self-healing / llm_locator refine at runtime).
    """
    target = _hint_target(hint)
    value = target.get("value")
    if isinstance(value, dict):
        strategy = str(value.get("strategy") or "accessibility_id").strip()
        if strategy not in STRATEGY_WHITELIST:
            raise AppiumIntentMappingError(
                f"unsupported locator strategy {strategy!r} "
                f"(whitelist: {sorted(STRATEGY_WHITELIST)})"
            )
        locator = str(value.get("value") or "").strip()
        if locator:
            return {"strategy": strategy, "value": locator}
    label = _hint_label(hint)
    if label:
        return {"strategy": "accessibility_id", "value": label}
    raise AppiumIntentMappingError(
        "hint carries no usable selector (target.value locator dict or a "
        "label is required)"
    )


def _input_text(hint: Dict[str, Any]) -> str:
    """Input text — target.semantic_locator.text (mobile prompt field 3), else
    the flat root ``text`` that C# GetIntentHintJson emits (nothing on the
    structured-intent path moves it into semantic_locator)."""
    semantic = _hint_target(hint).get("semantic_locator")
    if isinstance(semantic, dict) and semantic.get("text"):
        return str(semantic["text"])
    return str(hint.get("text") or "")


def _find_wait(hint: Dict[str, Any]) -> float:
    """Explicit wait for the primary locator: numeric hint ``wait`` wins
    (bool excluded — ``True`` is not 1s), else DEFAULT_FIND_WAIT_S."""
    wait = hint.get("wait")
    if isinstance(wait, (int, float)) and not isinstance(wait, bool) and wait >= 0:
        return float(wait)
    return DEFAULT_FIND_WAIT_S


def _deep_link_url(hint: Dict[str, Any]) -> str:
    """Deep-link URL — hint.url (deep_link action field), the harness
    resolver's ``resolved_url`` (C# GetIntentHintJson serializes it flat and
    MCP normalizes it to ``target.resolved_url``), or
    target.semantic_locator.url (mobile prompt field 3).

    The resolver value must be honoured: it is what turns a natural-language
    "navigate Edge to https://..." step into a real URL load. Without it the
    adapter returned None and the caller only activated the app, leaving the
    browser on about:blank/chrome-native://newtab for the next verify step.
    """
    url = str(hint.get("url") or hint.get("resolved_url") or "").strip()
    if url:
        return url
    target = _hint_target(hint)
    url = str(target.get("resolved_url") or "").strip()
    if url:
        return url
    semantic = target.get("semantic_locator")
    if isinstance(semantic, dict):
        return str(semantic.get("url") or "").strip()
    return ""


def _scroll_direction(hint: Dict[str, Any]) -> str:
    """Direction for scroll steps: explicit hint field first, then direction
    words in the step wording (mobile prompt: 'direction lives in the step
    wording'). Empty → executor default (down)."""
    explicit = str(hint.get("direction") or "").strip().lower()
    if explicit in ("up", "down", "left", "right"):
        return explicit
    wording = " ".join(
        str(part) for part in (
            hint.get("action"), hint.get("label"),
            _hint_target(hint).get("semantic_locator"), hint.get("expectation"),
        ) if part
    )
    for token, direction in _DIRECTION_WORDS.items():
        if token in wording:
            return direction
    return ""


def _keycode(hint: Dict[str, Any]) -> Optional[int]:
    """Keycode for press_keycode: explicit hint field, else the first integer
    in the action wording (mobile prompt: 'keycode number in the step
    wording')."""
    explicit = hint.get("keycode")
    if isinstance(explicit, (int, float)) and not isinstance(explicit, bool):
        return int(explicit)
    wording = f"{hint.get('action') or ''} {hint.get('label') or ''}"
    match = _KEYCODE_RE.search(wording)
    return int(match.group()) if match else None


def hint_to_appium_intent(
    intent_hint: Dict[str, Any],
    *,
    platform_num: int = 1,
    package: str = "",
) -> Optional[Dict[str, Any]]:
    """Convert one harness IntentHint into an appium_executor intent dict.

    Args:
        intent_hint: Mobile-vocabulary IntentHint dict (harness case step).
        platform_num: 1 = Android / 2 = iOS (executor scroll/swipe/deep_link
            branch selector).
        package: Optional Android package for deep_link.

    Returns:
        Intent dict with keys aligned to ``appium_executor.execute_intent``'s
        contract (action/selector/text/direction/platform/url/package/label +
        action-specific extras). ``None`` ONLY for a navigate step without a
        url (launch-to-home — the session entry already reaches the app; the
        caller skips the step).

    Raises:
        AppiumIntentMappingError: Unknown action word, missing selector on a
            selector-bearing action, non-whitelisted locator strategy, or
            press_keycode without a derivable keycode — LOUD, never skipped.
    """
    if not isinstance(intent_hint, dict):
        raise AppiumIntentMappingError(
            f"intent_hint must be a dict, got {type(intent_hint).__name__}"
        )
    action_raw = str(intent_hint.get("action") or "").strip().lower()
    action = _ACTION_MAP.get(action_raw)
    if action is None:
        raise AppiumIntentMappingError(
            f"unknown action word {action_raw!r} — mobile vocabulary is "
            f"{sorted(_ACTION_MAP)} (tap/input/swipe/find_element are "
            "executor-only and never appear in a hint)"
        )

    intent: Dict[str, Any] = {
        "action": action,
        "platform": 2 if platform_num == 2 else 1,
    }
    label = _hint_label(intent_hint)
    if label:
        intent["label"] = label
    for key in ("step_history", "case_context", "expectation", "step_no", "account", "credentials", "username", "password"):
        if key in intent_hint:
            intent[key] = intent_hint[key]

    # Polarity: negative verifies ("X does not appear") must PASS when the
    # target is absent. The executor honours ``expected: false``.
    expected_flag = intent_hint.get("expected")
    if expected_flag is None:
        expected_flag = _hint_target(intent_hint).get("expected")
    if isinstance(expected_flag, bool):
        intent["expected"] = expected_flag

    # Natural-language step wording / goal - used by the LLM recovery agent
    # to understand what the step is trying to achieve when the locator
    # misses (sign-in wall, first-run consent, ...).
    for _goal_key in ("step_text", "goal", "description", "expected_text"):
        _goal_val = intent_hint.get(_goal_key)
        if isinstance(_goal_val, str) and _goal_val.strip():
            intent["step_text"] = _goal_val.strip()
            break
    _goal_expected = intent_hint.get("expected")
    if isinstance(_goal_expected, str) and _goal_expected.strip():
        intent.setdefault("step_text", _goal_expected.strip())

    if action in _SELECTOR_ACTIONS:
        intent["selector"] = _build_selector(intent_hint)
        intent["wait"] = _find_wait(intent_hint)
    if action == "input":
        # clear empties the field (executor's send_keys with empty text);
        # fill carries the text from target.semantic_locator.text.
        intent["text"] = "" if action_raw == "clear" else _input_text(intent_hint)
    if action == "scroll":
        direction = _scroll_direction(intent_hint)
        if direction:
            intent["direction"] = direction
    if action == "scroll_to_element":
        # label doubles as the text-based scroll fallback (executor arg).
        if not label:
            intent.pop("label", None)
    if action == "drag":
        _map_drag(intent_hint, intent)
    if action == "deep_link":
        url = _deep_link_url(intent_hint)
        if not url:
            if action_raw == "navigate":
                # launch-to-home: the session entry reaches the app — the
                # caller skips this step (design doc G1 mapping table).
                return None
            raise AppiumIntentMappingError(
                "deep_link step carries no url (hint.url or "
                "target.semantic_locator.url required)"
            )
        intent["url"] = url
        if package:
            intent["package"] = package
    if action == "press_keycode":
        keycode = _keycode(intent_hint)
        if keycode is None:
            raise AppiumIntentMappingError(
                "press_keycode step carries no keycode (hint.keycode or an "
                "integer in the step wording required)"
            )
        intent["keycode"] = keycode
        metastate = intent_hint.get("metastate")
        if isinstance(metastate, (int, float)) and not isinstance(metastate, bool):
            intent["metastate"] = int(metastate)
    if action == "long_press":
        duration = intent_hint.get("duration")
        if isinstance(duration, (int, float)) and not isinstance(duration, bool):
            intent["duration"] = int(duration)
    if action == "find_element" and action_raw == "verify":
        # G11: verify → find_element weak presence check (marker only —
        # the executor ignores unknown keys).
        intent["verify_downgraded"] = True
    return intent


def to_executor_intent(
    intent: Dict[str, Any],
    *,
    platform_num: int = 1,
    package: str = "",
) -> Optional[Dict[str, Any]]:
    """Live-execution entry (MCP structured intent, platform>0): executor-only
    verbs pass through; harness vocabulary goes through
    :func:`hint_to_appium_intent` (same ``None`` / raise semantics)."""
    action = str((intent or {}).get("action") or "").strip().lower()
    if action in _EXECUTOR_ONLY_ACTIONS:
        return intent
    return hint_to_appium_intent(intent, platform_num=platform_num, package=package)


def _map_drag(hint: Dict[str, Any], intent: Dict[str, Any]) -> None:
    """drag passthrough: target.value carrying start/end (selectors) or
    start_xy/end_xy (coordinates) is used verbatim; a plain locator dict
    becomes ``start`` (the executor then reports the missing end)."""
    value = _hint_target(hint).get("value")
    if isinstance(value, dict) and (
        "start" in value or "end" in value
        or "start_xy" in value or "end_xy" in value
    ):
        for key in ("start", "end", "start_xy", "end_xy"):
            if key in value:
                intent[key] = value[key]
        return
    intent["start"] = _build_selector(hint)
