"""AppiumExecutor: high-level intent executor for Appium REST API.

Replaces appium_action_codegen.py (which generated code strings that had no exec consumer).
Directly calls AppiumRestClient methods to execute intents, returns structured results.

Usage:
    from .appium_executor import execute_intent
    result = await execute_intent(client, intent_dict)
"""
import asyncio
import base64
import logging
import os
import re
from typing import Optional

from .appium_rest_client import (
    AppiumRestClient,
    AppiumRestError,
    is_element_missing as _is_element_missing,
    is_invalid_selector,
    is_session_lost,
)
from .context_router import (
    label_needle,
    native_contains_text,
    native_has_content,
    webview_contains_text,
    webview_snapshot,
)
from . import webview_cdp
from .engine_self_healing_appium import (
    AppiumContextTransitionRequired, AppiumSelfHealingEngine,
)

logger = logging.getLogger(__name__)

#: Actions that locate a UI element - they can fall back to the browser page
#: (DevTools protocol) when the native hierarchy cannot see the target.
_CONTEXT_AWARE_ACTIONS = frozenset({
    "tap", "input", "find_element", "long_press", "scroll_to_element",
})
_UI_FIRST_ACTIONS = _CONTEXT_AWARE_ACTIONS | {
    "scroll", "swipe", "back", "home", "press_keycode", "drag",
}

_UI_TEXT_CONTAINS_RE = re.compile(
    r'new\s+UiSelector\(\)\s*\.\s*textContains\(\s*"((?:[^"\\]|\\.)*)"\s*\)'
)
_UI_TEXT_EXACT_RE = re.compile(
    r'new\s+UiSelector\(\)\s*\.\s*text\(\s*"((?:[^"\\]|\\.)*)"\s*\)'
)


# W3C using 字符串映射（来自 appium_action_codegen._strategy_to_by）
_STRATEGY_TO_USING = {
    "accessibility_id": "accessibility id",
    "xpath": "xpath",
    "class_name": "class name",
    "id": "id",
    "android_uiautomator": "-android uiautomator",
    "ios_predicate": "-ios predicate string",
    "name": "name",
}


def _strategy_to_using(strategy: str) -> str:
    """Map intent strategy string → W3C using string."""
    return _STRATEGY_TO_USING.get(strategy, "accessibility id")


def _build_selector_payload(intent: dict) -> tuple[str, str]:
    """Extract (using, value) from intent.selector."""
    selector = intent.get("selector", {})
    strategy = selector.get("strategy", "accessibility_id")
    value = selector.get("value", "")
    return _strategy_to_using(strategy), value


def _selector_to_using_value(selector: dict) -> tuple[str, str]:
    """Extract (using, value) from a standalone selector dict.

    与 _build_selector_payload 同逻辑，但直接接受 selector 而非 intent；
    用于 _do_drag 的 start/end 两个 selector 复用。
    """
    strategy = selector.get("strategy", "accessibility_id")
    value = selector.get("value", "")
    return _strategy_to_using(strategy), value


async def _locate_with_self_healing(
    client: AppiumRestClient,
    intent: dict,
    using: str,
    value: str,
) -> tuple[str, bool]:
    """先按原 selector 调 find_element；失败时委托 SelfHealingEngine 重试。

    仅当 find_element 抛 404 / "element not found" 时触发自修复链路；
    其他错误（如 session 失效）原样向上抛，由 execute_intent 兜底捕获。

    若 ``intent["wait"]`` 为正数，则主 strategy 走显式等待
    ``engine.try_locate_with_wait``（内部调 ``wait_for_element`` 轮询），
    仅对 fallback chain 的第一项生效；后续 strategy 仍走原
    ``find_element`` 兜底链路。

    Args:
        client: AppiumRestClient 实例（带 session_id）
        intent: 原始 intent 字典（含 platform / selector / wait 等供 LLM 推断）
        using: W3C using 字符串（如 "accessibility id"）
        value: 选择器值

    Returns:
        (element_id, used_fallback): 元素 id 与是否走了自修复路径
    """
    wait = intent.get("wait")
    # bool 是 int 子类，需排除避免 ``wait: true`` 被当作 1.0s 等待
    use_wait = (
        isinstance(wait, (int, float))
        and not isinstance(wait, bool)
        and wait > 0
    )
    platform = intent.get("platform", 1)
    engine: Optional[AppiumSelfHealingEngine] = None

    try:
        if use_wait:
            engine = AppiumSelfHealingEngine(
                driver=client, platform=platform, intent=intent,
            )
            element_id, _ = await engine.try_locate_with_wait(
                value=value, using=using, timeout=float(wait)
            )
        else:
            element_id = await client.find_element(using=using, value=value)
        return element_id, False
    except AppiumRestError as e:
        # Only genuine element misses trigger locator healing. A 404 can also
        # mean the Appium session is gone, in which case the dispatcher must
        # invalidate the session and retry with a fresh driver.
        if not _is_element_missing(e):
            raise
        logger.info(
            "find_element failed (using=%s value=%s wait=%s), triggering self_healing",
            using, value, wait if use_wait else "off",
        )
        if engine is None:
            engine = AppiumSelfHealingEngine(
                driver=client, platform=platform, intent=intent,
            )
        # 实际签名: try_locate(value, *, preferred_strategy=None) -> (element, strategy_name)
        # 后续 strategy 仍走原 find_element 兜底（asyncio.wait_for per-strategy）
        element_id, _strategy = await engine.try_locate(value)
        return element_id, True


