"""Appium REST API async client.

Wraps all Appium Server REST endpoints (http://appium.io/docs/en/latest/reference/api/)
using httpx.AsyncClient. No dependency on Appium-Python-Client.

被 appium_executor.py 直接调用：
    from .appium_rest_client import AppiumRestClient
    client = await AppiumRestClient.create_session(base_url, caps)
    element_id = await client.find_element(using="accessibility id", value="login")
"""
import asyncio
import base64
import logging
import time
import xml.etree.ElementTree as ET
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

# W3C 标准 capability 键；其余键 Appium 2.x 要求带 vendor 前缀（否则 POST /session 400）。
W3C_STANDARD_CAPS = frozenset({
    "browserName", "browserVersion", "platformName", "acceptInsecureCerts",
    "pageLoadStrategy", "proxy", "setWindowRect", "timeouts",
    "strictFileInteractability", "unhandledPromptBehavior", "webSocketUrl",
})


def to_w3c_capabilities(capabilities: dict[str, Any]) -> dict[str, Any]:
    """非标准且无前缀的键补 ``appium:``；已带前缀（含 ``appium:options``）原样保留。"""
    return {
        key if ":" in key or key in W3C_STANDARD_CAPS else f"appium:{key}": value
        for key, value in capabilities.items()
    }


class AppiumRestError(Exception):
    """REST API call failure. Contains HTTP status_code + body."""
    def __init__(self, status_code: int, body: str, endpoint: str):
        self.status_code = status_code
        self.body = body
        self.endpoint = endpoint
        super().__init__(f"Appium REST {endpoint} failed: {status_code} {body}")


class AppiumSessionLost(AppiumRestError):
    """The session itself is unusable (dead instrumentation / terminated session).

    Retrying the command is pointless - the caller must drop the driver and
    create a new Appium session.
    """


#: Response fragments that prove the UiAutomator2/XCUITest instrumentation is
#: gone. ``invalid session id`` is the W3C answer once the server reaped it.
_SESSION_LOST_MARKERS = (
    "instrumentation process is not running",
    "cannot be proxied to uiautomator2 server",
    "cannot be proxied to xcuitest",
    "invalid session id",
    "session is either terminated",
    "a session is either terminated or not started",
)


def is_session_lost(error: BaseException) -> bool:
    """True when ``error`` means the Appium session must be recreated."""
    if isinstance(error, AppiumSessionLost):
        return True
    body = ""
    if isinstance(error, AppiumRestError):
        body = (error.body or "").lower()
    if not body:
        body = str(error or "").lower()
    return any(marker in body for marker in _SESSION_LOST_MARKERS)


def is_element_missing(error: BaseException) -> bool:
    """An element lookup miss, never a dead session."""
    if not isinstance(error, AppiumRestError) or is_session_lost(error):
        return False
    body = (error.body or "").lower()
    return error.status_code == 404 or any(
        marker in body for marker in (
            "no such element", "element not found", "could not be located",
        )
    )


def is_invalid_selector(error: BaseException) -> bool:
    """Bad locator syntax is recoverable; unrelated HTTP 400 errors are not."""
    return (
        isinstance(error, AppiumRestError)
        and not is_session_lost(error)
        and error.status_code == 400
        and any(marker in (error.body or "").lower() for marker in (
            "invalid selector", "could not parse selector",
        ))
    )



