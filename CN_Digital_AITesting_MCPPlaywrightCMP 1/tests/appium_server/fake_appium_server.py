"""Fake Appium Server：纯标准库实现的 Appium W3C REST API 模拟器.

【设计目的】让 AppiumRestClient → AppiumManager → appium_executor → AppAdapter
全链路在无手机/模拟器的环境下走真实 HTTP 往返（localhost），从而覆盖 URL 拼接、
payload 字段名、W3C {"value": ...} 解包、非 200 → AppiumRestError 转换等只有
真实 socket 才能验证的路径。

【使用方式】
    server = FakeAppiumServer(session_failures=2, error_injections={"element": 404})
    server.start()
    try:
        # 把 server.base_url 传给 AppiumRestClient.create_session /
        # 或 monkeypatch.setenv("APPIUM_SERVER_URL", server.base_url)
        ...
    finally:
        server.stop()

【约束】仅依赖标准库（http.server + threading + json），不引入新依赖。
Endpoint responses follow the Appium W3C wire contract:
  * 常规 endpoint 统一返回 W3C 格式 {"value": ...}
  * GET /session/{sid}/source returns {"value": "<hierarchy>...</hierarchy>"}
  * find_element 的元素 id 放在 W3C key "element-6066-11e4-a52e-4f735466cecf" 下
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from typing import Any, Optional

# W3C 规范的 element id 键名（appium_rest_client.find_element 按此 key 解包）
W3C_ELEMENT_KEY = "element-6066-11e4-a52e-4f735466cecf"
FAKE_ELEMENT_ID = "ELEM-1"

FAKE_WINDOW_SIZE = {"width": 1080, "height": 1920}
FAKE_ELEMENT_RECT = {"x": 0, "y": 0, "width": 1080, "height": 120}

FAKE_PAGE_SOURCE = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<hierarchy rotation="0">'
    '<node index="0" text="" resource-id="com.example:id/root" '
    'class="android.widget.FrameLayout">'
    '<node index="1" text="fake text" resource-id="com.example:id/login" '
    'class="android.widget.Button"/>'
    "</node></hierarchy>"
)

# 1x1 透明 PNG 的 base64，供 GET .../screenshot 与元素截图返回
FAKE_PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
    "AAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)

# HTTP 状态码 → W3C 错误名（错误体统一 {"value": {"error", "message", "stacktrace"}}）
_W3C_ERROR_NAMES = {
    404: "no such element",
    500: "unknown error",
}


def _w3c_error(status: int, message: str) -> dict:
    """构造 W3C 错误响应体（appium_rest_client._request 把它原文放进 AppiumRestError.body）。"""
    return {
        "value": {
            "error": _W3C_ERROR_NAMES.get(status, "unknown error"),
            "message": message,
            "stacktrace": "",
        }
    }


class _FakeAppiumRequestHandler(BaseHTTPRequestHandler):
    """把 HTTP 请求转交给 FakeAppiumServer.route 并回写响应."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802（BaseHTTPRequestHandler 命名约定）
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        body = self._read_json_body()
        path = self.path.split("?", 1)[0]
        self.server.app.log_request(method, path, body)
        try:
            status, payload, content_type = self.server.app.route(method, path, body)
        except Exception as e:  # 防御：路由异常回 500，不让 handler 线程崩溃
            status = 500
            payload = _w3c_error(500, f"fake server internal error: {e}")
            content_type = "application/json"
        self._send(status, payload, content_type)

    def _read_json_body(self) -> Optional[Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return None
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            return {"_raw": raw.decode("utf-8", errors="replace")}

    def _send(self, status: int, payload: Any, content_type: str) -> None:
        if isinstance(payload, (dict, list)):
            data = json.dumps(payload).encode("utf-8")
        elif payload is None:
            data = b""
        else:
            data = str(payload).encode("utf-8")
        self.send_response(status)
        if data:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # 请求记录走 requests_log，不走 stderr
        pass


class _FakeAppiumHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], handler_class: type, app: "FakeAppiumServer"):
        super().__init__(address, handler_class)
        self.app = app