async def _capture_failure_artifacts(client: AppiumRestClient) -> dict:
    """Capture screenshot + page_source on failure. Best-effort: failures are
    logged but don't mask the original error.

    见 spec audit-appium-flow-gaps Task 7 SubTask 7.2。在 execute_intent 的
    except 兜底块里调用，把截图与 page_source 写入 result["failure_artifacts"]。
    截图自身失败时仅记 warning，不让二次异常掩盖原异常。

    Args:
        client: AppiumRestClient 实例（带 session_id；session 失效时截图也会失败）

    Returns:
        dict: 可能含 ``screenshot_b64``（base64 ASCII 串）与 ``page_source``
        （XML 前 5000 字符）。两者均可能缺失（截图/取源失败时）。
    """
    artifacts: dict = {}
    try:
        png_bytes = await client.screenshot()
        artifacts["screenshot_b64"] = base64.b64encode(png_bytes).decode("ascii")
    except Exception as e:
        logger.warning("Failed to capture screenshot: %s", e)
    try:
        ps = await client.page_source()
        # 截断 5000 字符避免日志膨胀（spec Task 7 SubTask 7.2）
        artifacts["page_source"] = ps[:5000]
    except Exception as e:
        logger.warning("Failed to capture page_source: %s", e)
    return artifacts