class AppiumRestClient:
    """Async REST client bound to a single Appium session.

    Use `await AppiumRestClient.create_session(base_url, caps)` to obtain an instance.
    """

    DEFAULT_TIMEOUT = 30.0  # seconds

    def __init__(self, base_url: str, session_id: str, http_client: httpx.AsyncClient):
        self.base_url = base_url.rstrip("/")
        self.session_id = session_id
        self._http = http_client

    # ---- Session lifecycle ----

    @classmethod
    async def create_session(cls, base_url: str, capabilities: dict[str, Any], *, timeout: float = DEFAULT_TIMEOUT) -> "AppiumRestClient":
        """POST /session → returns AppiumRestClient with session_id populated."""
        # Appium 2.x 接受 W3C capabilities.alwaysMatch
        body = {"capabilities": {"alwaysMatch": to_w3c_capabilities(capabilities), "firstMatch": [{}]}}
        async with httpx.AsyncClient(timeout=timeout) as http:
            resp = await http.post(f"{base_url.rstrip('/')}/session", json=body)
            if resp.status_code != 200:
                raise AppiumRestError(resp.status_code, resp.text, "POST /session")
            data = resp.json()
            # Appium 响应可能直接是 {"sessionId": "...", "capabilities": {...}}
            # 或 W3C 风格 {"value": {"sessionId": "..."}}
            session_id = data.get("sessionId") or data.get("value", {}).get("sessionId")
            if not session_id:
                raise AppiumRestError(resp.status_code, resp.text, "POST /session (no sessionId)")
            return cls(base_url, session_id, httpx.AsyncClient(timeout=timeout))
            # 注：返回时新建一个 AsyncClient 给后续调用使用（外部 manage 的生命周期）

    async def delete_session(self) -> None:
        """DELETE /session/{sid}."""
        await self._request("DELETE", f"/session/{self.session_id}")
        await self._http.aclose()

    async def is_alive(self) -> bool:
        """Return False only when Appium confirms the session is gone.

        A transport timeout is inconclusive: the session may still own the
        device, so callers must not create a replacement on that evidence.
        """
        try:
            await self._request("GET", f"/session/{self.session_id}/timeouts")
            return True
        except AppiumSessionLost:
            return False

    async def aclose(self) -> None:
        """只关闭本地 HTTP 连接（会话已在服务端失效时用，不再发 DELETE）。"""
        await self._http.aclose()

    # ---- Element location ----

    async def find_element(self, *, using: str, value: str) -> str:
        """POST /session/{sid}/element → element_id (W3C using string)."""
        data = await self._request("POST", f"/session/{self.session_id}/element",
                                    json={"using": using, "value": value})
        # W3C 响应：{"value": {"element-6066-11e4-a52e-4f735466cecf": "..."}}
        # 兼容旧风格 {"ELEMENT": "..."} / {"value": {"ELEMENT": "..."}}
        v = data.get("value", data)
        for key in ("element-6066-11e4-a52e-4f735466cecf", "ELEMENT"):
            if key in v:
                return v[key]
        raise AppiumRestError(200, str(data), "find_element (missing element id)")

    async def find_elements(self, *, using: str, value: str) -> list[str]:
        """POST /session/{sid}/elements → list of element_id."""
        data = await self._request("POST", f"/session/{self.session_id}/elements",
                                    json={"using": using, "value": value})
        result = []
        for item in data.get("value", []):
            for key in ("element-6066-11e4-a52e-4f735466cecf", "ELEMENT"):
                if key in item:
                    result.append(item[key])
                    break
        return result

    async def wait_for_element(
        self,
        *,
        using: str,
        value: str,
        timeout: float = 10.0,
        poll: float = 0.5,
    ) -> str:
        """Poll find_element until success or timeout.

        Repeats ``find_element`` every ``poll`` seconds up to ``timeout``
        seconds. Only ``AppiumRestError`` with ``status_code == 404``
        (no such element) is retried; any other status code (e.g. 500 or
        session invalid) is raised immediately so transient locator misses
        can be retried without masking real server errors.

        Args:
            using: W3C locator strategy string (e.g. "accessibility id").
            value: Locator value to search for.
            timeout: Max seconds to wait before giving up (default 10s).
            poll: Seconds between attempts (default 0.5s).

        Returns:
            str: The resolved ``element_id`` on first success.

        Raises:
            AppiumRestError: The last failure if a non-404 error was seen,
                or a synthetic 404 timeout error if every poll returned 404
                within the deadline.
        """
        deadline = time.monotonic() + timeout
        last_err: Optional[AppiumRestError] = None
        while time.monotonic() < deadline:
            try:
                return await self.find_element(using=using, value=value)
            except AppiumRestError as e:
                # 404 = no such element → retry; other errors raise immediately.
                if e.status_code != 404:
                    raise
                last_err = e
                await asyncio.sleep(poll)
        # Timed out: surface the last 404 if any, otherwise synthesize a
        # 404 so callers see a consistent "element not found" error.
        if last_err is not None:
            raise last_err
        raise AppiumRestError(
            404,
            "timeout waiting for element",
            f"wait_for_element({using}={value})",
        )

    # ---- Element interaction ----

    async def click(self, element_id: str) -> None:
        await self._request("POST", f"/session/{self.session_id}/element/{element_id}/click", json={})

    async def send_keys(self, element_id: str, text: str) -> None:
        await self._request("POST", f"/session/{self.session_id}/element/{element_id}/value",
                            json={"text": text})

    async def clear(self, element_id: str) -> None:
        await self._request("POST", f"/session/{self.session_id}/element/{element_id}/clear", json={})

    async def get_text(self, element_id: str) -> str:
        data = await self._request("GET", f"/session/{self.session_id}/element/{element_id}/text")
        return data.get("value", "")

    async def is_displayed(self, element_id: str) -> bool:
        data = await self._request("GET", f"/session/{self.session_id}/element/{element_id}/displayed")
        return bool(data.get("value", False))

    async def is_enabled(self, element_id: str) -> bool:
        data = await self._request("GET", f"/session/{self.session_id}/element/{element_id}/enabled")
        return bool(data.get("value", False))

    async def attribute(self, element_id: str, name: str) -> Optional[str]:
        data = await self._request("GET", f"/session/{self.session_id}/element/{element_id}/attribute/{name}")
        return data.get("value")

    async def get_rect(self, element_id: str) -> dict[str, int]:
        data = await self._request("GET", f"/session/{self.session_id}/element/{element_id}/rect")
        return data.get("value", {})

    # ---- Context (Appium extension) ----

    async def get_contexts(self) -> list[str]:
        """GET /session/{sid}/appium/contexts → list[str] (NATIVE_APP, WEBVIEW_xxx, ...)."""
        data = await self._request("GET", f"/session/{self.session_id}/appium/contexts")
        return data.get("value", [])

    async def get_current_context(self) -> str:
        """GET /session/{sid}/appium/context → current context name."""
        data = await self._request("GET", f"/session/{self.session_id}/appium/context")
        return data.get("value", "")

    async def set_context(self, name: str) -> None:
        """POST /session/{sid}/appium/context body {"name": ...}."""
        await self._request("POST", f"/session/{self.session_id}/appium/context", json={"name": name})

    # ---- Execute script (mobile: commands) ----

    async def execute_script(self, script: str, args: dict[str, Any] | list[Any]) -> Any:
        """POST /session/{sid}/execute/sync body {"script": "...", "args": [...]}.

        Used for `mobile: scrollGesture` / `mobile: swipeGesture` / `mobile: scroll` / `mobile: swipe` etc.
        """
        args_list = args if isinstance(args, list) else [args]
        data = await self._request("POST", f"/session/{self.session_id}/execute/sync",
                                   json={"script": script, "args": args_list})
        return data.get("value")

    # ---- Screenshot / Orientation ----

    async def screenshot(self) -> bytes:
        """GET /session/{sid}/screenshot → base64-decoded bytes."""
        data = await self._request("GET", f"/session/{self.session_id}/screenshot")
        b64 = data.get("value", "")
        return base64.b64decode(b64)

    async def element_screenshot(self, element_id: str) -> bytes:
        """GET /session/{sid}/element/{eid}/screenshot → base64-decoded PNG bytes.

        Element-level screenshot (Appium 2.x extension). Useful for
        OCR / per-region visual assertions without cropping a full-page
        screenshot. Caller must already have a valid ``element_id`` from
        ``find_element`` / ``wait_for_element``.

        Args:
            element_id: W3C element id (element-6066-...).

        Returns:
            bytes: PNG image bytes of just the element's bounding rect.

        Raises:
            AppiumRestError: On non-200 response (e.g. stale element,
                session invalid).
        """
        data = await self._request(
            "GET",
            f"/session/{self.session_id}/element/{element_id}/screenshot",
        )
        b64 = data.get("value", "")
        return base64.b64decode(b64)

    async def page_source(self) -> str:
        """Get the UI hierarchy XML via /session/{sid}/source (W3C endpoint).

        Returns:
            str: XML string. Android UiAutomator2 returns <hierarchy>...</hierarchy>;
                 iOS XCUITest returns <AppiumAUT>...</AppiumAUT>.

        Raises:
            AppiumRestError: If transport fails, the session is invalid, or the
                response does not contain a non-empty, well-formed XML string.
        """
        endpoint = f"/session/{self.session_id}/source"
        data = await self._request("GET", endpoint)
        source = data.get("value") if isinstance(data, dict) else None
        if not isinstance(source, str) or not source.strip():
            raise AppiumRestError(
                200, "Expected a non-empty XML string in the Appium source response value",
                f"GET {endpoint}",
            )
        try:
            ET.fromstring(source)
        except ET.ParseError as exc:
            raise AppiumRestError(
                200, "Appium source response value is not well-formed XML",
                f"GET {endpoint}",
            ) from exc
        return source

    async def get_window_size(self) -> dict[str, int]:
        """Current window (screen) size in pixels → {"width": int, "height": int}.

        Appium 2 dropped the JSONWire ``/window/size`` route, so asking for it
        answers ``404 unknown command`` and every swipe/scroll failed before
        even touching the device. The W3C route is ``/window/rect`` (which also
        returns x/y); ``/window/size`` is kept as a fallback for older servers.

        Returns:
            dict: {"width": int, "height": int}，单位为像素。

        Raises:
            AppiumRestError: If session is invalid or server returns non-200.
        """
        endpoint = f"/session/{self.session_id}/window/rect"
        try:
            data = await self._request("GET", endpoint)
        except AppiumRestError as exc:
            if exc.status_code != 404:
                raise
            logger.debug("window/rect unavailable, falling back to window/size")
            endpoint = f"/session/{self.session_id}/window/size"
            data = await self._request("GET", endpoint)
        value = data.get("value", {})
        try:
            return {
                "width": int(value.get("width", 0)),
                "height": int(value.get("height", 0)),
            }
        except (TypeError, ValueError) as e:
            raise AppiumRestError(
                status_code=200,
                body=str(data),
                endpoint=f"{endpoint} (invalid payload)",
            ) from e

    async def get_orientation(self) -> str:
        data = await self._request("GET", f"/session/{self.session_id}/appium/device/orientation")
        return data.get("value", "PORTRAIT")

    async def set_orientation(self, orientation: str) -> None:
        await self._request("POST", f"/session/{self.session_id}/appium/device/orientation",
                            json={"orientation": orientation})

    # ---- Device keycode (Android-only) ----

    async def press_keycode(self, keycode: int, *, metastate: int = 0) -> None:
        """POST /session/{sid}/appium/device/press_keycode — press a device keycode.

        Android-only. Common keycodes:
          - 3  = HOME
          - 4  = BACK
          - 24/25 = VOLUME UP/DOWN
          - 27 = CAMERA
        Optional `metastate` for shifted/alt combinations (see Android
        KeyEvent meta_state flags).
        """
        payload: dict[str, Any] = {"keycode": keycode}
        if metastate:
            payload["metastate"] = metastate
        await self._request(
            "POST",
            f"/session/{self.session_id}/appium/device/press_keycode",
            json=payload,
        )

    # ---- Internal ----

    async def _request(self, method: str, path: str, *, json: Optional[dict] = None) -> dict:
        url = f"{self.base_url}{path}"
        try:
            resp = await self._http.request(method, url, json=json)
        except httpx.HTTPError as e:
            raise AppiumRestError(0, str(e), f"{method} {path}") from e
        if resp.status_code >= 400:
            if any(m in resp.text.lower() for m in _SESSION_LOST_MARKERS):
                raise AppiumSessionLost(
                    resp.status_code, resp.text, f"{method} {path}"
                )
            raise AppiumRestError(resp.status_code, resp.text, f"{method} {path}")
        # 204 No Content（DELETE 成功）
        if resp.status_code == 204 or not resp.text:
            return {}
        try:
            return resp.json()
        except ValueError:
            return {"value": resp.text}