class FakeAppiumServer:
    """Appium W3C REST API 的本地模拟实例.

    Args:
        session_failures: POST /session 前 N 次返回 500（验证 _create_driver 重试）。
        error_injections: {path 子串: HTTP 状态码}；请求 path 含子串即返回该状态码
            的 W3C 错误体（如 {"element": 404} 使所有 element 相关请求 404）。
        alert_absent: 为 True 时 mobile: alert 脚本返回 HTTP 404 + "no such alert"
            错误体（模拟真实 Appium W3C 服务器无 alert 的行为）。

    Attributes:
        base_url: start() 后可用的服务地址，如 "http://127.0.0.1:54321"。
        requests_log: 所有请求记录 [{method, path, body}]，append 由锁保护。
        last_session_id: 最近一次成功创建的 sessionId。
    """

    def __init__(
        self,
        *,
        session_failures: int = 0,
        error_injections: Optional[dict[str, int]] = None,
        alert_absent: bool = False,
    ):
        self.session_failures = session_failures
        self.error_injections = dict(error_injections or {})
        self.alert_absent = alert_absent
        self.requests_log: list[dict] = []
        self.last_session_id: Optional[str] = None
        # 活跃 session 账本（设计文档 §9 fake 多实例方案）：GET /sessions 返回
        # {sid: alwaysMatch caps}，供 precheck 的 udid 占用探测测试使用。
        self.active_sessions: dict[str, dict] = {}

        self._lock = threading.Lock()
        self._session_attempts = 0
        self._sid_seq = count(1)
        self._httpd: Optional[_FakeAppiumHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.base_url = ""

    # ---- 生命周期 ----

    def start(self) -> str:
        """绑定 127.0.0.1 随机空闲端口并起后台线程，返回 base_url."""
        self._httpd = _FakeAppiumHTTPServer(("127.0.0.1", 0), _FakeAppiumRequestHandler, self)
        port = self._httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, daemon=True, name="fake-appium-server"
        )
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        """shutdown + server_close，幂等可重复调用."""
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    # ---- 请求记录 ----

    def log_request(self, method: str, path: str, body: Any) -> None:
        with self._lock:
            self.requests_log.append({"method": method, "path": path, "body": body})

    # ---- 路由 ----

    def route(self, method: str, path: str, body: Any) -> tuple[int, Any, str]:
        """返回 (http_status, payload, content_type)；payload 为 dict 时按 JSON 序列化."""
        # 1) 错误注入：path 子串命中即返回对应状态码（优先于一切正常路由）
        for key, status in self.error_injections.items():
            if key in path:
                return status, _w3c_error(status, f"injected {key!r} -> HTTP {status}"), "application/json"

        # 1.5) GET /status — 服务器探活（adapt-appium-to-harness Task 6：
        #      Appium 连接性预检 GET /status）。真实 Appium 返回
        #      {"value": {"ready", "message", "build"}} 同构负载。
        #      error_injections 仍优先（可注入 {"status": 500} 模拟探活失败）。
        if method == "GET" and path == "/status":
            return 200, {
                "value": {
                    "ready": True,
                    "message": "fake server is ready",
                    "build": {"version": "fake"},
                }
            }, "application/json"

        # 2) session 创建：session_failures 控制前 N 次 500
        if method == "POST" and path == "/session":
            return self._handle_create_session(body)

        # 2.5) GET /sessions — 活动 session 列表（Appium 2.x 形态
        #      {"value": [{"id", "capabilities"}, ...]}），供 precheck
        #      udid 占用探测（设计文档 §8.2b）与多实例测试使用。
        if method == "GET" and path == "/sessions":
            with self._lock:
                listing = [
                    {"id": sid, "capabilities": dict(caps)}
                    for sid, caps in self.active_sessions.items()
                ]
            return 200, {"value": listing}, "application/json"

        # 3) DELETE /session/{sid}
        if method == "DELETE" and re.fullmatch(r"/session/([^/]+)", path):
            with self._lock:
                self.active_sessions.pop(path.rsplit("/", 1)[-1], None)
            return 200, {"value": None}, "application/json"

        # 4) GET /session/{sid}/window/size
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/window/size", path):
            return 200, {"value": dict(FAKE_WINDOW_SIZE)}, "application/json"

        # 5) POST /session/{sid}/element（find）
        if method == "POST" and re.fullmatch(r"/session/([^/]+)/element", path):
            return 200, {"value": {W3C_ELEMENT_KEY: FAKE_ELEMENT_ID}}, "application/json"

        # 6) 元素交互：click / value(send_keys) / clear
        if method == "POST" and re.fullmatch(r"/session/([^/]+)/element/([^/]+)/(click|value|clear)", path):
            return 200, {"value": None}, "application/json"

        # 7) 元素读取：text / displayed / enabled / attribute / rect / screenshot
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/element/([^/]+)/text", path):
            return 200, {"value": "fake text"}, "application/json"
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/element/([^/]+)/(displayed|enabled)", path):
            return 200, {"value": True}, "application/json"
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/element/([^/]+)/attribute/([^/]+)", path):
            return 200, {"value": "attr-val"}, "application/json"
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/element/([^/]+)/rect", path):
            return 200, {"value": dict(FAKE_ELEMENT_RECT)}, "application/json"
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/element/([^/]+)/screenshot", path):
            return 200, {"value": FAKE_PNG_BASE64}, "application/json"

        # 8) POST /session/{sid}/execute/sync（mobile: 脚本分发）
        if method == "POST" and re.fullmatch(r"/session/([^/]+)/execute/sync", path):
            return self._handle_execute_sync(body)

        # 9) GET /session/{sid}/screenshot — 原始 base64 PNG
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/screenshot", path):
            return 200, {"value": FAKE_PNG_BASE64}, "application/json"

        # 9b) GET /session/{sid}/timeouts — 池复用前的存活探测
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/timeouts", path):
            return 200, {"value": {"implicit": 0, "pageLoad": 300000, "script": 30000}}, "application/json"

        # 10) GET /session/{sid}/source
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/source", path):
            return 200, {"value": FAKE_PAGE_SOURCE}, "application/json"

        # 11) 上下文：appium/contexts、appium/context
        if method == "GET" and re.fullmatch(r"/session/([^/]+)/appium/contexts", path):
            return 200, {"value": ["NATIVE_APP", "WEBVIEW_1"]}, "application/json"
        if re.fullmatch(r"/session/([^/]+)/appium/context", path):
            if method == "GET":
                return 200, {"value": "NATIVE_APP"}, "application/json"
            if method == "POST":
                return 200, {"value": None}, "application/json"

        # 12) 屏幕方向：appium/device/orientation（GET/POST）
        if re.fullmatch(r"/session/([^/]+)/appium/device/orientation", path):
            if method == "GET":
                return 200, {"value": "PORTRAIT"}, "application/json"
            if method == "POST":
                return 200, {"value": None}, "application/json"

        # 13) POST /session/{sid}/appium/device/press_keycode
        if method == "POST" and re.fullmatch(r"/session/([^/]+)/appium/device/press_keycode", path):
            return 200, {"value": None}, "application/json"

        # 14) 未注册路由
        return 404, {"value": {"error": "unknown command", "message": f"fake server has no route for {method} {path}", "stacktrace": ""}}, "application/json"

    # ---- 子处理 ----

    def _handle_create_session(self, body: Any) -> tuple[int, Any, str]:
        with self._lock:
            self._session_attempts += 1
            attempt = self._session_attempts
        if attempt <= self.session_failures:
            message = f"fake session failure {attempt}/{self.session_failures}"
            return 500, _w3c_error(500, message), "application/json"
        sid = f"fake-sess-{next(self._sid_seq)}"
        caps: Any = {}
        if isinstance(body, dict):
            caps = body.get("capabilities", {}).get("alwaysMatch", {})
        with self._lock:
            self.last_session_id = sid
            self.active_sessions[sid] = dict(caps)
        return 200, {"value": {"sessionId": sid, "capabilities": caps}}, "application/json"

    def _handle_execute_sync(self, body: Any) -> tuple[int, Any, str]:
        script = body.get("script", "") if isinstance(body, dict) else ""
        if script == "mobile: alert" and self.alert_absent:
            payload = {
                "value": {
                    "error": "no such alert",
                    "message": "No alert is present on page (fake alert_absent=True)",
                    "stacktrace": "",
                }
            }
            return 404, payload, "application/json"
        # queryAppState 固定返回 4（running in foreground），其余 mobile: 脚本返回 null
        value = 4 if script == "mobile: queryAppState" else None
        return 200, {"value": value}, "application/json"