async def execute_intent(client: AppiumRestClient, intent: dict) -> dict:
    """Execute an intent dict via AppiumRestClient, return structured result.

    Args:
        client: AppiumRestClient instance with session_id
        intent: dict with keys:
            - action: tap / input / scroll / swipe / find_element / back /
              home / press_keycode / long_press / drag / deep_link /
              scroll_to_element
            - selector: {"strategy": ..., "value": ...} (for tap/input/find_element)
            - text: str (for input)
            - direction: up/down/left/right (for scroll/swipe)
            - platform: 1 (Android) / 2 (iOS) (for scroll/swipe 分支)
            - url: str (for deep_link)
            - package: str (for deep_link Android, optional)
            - label: str (for scroll_to_element, optional)

    Returns:
        {"success": bool, "element_id": str?, "error": str?,
         "failure_artifacts": {"screenshot_b64": str?, "page_source": str?}?}

    失败时（AppiumRestError 或非预期异常），result 会附加
    ``failure_artifacts`` 字段携带 base64 截图与前 5000 字符的 page_source，
    便于事后复现/诊断。截图失败不会掩盖原异常（仅记 warning）。
    """
    action = intent.get("action", "")
    restricted_backend = (
        action == "llm_step"
        and os.getenv("APPIUM_AGENT_BACKEND", "").strip().lower() not in ("", "existing")
    )
    try:
        from . import llm_agent, mcp_tools
        from . import mcp_agent as copilot_agent

        udid = str(intent.get("udid") or "")
        host_browser_step = copilot_agent._is_host_browser_step(intent)
        if action == "llm_step" and (
            (not udid and not host_browser_step)
            or not llm_agent.recovery_enabled() or not mcp_tools.enabled()
        ):
            return {
                "success": False,
                "error": "Copilot execution requires an Android device for device steps, enabled recovery, and configured MCP tools",
            }
        if (
            (action in _UI_FIRST_ACTIONS or action == "llm_step")
            and (udid or host_browser_step)
            and llm_agent.recovery_enabled() and mcp_tools.enabled()
        ):
            logger.info("Mobile UI-first execution action=%s; stored locator is a hint only", action)
            outcome = await llm_agent.recover_to_goal(client, intent, udid=udid)
            ui_fallback = "copilot_ui_first" if outcome.get("mode") == "copilot" else "mcp_ui_first"
            if outcome.get("verified") and (
                outcome.get("verification_mode") == "llm_judged" or outcome.get("evidence")
            ):
                result = {
                    "success": True,
                    "fallback": ui_fallback,
                    "verified": True,
                    "verified_by": outcome.get("verified_by"),
                    "performed": outcome.get("performed", 0),
                    "action_receipts": outcome.get("action_receipts", []),
                }
                if outcome.get("verification_mode") == "llm_judged":
                    result["verification_mode"] = "llm_judged"
                    result["reason"] = outcome["reason"]
                if outcome.get("case_step_results") is not None:
                    result["case_step_results"] = outcome["case_step_results"]
                    result["case_run_success"] = all(
                        item.get("status") == "passed"
                        for item in outcome["case_step_results"]
                    )
                if outcome.get("evidence"):
                    result["evidence"] = outcome["evidence"]
                return result
            error = outcome.get("error") or "Agent did not confirm the step goal from the current UI"
            logger.warning(
                "Mobile UI-first goal not verified after %d completed action(s)",
                outcome.get("performed", 0),
            )
            result = {
                "success": False, "error": error, "fallback": ui_fallback,
                "verified": False, "performed": outcome.get("performed", 0),
                "action_receipts": outcome.get("action_receipts", []),
            }
            if outcome.get("case_step_results") is not None:
                result["case_step_results"] = outcome["case_step_results"]
                result["case_run_success"] = False
                # The MCP request completed and returned authoritative per-step
                # outcomes. Keep the transport/dispatch step successful so the
                # runner does not close the run before it persists that list.
                result["success"] = True
                result["verified"] = True
                result["verified_by"] = "llm"
                result["verification_mode"] = "llm_judged"
                result["reason"] = "Copilot returned the full-case step outcomes"
            if not restricted_backend:
                artifacts = await _capture_failure_artifacts(client)
                if artifacts:
                    result["failure_artifacts"] = artifacts
            return result
        if action == "tap":
            return await _do_tap(client, intent)
        elif action == "input":
            return await _do_input(client, intent)
        elif action == "scroll":
            return await _do_scroll(client, intent)
        elif action == "swipe":
            return await _do_swipe(client, intent)
        elif action == "find_element":
            return await _do_find_element(client, intent)
        elif action == "back":
            return await _do_back(client, intent)
        elif action == "home":
            return await _do_home(client, intent)
        elif action == "press_keycode":
            return await _do_press_keycode(client, intent)
        elif action == "long_press":
            return await _do_long_press(client, intent)
        elif action == "drag":
            return await _do_drag(client, intent)
        elif action == "deep_link":
            return await _do_deep_link(client, intent)
        elif action == "scroll_to_element":
            return await _do_scroll_to_element(client, intent)
        else:
            return {"success": False, "error": f"unknown action: {action}"}
    except AppiumRestError as e:
        if is_session_lost(e):
            # The session (instrumentation) is dead - retrying is pointless.
            # Bubble up so the dispatcher can recreate the session and retry.
            logger.error(
                "Appium session lost during intent '%s': %s", action, e,
            )
            raise
        logger.error("Appium intent '%s' failed: %s", action, e)
        artifacts = None if restricted_backend else await _capture_failure_artifacts(client)
        result: dict = {
            "success": False,
            "error": f"{action} failed: {e.endpoint} {e.status_code} {e.body}",
        }
        if artifacts:
            result["failure_artifacts"] = artifacts
        return result
    except Exception as e:
        logger.exception("Unexpected error executing intent '%s'", action)
        artifacts = None if restricted_backend else await _capture_failure_artifacts(client)
        result = {
            "success": False,
            "error": f"{action} unexpected: {type(e).__name__}: {e}",
        }
        if artifacts:
            result["failure_artifacts"] = artifacts
        return result


