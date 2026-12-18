"""App-level adapter for mobile context switching (native ↔ webview).

Parallel to site_adapter.py — manages Native ↔ WebView context switching
via ``driver.set_context()`` on the Appium REST client. ``pre_step_hook`` /
``post_step_hook`` mirror SiteAdapter's hook lifecycle, but swap language
switching for context switching.

The underlying ``AppiumRestClient`` exposes async methods (``get_contexts``,
``set_context``, ``get_current_context``) so context switches are
non-blocking on the event loop without manual thread offloading.
"""

from __future__ import annotations

import logging
from typing import Any, List, Optional

from .appium_rest_client import AppiumRestClient, AppiumRestError

logger = logging.getLogger(__name__)


class AppAdapter:
    """Mobile context adapter for Hybrid app testing.

    Wraps a driver session and provides step-level hooks that switch
    contexts. Parallel to SiteAdapter — ``pre_step_hook`` /
    ``post_step_hook`` share the same lifecycle integration points;
    ``switch_language`` is replaced by ``switch_context``.
    """

    # Subclasses override: app bundle id / activity match patterns.
    APP_PATTERNS: List[str] = []

    DEFAULT_WEBVIEW_PATTERN = "WEBVIEW"
    NATIVE_CONTEXT = "NATIVE_APP"

    def __init__(self, driver: AppiumRestClient, *, default_context: str = "NATIVE_APP") -> None:
        self._driver = driver
        self._current_context = default_context
        self._previous_context: Optional[str] = None  # for auto-revert

    # ─── Context switching (native ↔ webview) ───

    async def switch_context(self, target: str) -> None:
        """Public API for explicit context switching (parallel to
        ``SiteAdapter.switch_language``).

        ``target`` can be:
          * ``"NATIVE_APP"`` — switch to native context
          * ``"WEBVIEW"`` — switch to the first available ``WEBVIEW_*``
          * a specific context name (e.g. ``"WEBVIEW_com.example.app"``)
        """
        target = target if target == self.NATIVE_CONTEXT else target.upper()
        await self._switch_context(target)

    async def get_current_context(self) -> str:
        """Return the adapter's tracked current context (no driver round-trip)."""
        return self._current_context

    async def list_contexts(self) -> list[str]:
        """Return all available contexts on the driver."""
        contexts = await self._driver.get_contexts()
        return contexts

    # ─── App switching (foreground / terminate / state query) ───

    async def activate_app(self, bundle_id: str) -> bool:
        """Bring app to foreground (Android: start activity; iOS: activate).

        Args:
            bundle_id: Android package name or iOS bundle id
                (e.g. ``"com.example.app"``).

        Returns:
            True on success.

        Calls ``mobile: activateApp`` via ``execute_script`` with
        ``{"appId": bundle_id}``.
        """
        await self._driver.execute_script("mobile: activateApp", {"appId": bundle_id})
        return True

    async def terminate_app(self, bundle_id: str) -> bool:
        """Terminate app (kill background process).

        Args:
            bundle_id: Android package name or iOS bundle id.

        Returns:
            True on success.

        Calls ``mobile: terminateApp`` via ``execute_script`` with
        ``{"appId": bundle_id}``.
        """
        await self._driver.execute_script("mobile: terminateApp", {"appId": bundle_id})
        return True

    async def query_app_state(self, bundle_id: str) -> int:
        """Query app run state.

        Args:
            bundle_id: Android package name or iOS bundle id.

        Returns:
            int: ``0``=not installed, ``1``=not running,
            ``2``=running in background, ``3``=running in background
            (suspended, iOS), ``4``=running in foreground.

        Calls ``mobile: queryAppState`` via ``execute_script`` and coerces
        the response to ``int``.
        """
        result = await self._driver.execute_script("mobile: queryAppState", {"appId": bundle_id})
        return int(result)

    # ─── Step hooks ───

    async def pre_step_hook(self, step: dict[str, Any]) -> None:
        """Called before each step. Inspects step metadata and triggers
        (in order): app termination → app activation → iOS alert handling →
        context switching.

        App-switch fields (evaluated first so a fresh launch is possible):
          * ``step["terminate_app"] = "<bundle_id>"`` →
            ``await self.terminate_app(bundle_id)``
          * ``step["activate_app"] = "<bundle_id>"`` →
            ``await self.activate_app(bundle_id)``

        Alert fields (evaluated after app switch):
          * ``step["accept_alert"] = True`` → ``await self.handle_alert("accept")``
          * ``step["dismiss_alert"] = True`` → ``await self.handle_alert("dismiss")``
          * neither True → no alert call (idempotent)

        Recognized ``step.context`` values (evaluated last so subsequent
        step actions run in the right context):
          * ``"webview"`` / ``"WEBVIEW"`` — switch to first available ``WEBVIEW_*``
          * ``"native"`` / ``"NATIVE_APP"`` — switch to ``NATIVE_APP``
          * specific webview name e.g. ``"WEBVIEW_com.example.app"``
          * ``None`` / missing — no switch (preserve current, idempotent)
        """
        terminate_bundle = step.get("terminate_app")
        if terminate_bundle:
            await self.terminate_app(terminate_bundle)

        activate_bundle = step.get("activate_app")
        if activate_bundle:
            await self.activate_app(activate_bundle)

        if step.get("accept_alert"):
            await self.handle_alert("accept")
        if step.get("dismiss_alert"):
            await self.handle_alert("dismiss")

        target = step.get("context")
        if target:
            target = target if target == self.NATIVE_CONTEXT else target.upper()
            if target != self._current_context:
                self._previous_context = self._current_context
                await self._switch_context(target)

    async def post_step_hook(self, step: dict[str, Any], result: Any) -> None:
        """Called after each step. Auto-revert to the previous context if the
        step switched contexts, unless step metadata has ``keep_context: True``.
        """
        if step.get("keep_context"):
            return
        if self._previous_context and self._current_context != self._previous_context:
            await self._switch_context(self._previous_context)
            self._previous_context = None

    # ─── iOS alert handling ───

    async def handle_alert(self, action: str = "accept") -> bool:
        """Accept or dismiss an iOS system alert.

        action: "accept" | "dismiss"
        Returns True if alert was present and handled, False if no alert.

        Calls ``mobile: alert`` via ``execute_script`` (POST /session/{sid}/execute/sync
        body ``{"script": "mobile: alert", "args": [{"action": action}]}``).
        When no alert is present the W3C server responds with an error body
        containing ``"no such alert"`` (real Appium: HTTP 404); we swallow it
        and return ``False``. Other errors propagate.
        """
        try:
            await self._driver.execute_script("mobile: alert", {"action": action})
            return True
        except AppiumRestError as e:
            # W3C no-alert：错误体为 "no such alert"（真实 Appium 返回 HTTP 404）。
            # status_code 取自 HTTP 状态行，历史版本在此判 ==27 但 HTTP 27 非法、
            # 真实链路不可达，已删除。
            body = (e.body or "").lower()
            if "no such alert" in body or (e.status_code == 404 and "alert" in body):
                return False
            raise

    # ─── Internal helpers ───

    async def _switch_context(self, target: str) -> None:
        """Perform the actual context switch. ``target`` must already be
        normalized (upper-cased except for ``NATIVE_APP``).
        """
        if target == self.NATIVE_CONTEXT:
            await self._driver.set_context(self.NATIVE_CONTEXT)
            self._current_context = self.NATIVE_CONTEXT
            logger.info("Switched to NATIVE_APP")
            return

        # target is "WEBVIEW" (pattern) or a specific context name
        if target == self.DEFAULT_WEBVIEW_PATTERN:
            contexts = await self._driver.get_contexts()
            webview = next(
                (c for c in contexts if c.startswith(self.DEFAULT_WEBVIEW_PATTERN)),
                None,
            )
            if not webview:
                raise RuntimeError(
                    "No WEBVIEW context available. Current contexts: %s" % (contexts,)
                )
            target = webview

        # target is now a specific context name
        await self._driver.set_context(target)
        self._current_context = target
        logger.info("Switched to context: %s", target)
