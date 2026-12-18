"""Appium element self-healing engine.

Parallel to ``engine_self_healing.py`` (Playwright). When an element locator
fails with the configured strategy, this engine tries a chain of fallback
strategies. On success, the resolved strategy is written to the step's
``resolved_strategy`` metadata field for reuse on subsequent runs.

Strategy fallback chain (platform-dependent):
  - Android (platform=1): accessibility_id -> xpath -> class_name -> uiautomator
  - iOS     (platform=2): accessibility_id -> xpath -> class_name -> predicate_string

Design principles (mirrors engine_self_healing.py):
- Single file, easy to maintain
- Maximum 10s per-strategy timeout (asyncio.wait_for)
- ``driver.find_element`` is an async ``AppiumRestClient`` call (REST API)
- Returns (element, strategy_name) on success; raises last exception on exhaustion
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Optional

from .appium_rest_client import (
    AppiumRestClient, AppiumRestError, is_element_missing,
    is_invalid_selector, is_session_lost,
)

logger = logging.getLogger(__name__)

__all__ = ["AppiumSelfHealingEngine", "AppiumContextTransitionRequired"]


class AppiumContextTransitionRequired(Exception):
    """A foreign-app candidate requires the full agent, not a locator-only click."""


class AppiumSelfHealingEngine:
    """Element locator fallback engine for Appium driver sessions."""

    # Per-spec default per-strategy timeout (seconds).
    DEFAULT_TIMEOUT: float = 10.0

    # Fallback chain for Android (platform=1).
    # Each entry is (W3C using string, canonical strategy name).
    ANDROID_FALLBACK: list[tuple[str, str]] = [
        ("accessibility id", "accessibility_id"),
        ("xpath", "xpath"),
        ("class name", "class_name"),
        ("-android uiautomator", "uiautomator"),
    ]

    # Fallback chain for iOS (platform=2).
    IOS_FALLBACK: list[tuple[str, str]] = [
        ("accessibility id", "accessibility_id"),
        ("xpath", "xpath"),
        ("class name", "class_name"),
        ("-ios predicate string", "predicate_string"),
    ]

    # LLM 兜底低于此置信度不采纳：误点错误元素（甚至别的 App）比如实失败更危险。
    LLM_MIN_CONFIDENCE: float = 0.6

    def __init__(
        self,
        driver: AppiumRestClient,
        platform: int,
        *,
        intent: Optional[dict] = None,
        timeout: Optional[float] = None,
    ) -> None:
        self._driver = driver
        self._platform = platform
        # 用户意图描述，供 LLM 兜底分支推断选择器使用
        self._intent = intent or {}
        self._timeout = float(timeout) if timeout is not None else self.DEFAULT_TIMEOUT

    async def try_locate(
        self,
        value: str,
        *,
        preferred_strategy: Optional[str] = None,
    ) -> tuple[Any, str]:
        """Try the preferred strategy first, then walk the fallback chain.

        Args:
            value: The user-supplied locator value. Only syntactically
                compatible strategies receive it; semantic alternatives
                are inferred from the current hierarchy.
            preferred_strategy: Optional strategy name to try first (e.g. a
                previously recorded ``resolved_strategy``). If it does not
                match any chain entry, the original chain order is preserved.

        Returns:
            ``(element, strategy_name)`` on success.

        Raises:
            Exception: The last strategy's exception if all strategies fail.
            RuntimeError: If the chain is empty (defensive).
        """
        chain = self.IOS_FALLBACK if self._platform == 2 else self.ANDROID_FALLBACK
        if preferred_strategy:
            chain = self._reorder_chain(chain, preferred_strategy)

        last_exc: Optional[BaseException] = None
        for by_const, by_name in chain:
            if not self._supports_value(by_name, value):
                continue
            try:
                element = await asyncio.wait_for(
                    self._driver.find_element(using=by_const, value=value),
                    timeout=self._timeout,
                )
                logger.info(
                    "[AppiumSelfHeal] Element located via %s='%s'",
                    by_name,
                    value,
                )
                return element, by_name
            except asyncio.TimeoutError as e:
                logger.debug(
                    "[AppiumSelfHeal] %s='%s' timed out after %.1fs",
                    by_name,
                    value,
                    self._timeout,
                )
                last_exc = e
            except Exception as e:
                if is_session_lost(e) or (
                    isinstance(e, AppiumRestError)
                    and not (is_element_missing(e) or is_invalid_selector(e))
                ):
                    raise
                logger.debug(
                    "[AppiumSelfHeal] %s='%s' failed: %s",
                    by_name,
                    value,
                    e,
                )
                last_exc = e

        # 规则链全部失败 → LLM 兜底
        try:
            from .llm_locator import infer_selector_from_page_source, LLMLocatorError
            xml = await self._driver.page_source()
            inferred = await infer_selector_from_page_source(
                intent=self._intent,
                page_source=xml,
                platform=self._platform,
            )
            using = inferred["using"]
            value = inferred["value"]
            confidence = float(inferred.get("confidence") or 0)
            if confidence < self.LLM_MIN_CONFIDENCE:
                raise LLMLocatorError(
                    f"rejected {using}='{value}': confidence {confidence} < {self.LLM_MIN_CONFIDENCE}"
                )
            element_id = await self._driver.find_element(using=using, value=value)
            await self._reject_foreign_package(element_id, using, value)
            # 命中后写 resolved_strategy 供下次复用
            if hasattr(self, "_step") and isinstance(self._step, dict):
                self._step["resolved_strategy"] = {"using": using, "value": value}
            logger.info(
                "[AppiumSelfHeal] LLM fallback located element: using=%s value=%s confidence=%s",
                using,
                value,
                inferred.get("confidence"),
            )
            return element_id, "llm"
        except LLMLocatorError as e:
            logger.warning("[AppiumSelfHeal] LLM fallback failed: %s", e)
            # 抛原规则链最后一项异常（不吞）
            if last_exc is not None:
                raise last_exc
            raise RuntimeError(
                "Self-healing exhausted all strategies; LLM fallback failed: %s" % e
            ) from e

    async def _reject_foreign_package(self, element_id: str, using: str, value: str) -> None:
        """Hand foreign-app candidates to goal-aware recovery without clicking."""
        app_package = str(self._intent.get("app_package") or "").strip()
        if not app_package or self._platform != 1:
            return
        try:
            element_package = await self._driver.attribute(element_id, "package")
        except Exception as e:  # noqa: BLE001 — 属性不可读不应阻断定位
            if is_session_lost(e):
                raise
            logger.debug("[AppiumSelfHeal] package attribute unavailable: %s", e)
            return
        if element_package and element_package != app_package:
            raise AppiumContextTransitionRequired(
                f"rejected {using}='{value}': element belongs to {element_package}, "
                f"not the app under test {app_package}"
            )

    @staticmethod
    def _supports_value(strategy: str, value: str) -> bool:
        """Do not reinterpret a plain label as executable locator syntax."""
        value = value.strip()
        if strategy == "xpath":
            return value.startswith(("/", "("))
        if strategy == "class_name":
            return bool(re.fullmatch(
                r"(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+|XCUIElementType[A-Za-z]+)",
                value,
            ))
        if strategy == "uiautomator":
            return value.startswith(("new UiSelector(", "new UiScrollable("))
        if strategy == "predicate_string":
            return value.upper() in ("TRUEPREDICATE", "FALSEPREDICATE") or bool(re.search(
                r"=|<|>|\b(?:CONTAINS|BEGINSWITH|ENDSWITH|MATCHES|LIKE|IN)\b",
                value, re.IGNORECASE,
            ))
        return True

    async def try_locate_with_wait(
        self,
        value: str,
        *,
        using: str = "accessibility id",
        timeout: float = 10.0,
    ) -> tuple[str, str]:
        """Locate an element with explicit wait via ``wait_for_element``.

        Thin wrapper around ``AppiumRestClient.wait_for_element`` that
        surfaces the resolved ``(element_id, strategy_used)`` tuple shape
        expected by ``appium_executor._locate_with_self_healing``. Unlike
        ``try_locate`` this does NOT walk the fallback chain — callers use
        it for the primary strategy only and fall back to ``try_locate``
        when the wait exhausts.

        Args:
            value: Locator value to search for.
            using: W3C using string (default "accessibility id").
            timeout: Seconds to wait before giving up (default 10s).

        Returns:
            ``(element_id, using)`` on success.

        Raises:
            AppiumRestError: On timeout (404) or any non-404 server error.
        """
        eid = await self._driver.wait_for_element(
            using=using, value=value, timeout=timeout
        )
        return eid, using

    async def heal_and_record(
        self,
        step: dict[str, Any],
        value: str,
        *,
        preferred_strategy: Optional[str] = None,
    ) -> tuple[Any, str]:
        """Run ``try_locate`` and on success write ``resolved_strategy`` to step.

        Args:
            step: Step metadata dict. On success, ``step["resolved_strategy"]``
                is set to the resolved strategy name for reuse on subsequent
                runs.
            value: The user-supplied locator value.
            preferred_strategy: Optional strategy name to try first.

        Returns:
            ``(element, resolved_strategy)``.
        """
        element, strategy = await self.try_locate(
            value, preferred_strategy=preferred_strategy
        )
        step["resolved_strategy"] = strategy
        logger.info(
            "[AppiumSelfHeal] Step resolved_strategy written: %s", strategy
        )
        return element, strategy

    def _reorder_chain(
        self,
        chain: list[tuple[str, str]],
        preferred: str,
    ) -> list[tuple[str, str]]:
        """Move the preferred strategy to the front of the fallback chain.

        If ``preferred`` does not match any chain entry (case-insensitive),
        the original chain order is returned unchanged.
        """
        preferred_lower = preferred.lower()
        for i, (_, name) in enumerate(chain):
            if name == preferred_lower:
                return [chain[i]] + chain[:i] + chain[i + 1:]
        return chain