async def _locate_or_recover(
    client: AppiumRestClient,
    intent: dict,
    using: str,
    value: str,
) -> tuple[Optional[str], bool, Optional[dict], Optional[Exception]]:
    """Locate an element; recover lookup misses and invalid locator syntax.

    This is the harness-level adaptivity layer: the stored locator is still the
    fast path, but a screen the harness did not predict (sign-in, first-run
    consent, ...) no longer fails the whole step - the agent reads the actual
    UI, performs the missing action(s) and verifies the observed outcome.

    Returns ``(element_id, used_fallback, recovery, error)``. ``element_id`` is
    ``None`` after agent recovery; the caller must use verified evidence,
    not screen movement or the obsolete locator, to decide completion.
    """
    from .llm_agent import recover_to_goal, recovery_enabled

    try:
        if intent.get("udid") and recovery_enabled():
            element_id = await client.find_element(using=using, value=value)
            used = False
        else:
            element_id, used = await _locate_with_self_healing(client, intent, using, value)
        return element_id, used, None, None
    except (AppiumRestError, AppiumContextTransitionRequired) as exc:
        if not (
            isinstance(exc, AppiumContextTransitionRequired)
            or _is_element_missing(exc) or is_invalid_selector(exc)
        ):
            raise
        last_error = exc
        logger.info("Locator recovery observing current UI after: %s", exc)
        recovery = await recover_to_goal(
            client, intent, udid=str(intent.get("udid") or ""),
        )
        if recovery.get("verified") and recovery.get("evidence"):
            return None, False, recovery, None
        logger.info(
            "Self-healing + LLM recovery did not reach the goal: %s (%d action(s) done)",
            recovery.get("error"), recovery.get("progress") or 0,
        )
        return None, False, recovery, last_error


async def _do_tap(client: AppiumRestClient, intent: dict) -> dict:
    using, value = _build_selector_payload(intent)
    label = str(intent.get("label") or "").strip()
    udid = str(intent.get("udid") or "")

    # Browser page first: the click targets live in the DOM, invisible to
    # UiAutomator. Only when the browser is really in the foreground.
    if udid and label:
        hit = await webview_cdp.find_element_by_label(udid, label)
        if hit is not None:
            clicked = await webview_cdp.act_on_index(
                udid, int(hit["index"]), "click",
            )
            if clicked.get("success"):
                logger.info("tap '%s' via DevTools page", label)
                return {"success": True, "fallback": "webview_cdp"}
            logger.info(
                "DevTools click on '%s' failed (%s) - trying native",
                label, clicked.get("error"),
            )

    element_id, used_fallback, recovery, error = await _locate_or_recover(
        client, intent, using, value,
    )
    if element_id:
        await client.click(element_id)
        result: dict = {"success": True, "element_id": element_id}
        if recovery:
            result["fallback"] = "self_healing+llm_recovery"
            result["llm_recovery"] = recovery.get("actions")
        elif used_fallback:
            result["fallback"] = "self_healing"
        return result

    if recovery and recovery.get("verified") and recovery.get("evidence"):
        return {
            "success": True,
            "fallback": "llm_verified",
            "llm_recovery": recovery.get("actions"),
        }
    if error is not None:
        raise error
    raise AppiumRestError(404, "tap target not found and outcome not verified", "tap")


async def _do_input(client: AppiumRestClient, intent: dict) -> dict:
    using, value = _build_selector_payload(intent)
    text = intent.get("text", "")
    label = str(intent.get("label") or "").strip()
    udid = str(intent.get("udid") or "")

    if udid and label and text:
        hit = await webview_cdp.find_element_by_label(udid, label)
        if hit is not None:
            filled = await webview_cdp.act_on_index(
                udid, int(hit["index"]), "fill", text,
            )
            if filled.get("success"):
                logger.info("fill '%s' via DevTools page", label)
                return {"success": True, "fallback": "webview_cdp"}

    element_id, used_fallback, recovery, error = await _locate_or_recover(
        client, intent, using, value,
    )
    if element_id:
        await client.send_keys(element_id, text)
        result: dict = {"success": True, "element_id": element_id}
        if recovery:
            result["fallback"] = "self_healing+llm_recovery"
            result["llm_recovery"] = recovery.get("actions")
        elif used_fallback:
            result["fallback"] = "self_healing"
        return result

    if recovery and recovery.get("verified") and recovery.get("evidence"):
        return {
            "success": True,
            "fallback": "llm_verified",
            "llm_recovery": recovery.get("actions"),
        }
    if error is not None:
        raise error
    raise AppiumRestError(404, "input target not found and outcome not verified", "input")


async def _do_scroll(client: AppiumRestClient, intent: dict) -> dict:
    direction = intent.get("direction", "down")
    platform = intent.get("platform", 1)

    if platform == 1:
        # Android: mobile: scrollGesture with percent + 动态屏幕边界框
        size = await client.get_window_size()
        payload = {
            "left": 0,
            "top": 0,
            "width": size["width"],
            "height": size["height"],
            "direction": direction,
            "percent": 0.75,
        }
        await client.execute_script("mobile: scrollGesture", payload)
    else:
        # iOS: mobile: scroll with direction only
        await client.execute_script("mobile: scroll", {"direction": direction})
    return {"success": True}


async def _do_swipe(client: AppiumRestClient, intent: dict) -> dict:
    direction = intent.get("direction", "left")
    platform = intent.get("platform", 1)

    if platform == 1:
        # Android: mobile: swipeGesture with percent + 动态屏幕边界框
        size = await client.get_window_size()
        payload = {
            "left": 0,
            "top": 0,
            "width": size["width"],
            "height": size["height"],
            "direction": direction,
            "percent": 0.75,
        }
        await client.execute_script("mobile: swipeGesture", payload)
    else:
        # iOS: mobile: swipe with direction only
        await client.execute_script("mobile: swipe", {"direction": direction})
    return {"success": True}


async def _screen_readable(client: AppiumRestClient, udid: str) -> bool:
    """True when the current screen exposes something a verdict can rest on.

    A negative verify ("this prompt must not appear") is only meaningful when
    the harness can actually see the screen. Without this gate the agent's own
    ``verify_ok`` on an unreadable screen (a lone WebView container) produced a
    vacuous pass.
    """
    snap = await webview_snapshot(udid) if udid else None
    if snap and ((snap.get("text") or "").strip() or (snap.get("elements") or [])):
        return True
    try:
        source = await client.page_source()
    except AppiumRestError as exc:
        if is_session_lost(exc):
            raise
        return False
    return native_has_content(source)


async def _do_find_element(client: AppiumRestClient, intent: dict) -> dict:
    from .llm_agent import recover_to_goal

    using, value = _build_selector_payload(intent)
    label = str(intent.get("label") or "").strip()
    expected_absent = intent.get("expected") is False
    udid = str(intent.get("udid") or "")

    def _verdict(found: bool, element_id: str = "", fallback: str = "") -> dict:
        """Turn 'element found?' into the step verdict honouring polarity."""
        if expected_absent:
            if found:
                return {
                    "success": False,
                    "error": (
                        f"element '{label or value}' is present but the step "
                        "expects it to be absent"
                    ),
                    "element_absent": False,
                }
            result = {"success": True, "element_absent": True}
            if element_id:
                result["element_id"] = element_id
            if fallback:
                result["fallback"] = fallback
            return result
        if not found:
            return {"success": False, "error": "element not found"}
        result = {"success": True, "element_id": element_id}
        if fallback:
            result["fallback"] = fallback
        return result

    # --- 1) Live browser page (authoritative for web content) ---------------
    on_web_page = False
    if label:
        dom_hit = await webview_contains_text(udid, label)
        on_web_page = dom_hit is not None
        if dom_hit is True:
            return _verdict(True, fallback="webview_cdp")
        if dom_hit is False and expected_absent:
            # Absence must hold everywhere the user could see the text:
            # the page AND the native hierarchy (a system dialog on top).
            native_hit = False
            try:
                native_hit = native_contains_text(
                    await client.page_source(), label,
                )
            except AppiumRestError as exc:
                if is_session_lost(exc):
                    raise
            if native_hit:
                return _verdict(True, fallback="native_text")
            return _verdict(False, fallback="webview_cdp+native")
        if dom_hit is False and not expected_absent:
            # The page is up but the expected text is not there yet (e.g. still
            # on the sign-in wall): skip the 15s native wait, go straight to
            # the agent.
            logger.info(
                "verify '%s': browser page has no match (%s) - recovery",
                label, "expected present",
            )

    # --- 2) Native hierarchy ------------------------------------------------
    native_checked = False
    last_error: Optional[Exception] = None
    if not (on_web_page and not expected_absent):
        native_checked = True
        try:
            element_id, used_fallback = await _locate_with_self_healing(
                client, intent, using, value
            )
            if await client.is_displayed(element_id):
                return _verdict(
                    True, element_id, "self_healing" if used_fallback else "",
                )
            if expected_absent:
                return _verdict(False)
        except (AppiumRestError, AppiumContextTransitionRequired) as e:
            if not (
                isinstance(e, AppiumContextTransitionRequired)
                or _is_element_missing(e) or is_invalid_selector(e)
            ):
                raise
            last_error = e

    # --- 3) Agent recovery: the screen is not the one the harness expected --
    recovery = await recover_to_goal(client, intent, udid=udid)
    recovered = bool(recovery.get("recovered"))
    if recovered:
        logger.info(
            "LLM recovery reached the goal (%d actions)",
            len(recovery.get("actions") or []),
        )
    if recovery.get("verified") and recovery.get("evidence"):
        evidence = recovery["evidence"]
        logger.info("Goal verified from refreshed %s observation", evidence["source"])
        return _verdict(not expected_absent, fallback=f"{evidence['source']}_verify")

    # --- 4) Final truth check ----------------------------------------------
    # The verdict must come from the CURRENT screen, never from the agent's own
    # claim. The agent can give up on a page that was mid-redirect (its last
    # snapshot was blank) while the page has arrived by now - reading it again
    # costs ~0.5 s and turns that race into a pass. A decisive page answer ends
    # the step. Do not start another locator wait after the agent budget.
    if label:
        dom_hit = await webview_contains_text(udid, label)
        if dom_hit is True:
            return _verdict(
                True,
                fallback="after_llm_recovery" if recovered else "page_recheck",
            )
        if dom_hit is False and expected_absent:
            native_hit = False
            try:
                native_hit = native_contains_text(await client.page_source(), label)
            except AppiumRestError as exc:
                if is_session_lost(exc):
                    raise
            if not native_hit:
                return _verdict(
                    False,
                    fallback="after_llm_recovery" if recovered else "page_recheck",
                )
            return _verdict(True, fallback="native_text")
    try:
        source = await client.page_source()
        if label and native_contains_text(source, label):
            return _verdict(True, fallback="native_text")
    except AppiumRestError as e:
        if is_session_lost(e):
            raise
    if expected_absent and (recovered or recovery.get("progress")):
        # Absence only counts when the harness can see the screen it is judging.
        if await _screen_readable(client, udid):
            return _verdict(
                False,
                fallback="after_llm_recovery" if recovered else "after_llm_actions",
            )
        return {
            "success": False,
            "error": (
                "cannot judge absence: neither the browser page nor the native "
                "hierarchy exposes readable content (screen unobservable)"
            ),
            "inconclusive": True,
            "llm_recovery": recovery.get("actions"),
        }

    # --- 5) Failure: structured result + diagnostics ------------------------
    result: dict = {
        "success": False,
        "error": (
            (f"find_element failed: {last_error}" if last_error else
             f"element '{label or value}' not found")
            + (" (native path checked)" if native_checked else " (browser page)")
        ),
    }
    if recovery.get("actions"):
        result["llm_recovery"] = recovery.get("actions")
        result["llm_recovery_error"] = recovery.get("error")
    artifacts = await _capture_failure_artifacts(client)
    if artifacts:
        result["failure_artifacts"] = artifacts
    if intent.get("include_screenshot"):
        try:
            png_bytes = await client.screenshot()
            result["screenshot_b64"] = base64.b64encode(
                png_bytes
            ).decode("ascii")
        except Exception as screenshot_err:
            logger.warning(
                "include_screenshot requested but page screenshot failed: %s",
                screenshot_err,
            )
    return result


# ── Task 2: back / home / press_keycode ──────────────────────────────────────
# Android 原生导航按键。BACK=4, HOME=3 (Android KeyEvent constants)。
# 见 spec audit-appium-flow-gaps Task 2 SubTask 2.2。

_ANDROID_KEYCODE_BACK = 4
_ANDROID_KEYCODE_HOME = 3


async def _do_back(client: AppiumRestClient, intent: dict) -> dict:
    """Android Back 键 (keycode=4)。

    intent 不需要参数；platform 必须是 Android (1)。iOS 等价物通常由
    `mobile: alert` 或环境级返回手势处理，不在此分支覆盖。
    """
    await client.press_keycode(_ANDROID_KEYCODE_BACK)
    return {"success": True}


async def _do_home(client: AppiumRestClient, intent: dict) -> dict:
    """Android Home 键 (keycode=3)。

    与 _do_back 同样无参数；调用方负责确保 platform=Android。
    """
    await client.press_keycode(_ANDROID_KEYCODE_HOME)
    return {"success": True}


async def _do_press_keycode(client: AppiumRestClient, intent: dict) -> dict:
    """透传任意 keycode + 可选 metastate。

    intent 字段:
        keycode: int (required) — Android KeyEvent keycode (3/4/24/25/27/...)
        metastate: int (optional) — 组合键 meta flags (SHIFT/ALT/CTRL)
    """
    keycode = intent.get("keycode")
    if keycode is None:
        return {"success": False, "error": "press_keycode requires 'keycode' field"}
    metastate = int(intent.get("metastate", 0) or 0)
    await client.press_keycode(int(keycode), metastate=metastate)
    return {"success": True}


# ── Task 4: long_press / drag ─────────────────────────────────────────────────
# 见 spec audit-appium-flow-gaps Task 4 SubTask 4.1 / 4.2。
# long_press 调 mobile: longClickGesture (Android UiAutomator2 + iOS XCUITest
# 通用 mobile: 扩展)；drag 调 mobile: dragGesture。


async def _do_long_press(client: AppiumRestClient, intent: dict) -> dict:
    """长按元素，触发 context menu / 长按反馈。

    intent 字段:
        selector: {"strategy": ..., "value": ...} (required) — 元素定位
        duration: int (optional, default 1500ms) — 长按持续时间

    Returns:
        {"success": True, "element_id": str}
        成功时附带 element_id，便于上层断言/截图。
    """
    using, value = _build_selector_payload(intent)
    element_id, used_fallback = await _locate_with_self_healing(client, intent, using, value)
    duration = int(intent.get("duration", 1500) or 1500)
    await client.execute_script(
        "mobile: longClickGesture",
        {"elementId": element_id, "duration": duration},
    )
    result: dict = {"success": True, "element_id": element_id}
    if used_fallback:
        result["fallback"] = "self_healing"
    return result


async def _do_drag(client: AppiumRestClient, intent: dict) -> dict:
    """拖拽元素/坐标到目标元素/坐标。

    intent 支持两种形态:
        A) selector 形态 (start/end 都是元素):
            start: {"strategy": ..., "value": ...}
            end:   {"strategy": ..., "value": ...}
        B) 坐标形态 (start/end 都是屏幕坐标):
            start_xy: {"x": int, "y": int}
            end_xy:   {"x": int, "y": int}

    duration: int (optional, default 1500ms)

    Returns:
        {"success": True}
    """
    duration = int(intent.get("duration", 1500) or 1500)
    start_selector = intent.get("start")
    end_selector = intent.get("end")
    start_xy = intent.get("start_xy")
    end_xy = intent.get("end_xy")

    if start_selector and end_selector:
        # 元素 → 元素 drag
        start_using, start_value = _selector_to_using_value(start_selector)
        end_using, end_value = _selector_to_using_value(end_selector)
        start_id, _ = await _locate_with_self_healing(client, intent, start_using, start_value)
        end_id, _ = await _locate_with_self_healing(client, intent, end_using, end_value)
        await client.execute_script(
            "mobile: dragGesture",
            {
                "elementId": start_id,
                "endElementId": end_id,
                "duration": duration,
            },
        )
        return {"success": True}

    if start_xy and end_xy:
        # 坐标 → 坐标 drag
        await client.execute_script(
            "mobile: dragGesture",
            {
                "startX": int(start_xy.get("x", 0)),
                "startY": int(start_xy.get("y", 0)),
                "endX": int(end_xy.get("x", 0)),
                "endY": int(end_xy.get("y", 0)),
                "duration": duration,
            },
        )
        return {"success": True}

    return {
        "success": False,
        "error": "drag requires either (start + end) selectors or (start_xy + end_xy) coordinates",
    }


# ── Task 9: deep_link ─────────────────────────────────────────────────────────
# 见 spec audit-appium-flow-gaps Task 9 SubTask 9.1 / 9.2。
# Android 调 mobile: deepLink（args: {url, package?}），iOS 调 mobile: openDeepLink。
# 同 android `am start -W -a android.intent.action.VIEW -d <url>` 的 Appium 封装。


async def _do_deep_link(client: AppiumRestClient, intent: dict) -> dict:
    """通过 deep link 直接进入 App 特定页面（绕过启动导航）。

    intent 字段:
        url: str (required) — deep link URL（如 ``myapp://path?param=1`` 或
            ``https://host/path``）
        platform: int (optional, default 1=Android) — 1=Android, 2=iOS
        package: str (optional, Android-only) — 目标 App 包名，Android 用于
            指定 deep link 接收方；iOS 不需要（URL scheme 已绑定 App）

    Returns:
        {"success": True}

    Raises:
        AppiumRestError: 当 mobile: deepLink / openDeepLink 调用失败（如 URL
            无 App 接收、App 未安装）；由 execute_intent 兜底捕获并附加
            failure_artifacts。
        KeyError: 当 intent 缺少 ``url`` 字段；由 execute_intent 兜底捕获
            （会被包成 ``{action} unexpected: KeyError: 'url'``）。
    """
    url = intent["url"]
    platform = intent.get("platform", 1)  # 默认 Android
    if platform == 1:
        # Android: mobile: deepLink（支持可选 package 指定接收 App）
        package = intent.get("package")
        args: dict = {"url": url}
        if package:
            args["package"] = package
        await client.execute_script("mobile: deepLink", args)
    else:
        # iOS: mobile: openDeepLink（仅 url，App 由 URL scheme 绑定）
        await client.execute_script("mobile: openDeepLink", {"url": url})

    result: dict = {"success": True}
    # A web URL is only "navigated" when the browser really has a document.
    # The intent call returns as soon as the OS hands the URL to Edge; without
    # this check a blank new tab was reported as a successful navigate and the
    # next verify step had no page context at all.
    udid = str(intent.get("udid") or "")
    if platform == 1 and udid and webview_cdp.is_web_url(url):
        await asyncio.sleep(1.0)
        snap = await webview_cdp.wait_for_web_page(udid, timeout=12.0)
        if snap is not None:
            result.update({
                "page_url": snap.get("url"),
                "page_title": snap.get("title"),
                "page_text_len": len(snap.get("text") or ""),
            })
        elif await webview_cdp.ensure_endpoint(udid) is not None:
            return {
                "success": False,
                "error": (
                    f"deep link issued for {url} but the browser never showed "
                    "a readable web page"
                ),
            }
    return result


# ── Task 11: UiScrollable 精确滚动 ──────────────────────────────────────────────
# 见 spec audit-appium-flow-gaps Task 11 SubTask 11.1。
# 仅 Android：调 mobile: scroll（args: {strategy, selector}）让 UiAutomator2
# 用 UiScrollable 在可滚动容器内精确定位元素，避免坐标 scrollGesture 漂移。


async def _do_scroll_to_element(client: AppiumRestClient, intent: dict) -> dict:
    """使用 UiScrollable 精确滚动到目标元素（仅 Android）。

    与 ``_do_scroll``（坐标 + percent）不同，本分支通过 ``mobile: scroll``
    把 selector 传给 UiAutomator2，由 driver 在可滚动容器内 scroll 直到
    元素出现或容器到底。适合长列表（如设置项、菜单）中精确定位一项。

    intent 字段:
        selector: {"strategy": ..., "value": ...} (required) — 目标元素定位
        label: str (optional) — 文本备选用作 fallback，透传给 driver

    Returns:
        {"success": True} 滚动成功
        {"success": False, "error": "element not found after scroll"}
        — 元素在可滚动区域内不存在（status_code=7），返回 False 不抛错，
        便于上层走 fallback 链。

    Raises:
        AppiumRestError: 非 7 状态码（如 session 失效 404 / 500）原样向上抛，
        由 execute_intent 兜底捕获并附加 failure_artifacts。
    """
    selector = intent["selector"]
    using, value = _selector_to_using_value(selector)
    # UiScrollable via mobile: scroll
    args: dict = {
        "strategy": using,  # e.g. "accessibility id"
        "selector": value,
    }
    # optional: label 用于 text-based 滚动定位
    if "label" in intent:
        args["label"] = intent["label"]
    try:
        await client.execute_script("mobile: scroll", args)
        return {"success": True}
    except AppiumRestError as e:
        # Element not found after scroll → return False, don't raise
        # （W3C status_code=7 = no such element）
        if e.status_code == 7:
            return {"success": False, "error": "element not found after scroll"}
        raise
