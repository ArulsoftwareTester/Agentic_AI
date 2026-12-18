# Appium 测试流程参考文档

## 1. 文档头

### 目的
本文档汇总分散在 7 个 Python 源文件中的 Appium 测试全链路方法清单、调用顺序、失败兜底路径与上下文切换流程，作为排查问题、编写测试用例、对接 CI/CD 的单一参考。读者无需先阅读其他 spec 即可独立使用本文档。Appium 执行链接入 `semantic_harness` 17-stage 用例生产流水线的分流点与新增模块见 §10。

### 适用范围
- **平台**：`platform == 1`（Android / UiAutomator2）与 `platform == 2`（iOS / XCUITest）
- **入口**：`platform > 0` 时由 `nl_tools_registry._execute_normal_path` 早返回分支接入
- **不覆盖**：`platform == 0` 的 Playwright Web 自动化路径（仍走 `ActionCodegen` + 项目执行器）
- **不覆盖**：Appium Server 本身的安装、驱动安装、设备准备 —— 见 [`docs/appium-setup.md`](./appium-setup.md)

### 依赖模块
| 模块文件 | 类/函数 | 职责 |
| --- | --- | --- |
| `src/appium_server/appium_rest_client.py` | `AppiumRestClient` / `AppiumRestError` | Appium Server REST 端点的 async httpx 客户端，不依赖 Appium-Python-Client |
| `src/appium_server/appium_manager.py` | `AppiumManager` / `get_appium_manager` | Appium session 池（缓存、并发信号量、idle cleanup） |
| `src/appium_server/appium_executor.py` | `execute_intent` + `_do_*` + 辅助函数 | 把 intent dict 路由到对应 `_do_*` 分支并结构化返回 |
| `src/appium_server/app_adapter.py` | `AppAdapter` | Native ↔ WebView 上下文切换 + step 级 hook |
| `src/appium_server/engine_self_healing_appium.py` | `AppiumSelfHealingEngine` | 元素定位规则链 fallback + LLM 兜底 |
| `src/appium_server/llm_locator.py` | `infer_selector_from_page_source` / `LLMLocatorError` | LLM 推断 selector（AzureOpenAI 三参数模式） |
| `src/appium_server/appium_intent_adapter.py` | `hint_to_appium_intent` / `AppiumIntentMappingError` | harness IntentHint → `execute_intent` 入参的唯一转换出口（spec adapt-appium-to-harness；见 §3.7 / §10.4） |
| `src/mcp_server/nl_tools_registry.py` | `_execute_normal_path` | MCP 工具入口，`platform > 0` 时短路到 Appium 路径 |
| `src/mcp_server/action_codegen.py` | `build_sample_code` | `platform > 0` 时主动抛 `NotImplementedError` 拒绝同步 codegen |

### 关键运行约束
- Appium session 通过 `AppiumRestClient`（async httpx）驱动，**不会阻塞事件循环**
- 运行在 Windows `ProactorEventLoop` 上，**禁止** 切到 `WindowsSelectorEventLoopPolicy`
- Appium Server 必须由外部托管，`AppiumManager.start()` 只调度 idle-cleanup 后台循环，**不**自行拉起 Appium 进程

---

## 2. 端到端调用链流程图

下图覆盖从 C# Orchestrator 触发到结果回传的完整链路。实线为 `platform > 0` 的 Appium 主路径，虚线为 `platform == 0` 的 Playwright 兜底路径（不在本文档范围）。

```mermaid
flowchart TD
    A["C# Orchestrator"] -->|HTTP MCP request| B["MCP HTTP Server"]
    B -->|tool call| C["nl_tools_registry._execute_normal_path"]
    C --> D{"platform 字段<br/>_platform = int(parsed.platform or 0)"}
    D -->|platform == 0| Z["ActionCodegen + Playwright exec<br/>(不在本文档范围)"]
    D -->|platform in 1,2<br/>早返回分支| E["await get_appium_manager()"]
    E -->|首次调用<br/>double-checked lock| F["AppiumManager.start()<br/>调度 _idle_cleanup_loop"]
    F --> G["AppiumManager.get_or_create_session<br/>(session_id, platform, capabilities)"]
    G --> H{"session_id 是否已缓存?"}
    H -->|cache hit| J["复用 AppiumRestClient 实例"]
    H -->|cache miss<br/>_semaphore 限流| I["AppiumManager._create_driver<br/>构造 caps + 调 create_session"]
    I -->|POST /session| K["AppiumRestClient.create_session"]
    K --> J
    J --> L["appium_execute_intent(client, parsed)<br/>= AppiumExecutor.execute_intent"]
    L --> M{"intent.action 分发"}
    M -->|tap| N1["_do_tap"]
    M -->|input| N2["_do_input"]
    M -->|scroll| N3["_do_scroll"]
    M -->|swipe| N4["_do_swipe"]
    M -->|find_element| N5["_do_find_element"]
    N1 --> O["_locate_with_self_healing<br/>(tap/input/find_element 共用)"]
    N2 --> O
    N5 --> O
    O -->|find_element 200| P1["AppiumRestClient.find_element"]
    O -->|404 / element not found| P2["AppiumSelfHealingEngine.try_locate<br/>(规则链 → LLM 兜底)"]
    N3 -->|platform=1| Q1["execute_script('mobile: scrollGesture')"]
    N3 -->|platform=2| Q2["execute_script('mobile: scroll')"]
    N4 -->|platform=1| Q3["execute_script('mobile: swipeGesture')"]
    N4 -->|platform=2| Q4["execute_script('mobile: swipe')"]
    N1 -->|click| R1["AppiumRestClient.click"]
    N2 -->|send_keys| R2["AppiumRestClient.send_keys"]
    N5 -->|is_displayed 校验| R3["AppiumRestClient.is_displayed"]
    P1 --> S["结构化 result dict"]
    P2 --> S
    Q1 --> S
    Q2 --> S
    Q3 --> S
    Q4 --> S
    R1 --> S
    R2 --> S
    R3 --> S
    S --> T["AppiumManager.release_session(session_id)<br/>(刷新 idle 时间戳，不立即销毁)"]
    T --> U["结果回传 MCP HTTP"]
    U --> A
```

### 调用链关键节点说明
1. **`_execute_normal_path` 早返回**（`nl_tools_registry.py:1126-1157`）：`_platform > 0` 时短路，不再进入 ActionCodegen / 项目执行器路径
2. **`get_appium_manager` 单例**（`appium_manager.py:227-242`）：double-checked locking 保证 `start()` 只调一次
3. **session 复用**：`get_or_create_session` 命中缓存时直接返回，`_idle_times[sid]` 刷新为 `time.monotonic()`
4. **结果回传**：`execute_intent` 返回 `{"success": bool, ...}`，`_execute_normal_path` 捕获 `AppiumRestError` 后包装为 `{"success": False, "error": "..."}`

---

## 3. 7 个模块的方法清单

> 下表方法签名严格对齐源码（含 `async` 关键字、参数名、类型注解、默认值）。`Optional` / `Any` / `List` 来自 `typing`。
> §3.1-3.6 为既有 Appium 执行链；§3.7 为 harness 接入层新增模块（spec adapt-appium-to-harness）。

### 3.1 `AppiumRestClient` + `AppiumRestError`
**文件**：`src/appium_server/appium_rest_client.py`

#### 异常
| 名称 | 签名 | 用途 |
| --- | --- | --- |
| `AppiumRestError` | `__init__(self, status_code: int, body: str, endpoint: str)` | REST 调用失败时抛出；实例字段 `status_code` / `body` / `endpoint` 全部暴露给调用方 |

#### 类常量
- `DEFAULT_TIMEOUT: float = 30.0`
- 构造函数：`__init__(self, base_url: str, session_id: str, http_client: httpx.AsyncClient)`

#### 公开 async 方法（共 24 个，与源码 `async def` 行数一致）
| # | 方法名 | 签名 | 用途 |
| --- | --- | --- | --- |
| 1 | `create_session` *(classmethod)* | `async def create_session(cls, base_url: str, capabilities: dict[str, Any], *, timeout: float = DEFAULT_TIMEOUT) -> "AppiumRestClient"` | `POST /session`，返回绑定 `session_id` 的新实例 |
| 2 | `delete_session` | `async def delete_session(self) -> None` | `DELETE /session/{sid}`，关闭内部 httpx client |
| 3 | `find_element` | `async def find_element(self, *, using: str, value: str) -> str` | `POST /session/{sid}/element`，返回 element_id |
| 4 | `find_elements` | `async def find_elements(self, *, using: str, value: str) -> list[str]` | `POST /session/{sid}/elements`，返回 element_id 列表 |
| 5 | `click` | `async def click(self, element_id: str) -> None` | `POST /session/{sid}/element/{eid}/click` |
| 6 | `send_keys` | `async def send_keys(self, element_id: str, text: str) -> None` | `POST /session/{sid}/element/{eid}/value`，body `{"text": text}` |
| 7 | `clear` | `async def clear(self, element_id: str) -> None` | `POST /session/{sid}/element/{eid}/clear` |
| 8 | `get_text` | `async def get_text(self, element_id: str) -> str` | `GET /session/{sid}/element/{eid}/text` |
| 9 | `is_displayed` | `async def is_displayed(self, element_id: str) -> bool` | `GET /session/{sid}/element/{eid}/displayed` |
| 10 | `is_enabled` | `async def is_enabled(self, element_id: str) -> bool` | `GET /session/{sid}/element/{eid}/enabled` |
| 11 | `attribute` | `async def attribute(self, element_id: str, name: str) -> Optional[str]` | `GET /session/{sid}/element/{eid}/attribute/{name}` |
| 12 | `get_rect` | `async def get_rect(self, element_id: str) -> dict[str, int]` | `GET /session/{sid}/element/{eid}/rect` |
| 13 | `get_contexts` | `async def get_contexts(self) -> list[str]` | `GET /session/{sid}/appium/contexts`，返回 `["NATIVE_APP", "WEBVIEW_*", ...]` |
| 14 | `get_current_context` | `async def get_current_context(self) -> str` | `GET /session/{sid}/appium/context` |
| 15 | `set_context` | `async def set_context(self, name: str) -> None` | `POST /session/{sid}/appium/context`，body `{"name": name}` |
| 16 | `execute_script` | `async def execute_script(self, script: str, args: dict[str, Any] | list[Any]) -> Any` | `POST /session/{sid}/execute/sync`，用于 `mobile: scrollGesture` / `mobile: swipeGesture` / `mobile: scroll` / `mobile: swipe` / `mobile: longClickGesture` / `mobile: dragGesture` / `mobile: deepLink` / `mobile: openDeepLink` / `mobile: alert` / `mobile: activateApp` / `mobile: terminateApp` / `mobile: queryAppState` 等 |
| 17 | `screenshot` | `async def screenshot(self) -> bytes` | `GET /session/{sid}/screenshot`，base64 解码为 bytes |
| 18 | `page_source` | `async def page_source(self) -> str` | `GET /session/{sid}/source`，返回 UI 层级 XML（Android `<hierarchy>` / iOS `<AppiumAUT>`） |
| 19 | `get_orientation` | `async def get_orientation(self) -> str` | `GET /session/{sid}/appium/device/orientation` |
| 20 | `set_orientation` | `async def set_orientation(self, orientation: str) -> None` | `POST /session/{sid}/appium/device/orientation` |
| 21 | `get_window_size` | `async def get_window_size(self) -> dict[str, int]` | `GET /session/{sid}/window/size`，返回 `{"width": int, "height": int}`；替代旧硬编码 `_DEFAULT_SCROLL_RECT` 1080×1920，保证 scroll/swipe 在不同分辨率设备上坐标对齐 |
| 22 | `press_keycode` | `async def press_keycode(self, keycode: int, *, metastate: int = 0) -> None` | `POST /session/{sid}/appium/device/press_keycode`（**Android only**），body `{"keycode": keycode, "metastate": metastate}`；常用 keycode：`4`=BACK, `3`=HOME |
| 23 | `wait_for_element` | `async def wait_for_element(self, *, using: str, value: str, timeout: float = 10.0, poll: float = 0.5) -> str` | 轮询调 `find_element`，仅 `AppiumRestError(status_code=404)` 重试（其他错误原样抛出）；超时抛 `AppiumRestError`；返回 element_id |
| 24 | `element_screenshot` | `async def element_screenshot(self, element_id: str) -> bytes` | `GET /session/{sid}/element/{eid}/screenshot`，base64 解码为 PNG bytes；用于 OCR/视觉验证场景 |

#### 私有 helper（非公开 API，仅列出便于排查）
- `async def _request(self, method: str, path: str, *, json: Optional[dict] = None) -> dict`：统一拼 URL、发请求、解析 JSON，4xx/5xx 抛 `AppiumRestError`，204 或空 body 返回 `{}`

> **注**：spec.md / tasks.md 早期字面写 "19 个 async 方法"，经 Task 1/2/5/6 扩展后实际枚举与源码均为 24 个；本文档对齐源码。

---

### 3.2 `AppiumManager` + `get_appium_manager`
**文件**：`src/appium_server/appium_manager.py`

#### 类常量 / 类属性
- `_started: bool = False` —— `get_appium_manager` 的启动守卫
- `_start_lock: asyncio.Lock | None = None` —— double-checked locking

#### 构造与字段
- `def __init__(self) -> None`：从 env 读取 `APPIUM_SERVER_URL` / `ANDROID_HOME` / `IOS_WDA_PORT` / `APPIUM_APPS_DIR`；初始化 `_sessions: dict[str, AppiumRestClient]` / `_idle_times: dict[str, float]` / `_semaphore = asyncio.Semaphore(APPIUM_MAX_SESSIONS)` / `_sessions_lock` / `_cleanup_task`

#### 公开 async 方法
| 方法名 | 签名 | 用途 |
| --- | --- | --- |
| `start` | `async def start(self) -> None` | 调度 `_idle_cleanup_loop` 后台任务；**不**启动 Appium server 进程 |
| `stop` | `async def stop(self) -> None` | 取消 cleanup task → `close_all()` |
| `get_or_create_session` | `async def get_or_create_session(self, session_id: str, platform: int, capabilities: dict[str, Any] | None = None) -> AppiumRestClient` | 命中缓存返回旧 driver；`platform == 0` 抛 `ValueError`；否则经 `_semaphore` 限流后 `_create_driver` |
| `release_session` | `async def release_session(self, session_id: str) -> None` | 刷新 idle 时间戳，**不**立即销毁 driver |
| `close_all` | `async def close_all(self) -> None` | 清空 pool 字典并对每个 driver 调 `delete_session()` |

#### 私有方法
- `async def _idle_cleanup_loop(self) -> None`：每 60s 扫一次，超过 `APPIUM_IDLE_TIMEOUT` 的 session 被 `delete_session()`
- `async def _create_driver(self, platform: int, capabilities: Optional[dict] = None) -> AppiumRestClient`：拼 caps（Android 加 `automationName=uiautomator2` + `app` 路径；iOS 加 `automationName=XCUITest` + `wdaPort` + `autoDismissAlerts: False`），调 `AppiumRestClient.create_session`；失败时执行 **3 次指数退避重试**（详见 §3.2 末"session 池失败重试"）

#### session 池失败重试（Task 8 落地）

`_create_driver` 失败时执行 **3 次指数退避重试**，避免设备冷启动抖动场景直接抛错：

- **退避公式**：`base * 2^attempt + random.uniform(-0.5, 0.5)`，`base=2s`，`attempt ∈ {0, 1, 2}`
- **退避序列示例**：第 1 次失败后等 ~2s、第 2 次失败后等 ~4s、第 3 次失败后等 ~8s
- **重试条件**：仅捕获 `AppiumRestError`；其他异常（如 `ValueError` / `TypeError` / caps 拼装错误）立即抛出，不重试
- **重试日志**：每次失败记 `warning`（含 attempt 次数 + 退避秒数 + 错误摘要），最终失败记 `error` 并抛 `AppiumRestError`
- **设计意图**：仅对 Appium Server 偶发网络/会话抖动重试，caps 错误等立即失败，避免无效重试

#### 模块级单例
- `appium_manager = AppiumManager()`：模块导入即实例化
- `async def get_appium_manager() -> AppiumManager`：lazy 启动器，double-checked locking 保证 `start()` 只调一次

---

### 3.3 `appium_executor` 模块函数
**文件**：`src/appium_server/appium_executor.py`

#### 模块级常量
- `_STRATEGY_TO_USING: dict` —— intent `strategy` → W3C `using` 字符串映射（`accessibility_id → "accessibility id"`，`class_name → "class name"`，`android_uiautomator → "-android uiautomator"`，`ios_predicate → "-ios predicate string"` 等）
- ~~`_DEFAULT_SCROLL_RECT: dict = {"left": 0, "top": 0, "width": 1080, "height": 1920}`~~ —— **已删除**（Task 1）；改由 `_do_scroll` / `_do_swipe` 调 `await client.get_window_size()` 动态构造 `{left:0, top:0, width, height}` payload

#### 辅助函数（模块级）
| 函数名 | 签名 | 用途 |
| --- | --- | --- |
| `_strategy_to_using` | `def _strategy_to_using(strategy: str) -> str` | 把 intent 的 `selector.strategy` 翻译为 W3C `using`；未命中默认 `"accessibility id"` |
| `_build_selector_payload` | `def _build_selector_payload(intent: dict) -> tuple[str, str]` | 从 `intent["selector"]` 取 `(using, value)`；缺省 `strategy="accessibility_id"` / `value=""` |
| `_locate_with_self_healing` | `async def _locate_with_self_healing(client: AppiumRestClient, intent: dict, using: str, value: str) -> tuple[str, bool]` | 先调 `client.find_element`；若 `AppiumRestError.status_code == 404` 或 body 含 `"element not found"`，则构造 `AppiumSelfHealingEngine` 调 `try_locate(value)`，返回 `(element_id, True)`；其他错误原样向上抛。若 `intent.get("wait")` 为正数，优先调 `try_locate_with_wait(value, using=..., timeout=...)` 走显式等待路径（Task 5） |
| `_capture_failure_artifacts` | `async def _capture_failure_artifacts(client: AppiumRestClient) -> dict` | **best-effort** 截图 + page_source 兜底（Task 7）：try `client.screenshot()` → base64；try `client.page_source()` → 截断前 5000 字符；任何异常吞掉，返回 `{}`。`execute_intent` 顶层 except 调用之写入 `result["failure_artifacts"]` |

#### 入口分发函数
| 函数名 | 签名 | 用途 |
| --- | --- | --- |
| `execute_intent` | `async def execute_intent(client: AppiumRestClient, intent: dict) -> dict` | 按 `intent["action"]` 分发到 `_do_*`；`AppiumRestError` 与未知异常均捕获并返回 `{"success": False, "error": ...}`；未知 action 返回 `{"success": False, "error": "unknown action: {action}"}`。**兜底 except 块**（Task 7）调 `_capture_failure_artifacts(client)` 写入 `result["failure_artifacts"] = {"screenshot_b64", "page_source"}`，便于事后复现 |

#### 12 个 `_do_*` 分支函数
| 函数名 | 签名 | 用途 |
| --- | --- | --- |
| `_do_tap` | `async def _do_tap(client: AppiumRestClient, intent: dict) -> dict` | 定位 + `client.click(element_id)` |
| `_do_input` | `async def _do_input(client: AppiumRestClient, intent: dict) -> dict` | 定位 + `client.send_keys(element_id, intent.get("text", ""))` |
| `_do_scroll` | `async def _do_scroll(client: AppiumRestClient, intent: dict) -> dict` | 先 `await client.get_window_size()` 拿到 `{width, height}` 动态构造 `{left:0, top:0, width, height}`；`platform==1` 调 `mobile: scrollGesture`（含 `percent=0.75`）；`platform==2` 调 `mobile: scroll`（仅 `direction`） |
| `_do_swipe` | `async def _do_swipe(client: AppiumRestClient, intent: dict) -> dict` | 先 `await client.get_window_size()` 动态构造 rect；`platform==1` 调 `mobile: swipeGesture`；`platform==2` 调 `mobile: swipe` |
| `_do_find_element` | `async def _do_find_element(client: AppiumRestClient, intent: dict) -> dict` | 定位 + `client.is_displayed(element_id)` 校验，未显示返回 `{"success": False, "element_id": eid, "error": "element not displayed"}`；定位失败时若 `intent.get("include_screenshot") == True` 调 `client.screenshot()` 写入 `result["screenshot_b64"]`（Task 6） |
| `_do_back` | `async def _do_back(client: AppiumRestClient, intent: dict) -> dict` | 调 `client.press_keycode(4)`（Android BACK 键，Task 2） |
| `_do_home` | `async def _do_home(client: AppiumRestClient, intent: dict) -> dict` | 调 `client.press_keycode(3)`（Android HOME 键，Task 2） |
| `_do_press_keycode` | `async def _do_press_keycode(client: AppiumRestClient, intent: dict) -> dict` | 透传 `intent["keycode"]` 调 `client.press_keycode(keycode, metastate=intent.get("metastate", 0))`（Task 2） |
| `_do_long_press` | `async def _do_long_press(client: AppiumRestClient, intent: dict) -> dict` | 调 `mobile: longClickGesture`（Task 4）：参数含 `selector` + `duration`（默认 1500ms） |
| `_do_drag` | `async def _do_drag(client: AppiumRestClient, intent: dict) -> dict` | 调 `mobile: dragGesture`（Task 4）：支持 `selector`（基于元素）或 `start_xy` + `end_xy`（基于坐标） |
| `_do_deep_link` | `async def _do_deep_link(client: AppiumRestClient, intent: dict) -> dict` | Android 调 `mobile: deepLink`（含 `url` + 可选 `package`）；iOS 调 `mobile: openDeepLink`（仅 `url`，Task 9） |
| `_do_scroll_to_element` | `async def _do_scroll_to_element(client: AppiumRestClient, intent: dict) -> dict` | **仅 Android** 调 `mobile: scroll` UiScrollable（Task 11）：`args={"strategy": "accessibility id", "selector": <value>}`；当 `status_code == 7`（no such element）返回 `{"success": False, "error": "..."}` 而非抛出 |

---

### 3.4 `AppAdapter`
**文件**：`src/appium_server/app_adapter.py`

#### 类常量
- `APP_PATTERNS: List[str] = []` —— 子类覆盖
- `DEFAULT_WEBVIEW_PATTERN = "WEBVIEW"`
- `NATIVE_CONTEXT = "NATIVE_APP"`

#### 构造与字段
- `def __init__(self, driver: AppiumRestClient, *, default_context: str = "NATIVE_APP") -> None`：保存 `_driver`、`_current_context`、`_previous_context: Optional[str] = None`

#### 公开 async 方法
| 方法名 | 签名 | 用途 |
| --- | --- | --- |
| `switch_context` | `async def switch_context(self, target: str) -> None` | 公共 API：`target` 为 `"NATIVE_APP"` / `"WEBVIEW"`（自动取首个 `WEBVIEW_*`）/ 具名 webview；非 NATIVE 时会 `.upper()` 归一化 |
| `get_current_context` | `async def get_current_context(self) -> str` | 返回 adapter 跟踪的当前 context（无 driver 往返） |
| `list_contexts` | `async def list_contexts(self) -> list[str]` | 委托 `driver.get_contexts()` |
| `pre_step_hook` | `async def pre_step_hook(self, step: dict[str, Any]) -> None` | 解析 `step["context"]`；缺省/`None` 幂等不切；保存 `self._previous_context` 后切换。**字段检测顺序**（Task 3 / Task 10）：`terminate_app` → `activate_app` → `accept_alert` → `dismiss_alert` → `context` |
| `post_step_hook` | `async def post_step_hook(self, step: dict[str, Any], result: Any) -> None` | 若 `step["keep_context"]` 为真则跳过；否则当 `_previous_context` 与当前不同时自动 revert |
| `handle_alert` | `async def handle_alert(self, action: str = "accept") -> bool` | **iOS 系统 alert 处理**（Task 3）：调 `mobile: alert` execute_script；`action` ∈ `{accept, dismiss}`；返回 `True` 表示 alert 存在且处理成功；`False` 表示无 alert。捕获 `AppiumRestError`：错误体含 `"no such alert"`（或 `status_code == 404` 且 body 含 `"alert"`）时判定为无 alert 返回 `False`，其余错误仍向上抛 |
| `activate_app` | `async def activate_app(self, bundle_id: str) -> bool` | 调 `mobile: activateApp`（Task 10）：把指定 App 拉到前台；返回 `True` 表示成功 |
| `terminate_app` | `async def terminate_app(self, bundle_id: str) -> bool` | 调 `mobile: terminateApp`（Task 10）：终止指定 App；返回 `True` 表示成功 |
| `query_app_state` | `async def query_app_state(self, bundle_id: str) -> int` | 调 `mobile: queryAppState`（Task 10）：返回 `0`=not installed / `1`=not running / `2`=running in background / `3`=running in foreground / `4`=data only |

#### 私有方法
- `async def _switch_context(self, target: str) -> None`：实际执行切换；`target` 必须先归一化（除 `NATIVE_APP` 外 upper-case）；当 `target == DEFAULT_WEBVIEW_PATTERN` 时自动从 `get_contexts()` 选首个以 `WEBVIEW` 开头的 context；找不到抛 `RuntimeError("No WEBVIEW context available...")`

---

### 3.5 `AppiumSelfHealingEngine`
**文件**：`src/appium_server/engine_self_healing_appium.py`

#### 类常量
- `DEFAULT_TIMEOUT: float = 10.0` —— 每个策略的 `asyncio.wait_for` 超时
- `ANDROID_FALLBACK: list[tuple[str, str]]` —— Android 规则链
  - `("accessibility id", "accessibility_id")`
  - `("xpath", "xpath")`
  - `("class name", "class_name")`
  - `("-android uiautomator", "uiautomator")`
- `IOS_FALLBACK: list[tuple[str, str]]` —— iOS 规则链
  - `("accessibility id", "accessibility_id")`
  - `("xpath", "xpath")`
  - `("class name", "class_name")`
  - `("-ios predicate string", "predicate_string")`

#### 构造与字段
- `def __init__(self, driver: AppiumRestClient, platform: int, *, intent: Optional[dict] = None, timeout: Optional[float] = None) -> None`

#### 公开 async 方法
| 方法名 | 签名 | 用途 |
| --- | --- | --- |
| `try_locate` | `async def try_locate(self, value: str, *, preferred_strategy: Optional[str] = None) -> tuple[Any, str]` | 优先尝试 `preferred_strategy`（经 `_reorder_chain` 调到链首）；遍历规则链，每个策略 `asyncio.wait_for(find_element, timeout)`；命中返回 `(element_id, strategy_name)`；规则链全失败 → 走 LLM 兜底（见 §5） |
| `try_locate_with_wait` | `async def try_locate_with_wait(self, value: str, *, using: str, timeout: float = 10.0) -> tuple[str, str]` | **显式等待路径**（Task 5）：包装 `client.wait_for_element(using=..., value=value, timeout=timeout)`；返回 `(element_id, "wait")`；超时抛 `AppiumRestError`。`_locate_with_self_healing` 在 `intent.wait` 为正数时优先调用之 |
| `heal_and_record` | `async def heal_and_record(self, step: dict[str, Any], value: str, *, preferred_strategy: Optional[str] = None) -> tuple[Any, str]` | 调 `try_locate` 后把 `strategy_name` 写到 `step["resolved_strategy"]` 供下次复用 |

#### 私有方法
- `def _reorder_chain(self, chain: list[tuple[str, str]], preferred: str) -> list[tuple[str, str]]`：把 `preferred`（case-insensitive）匹配项调到链首；未匹配则原序返回

> `__all__ = ["AppiumSelfHealingEngine"]`

---

### 3.6 `llm_locator` 模块
**文件**：`src/appium_server/llm_locator.py`

#### 异常
| 名称 | 签名 | 用途 |
| --- | --- | --- |
| `LLMLocatorError` | `class LLMLocatorError(Exception): pass` | LLM 调用失败、超时、返回非合法 JSON、缺 `using`/`value` 字段时抛出 |

#### 函数
| 函数名 | 签名 | 用途 |
| --- | --- | --- |
| `_build_prompt` | `def _build_prompt(intent: dict, page_source: str, platform: int) -> str` | 构造 LLM prompt：注入 `platform_name`、`intent_json`、截断到 50000 字符的 `xml_snippet`；要求严格 JSON 输出，枚举 7 个合法 `using` 取值 |
| `infer_selector_from_page_source` | `async def infer_selector_from_page_source(intent: dict, page_source: str, platform: int) -> dict` | 读 `OPENAI_API_BASE` / `OPENAI_API_KEY` / `OPENAI_API_VERSION`（缺 base/key 抛 `LLMLocatorError`）；延迟 import `openai.AsyncAzureOpenAI`；`asyncio.wait_for(chat.completions.create, 15.0)`；解析 JSON 并校验 `using` / `value`，`confidence` 缺省补 0.5 |

> 模型名硬编码为 `gpt-5.2`，`temperature=0`，`max_completion_tokens=4096`，`response_format={"type": "json_object"}`

---

### 3.7 `appium_intent_adapter` 模块（harness 接入层，spec adapt-appium-to-harness Task 5）
**文件**：`src/appium_server/appium_intent_adapter.py`

> 本模块是 harness IntentHint 与 `appium_executor.execute_intent` 入参之间的**唯一转换出口**。harness 侧产物的 action 词表（click/fill/navigate/verify 等 Web 动词）经由 `_ACTION_MAP` 一次性翻译为 12-action 链接受的移动动词；selector/方向/url 等字段经各 `_build_*` helper 提取并键对齐 `execute_intent` 入参契约（§4.1 / appium_executor.py L156-165）。两端映射表必须保持一致——本文件 docstring 即契约，C# 后端 Orchestrator 的执行端 intent 组装参考实现也指向本表（见 §10.6 与设计文档附录）。

#### 异常
| 名称 | 签名 | 用途 |
| --- | --- | --- |
| `AppiumIntentMappingError` | `class AppiumIntentMappingError(ValueError): pass` | 未知 action 词、selector 缺失、strategy 不在 `_STRATEGY_TO_USING` 白名单、`press_keycode` 无法推导 keycode 等情况抛出——**响亮失败，绝不静默跳过**（防 `execute_intent` 的 `unknown action` 兜底吞错） |

#### 模块级常量
- `STRATEGY_WHITELIST = frozenset(_STRATEGY_TO_USING)` —— 合法 strategy 集合，从 `appium_executor._STRATEGY_TO_USING` 直接导入（单一来源，防漂移）；`android_uiautomator` 保持小写（硬约束）
- `_ACTION_MAP: dict[str, str]` —— Web 动词 → 移动动词映射：`click`/`submit`→`tap`、`fill`/`clear`→`input`、`navigate`→`deep_link`、`verify`→`find_element`（弱断言，G11 决策 A）；`back`/`home`/`press_keycode`/`long_press`/`scroll`/`drag`/`deep_link`/`scroll_to_element` 直通
- `_SELECTOR_ACTIONS: tuple[str, ...]` —— 需要 `selector{strategy,value}` 字段的 action 集合（`tap`/`input`/`find_element`/`long_press` 等）
- `_DIRECTION_WORDS`、`_KEYCODE_RE` —— 方向词与 keycode 正则识别辅助

#### 辅助函数（模块级，私有）
| 函数名 | 签名 | 用途 |
| --- | --- | --- |
| `_hint_target` | `def _hint_target(hint: dict) -> dict` | 取 `hint["target"]` dict；缺失返回 `{}` |
| `_hint_label` | `def _hint_label(hint: dict) -> str` | 取 `target.label` 或根级 `label`，作 fallback 定位值 |
| `_build_selector` | `def _build_selector(hint: dict) -> dict[str, str]` | `target.value` 是 dict `{"strategy","value"}` 时直用（strategy 必须在 `STRATEGY_WHITELIST`，否则 raise）；否则降级 `{"strategy": "accessibility_id", "value": target.label}`；输出键与 `execute_intent` 入参契约一致 |
| `_input_text` | `def _input_text(hint: dict) -> str` | 从 `target.semantic_locator.text` 取输入文本；`clear` 动作调用方填 `""` |
| `_deep_link_url` | `def _deep_link_url(hint: dict) -> str` | 从 `target.semantic_locator.url` 取 deep link；缺失返回 `""` |
| `_scroll_direction` | `def _scroll_direction(hint: dict) -> str` | 推断 `up`/`down`/`left`/`right`，缺省 `down`；不产出 `percent` 字段（`percent=0.75` 由 `_do_scroll`/`_do_swipe` 内置——硬约束） |
| `_keycode` | `def _keycode(hint: dict) -> Optional[int]` | 从数值字段或动作+label 文本正则提取 keycode |
| `_map_drag` | `def _map_drag(hint: dict, intent: dict) -> None` | drag action 字段映射（`start`+`end` 或 `start_xy`+`end_xy`），写入 intent |

#### 入口函数
| 函数名 | 签名 | 用途 |
| --- | --- | --- |
| `hint_to_appium_intent` | `def hint_to_appium_intent(intent_hint: dict, *, platform_num: int = 1, package: str = "") -> Optional[dict]` | 单条 harness IntentHint → `execute_intent` 入参 dict。键集对齐 §4.1：`action`/`selector`/`text`/`direction`/`platform`/`url`/`package`/`label` + action 专属字段。`navigate` 步骤无 url 时返回 `None`（启动即达，调用方跳过该步）。未知 action / 非 dict / selector 缺失 / strategy 非白名单 / `press_keycode` 缺 keycode → 抛 `AppiumIntentMappingError`。`verify` 映射出的 intent 附加 `verify_downgraded: true`（执行端 result 沿用此标志，G11 弱断言语义）。被 dry_run（§10.4）与 C# 执行端参考实现共同消费 |

> **注**：本模块不改动 `intent_models.py` 的任何 `Literal` 或字段——Appium selector 全部装进既有 `Target.value: Optional[Any]`（intent_models.py L377）的 dict 形态，IntentHints DB envelope（5 字段）零变更（详见设计文档 §4 与 `tests/test_schema_sync.py`）。

---

## 4. intent action 与执行分支映射表

### 4.1 action → `_do_*` 分支
| `intent["action"]` | 分发函数 | 内部调用的 RestClient 方法 |
| --- | --- | --- |
| `"tap"` | `_do_tap` | `find_element` → `click` |
| `"input"` | `_do_input` | `find_element` → `send_keys` |
| `"scroll"` | `_do_scroll` | `get_window_size` → `execute_script`（Android: `mobile: scrollGesture`；iOS: `mobile: scroll`） |
| `"swipe"` | `_do_swipe` | `get_window_size` → `execute_script`（Android: `mobile: swipeGesture`；iOS: `mobile: swipe`） |
| `"find_element"` | `_do_find_element` | `find_element` → `is_displayed`（失败时按 `include_screenshot` 调 `screenshot`） |
| `"back"` | `_do_back` | `press_keycode(4)` |
| `"home"` | `_do_home` | `press_keycode(3)` |
| `"press_keycode"` | `_do_press_keycode` | `press_keycode(intent.keycode, metastate=...)` |
| `"long_press"` | `_do_long_press` | `execute_script("mobile: longClickGesture", {selector, duration})` |
| `"drag"` | `_do_drag` | `execute_script("mobile: dragGesture", {start, end} 或 {start_xy, end_xy})` |
| `"deep_link"` | `_do_deep_link` | `execute_script`（Android: `mobile: deepLink`；iOS: `mobile: openDeepLink`） |
| `"scroll_to_element"` | `_do_scroll_to_element` | `execute_script("mobile: scroll", {strategy, selector})`（仅 Android） |
| 其他 / 缺省 | `execute_intent` 内联 | 返回 `{"success": False, "error": "unknown action: {action}"}` |

### 4.2 每个 action 的必需 intent 字段
| action | `selector` (`{"strategy", "value"}`) | `text` | `direction` | `platform` | 其他必需字段 |
| --- | --- | --- | --- | --- | --- |
| `tap` | ✅ 必需 | — | — | ⚪ 可选（默认 1，供 self_healing 走 Android 链） | — |
| `input` | ✅ 必需 | ✅ 必需（缺省 `""`） | — | ⚪ 可选 | — |
| `scroll` | — | — | ✅ 必需（缺省 `"down"`） | ✅ 必需（1=Android 走 scrollGesture，2=iOS 走 scroll） | — |
| `swipe` | — | — | ✅ 必需（缺省 `"left"`） | ✅ 必需 | — |
| `find_element` | ✅ 必需 | — | — | ⚪ 可选 | ⚪ 可选：`include_screenshot`(bool)、`wait`(float) |
| `back` | — | — | — | ⚪ Android only | — |
| `home` | — | — | — | ⚪ Android only | — |
| `press_keycode` | — | — | — | ⚪ Android only | ✅ `keycode`(int)；可选 `metastate`(int) |
| `long_press` | ✅ 必需 | — | — | ⚪ 可选 | 可选 `duration`(int, 默认 1500ms) |
| `drag` | — | — | — | ⚪ 可选 | ✅ 必需 `start`+`end` 或 `start_xy`+`end_xy` |
| `deep_link` | — | — | — | ⚪ 可选 | ✅ `url`(str)；可选 `package`(str, Android) |
| `scroll_to_element` | ✅ 必需（取 `value` 作为 UiScrollable selector） | — | — | ✅ 必需 = 1 (Android only) | 可选 `label`(str) |

> - `selector` 缺省：`strategy` 默认 `"accessibility_id"`，`value` 默认 `""`
> - `direction` 取值：`up` / `down` / `left` / `right`
> - `platform` 取值：`0`=Web（不在本路径）/ `1`=Android / `2`=iOS

### 4.3 返回结构

`execute_intent` 与所有 `_do_*` 统一返回如下结构（字段为可选，按 action 不同而不同）：

```jsonc
{
  "success": true,            // bool，必填
  "element_id": "E1A2B3",     // str?，tap/input/find_element 命中时填
  "fallback": "self_healing", // str?，仅当走了 _locate_with_self_healing 的 fallback 路径才填
  "error": "...",             // str?，失败或元素未显示时填
  "screenshot_b64": "iVBOR...", // str?，find_element 失败且 intent.include_screenshot=true 时填（Task 6）
  "failure_artifacts": {       // dict?，execute_intent 顶层 except 兜底时填（Task 7）
    "screenshot_b64": "iVBOR...",  // str，全屏截图 base64
    "page_source": "<hierarchy>...</hierarchy>"  // str，截断前 5000 字符避免日志膨胀
  }
}
```

#### 各分支典型返回值
| 分支 | 成功返回 | 失败返回 |
| --- | --- | --- |
| `_do_tap` | `{"success": True, "element_id": eid}`（+ 可选 `"fallback": "self_healing"`） | 由 `execute_intent` 捕获 → `{"success": False, "error": "tap failed: {endpoint} {status} {body}", "failure_artifacts": {...}}` |
| `_do_input` | 同上 | 同上 |
| `_do_scroll` | `{"success": True}` | 同上（`scroll failed: ...`） |
| `_do_swipe` | `{"success": True}` | 同上（`swipe failed: ...`） |
| `_do_find_element` | `{"success": True, "element_id": eid}`（+ 可选 `fallback`） | 元素未显示：`{"success": False, "element_id": eid, "error": "element not displayed"}`；定位失败且 `include_screenshot=true`：`{"success": False, "error": "...", "screenshot_b64": "..."}` |
| `_do_back` / `_do_home` / `_do_press_keycode` | `{"success": True}` | 同上（`<action> failed: ...`） |
| `_do_long_press` / `_do_drag` | `{"success": True}` | 同上 |
| `_do_deep_link` | `{"success": True}` | 同上 |
| `_do_scroll_to_element` | `{"success": True}` | 无元素：`{"success": False, "error": "scroll_to_element failed: no such element"}`（status_code=7） |
| `execute_intent` 顶层兜底 | — | `{"success": False, "error": "{action} unexpected: {e}", "failure_artifacts": {"screenshot_b64": "...", "page_source": "..."}}`（兜底 `_capture_failure_artifacts` best-effort 写入，截图/page_source 任一失败不影响其余） |

> **失败兜底路径**（Task 7）：`execute_intent` 顶层 except 块调 `_capture_failure_artifacts(client)` 写入 `result["failure_artifacts"]`，调用方拿到 result 即可获取现场截图与 page_source 用于事后复现。`page_source` 截断 5000 字符避免日志膨胀。

---

## 5. 元素定位策略链与 LLM 兜底路径

### 5.1 触发入口
- **`_do_tap` / `_do_input` / `_do_find_element`** 共用 `_locate_with_self_healing(client, intent, using, value)`
- 第一次 `find_element(using, value)` 成功 → 直接返回 `(element_id, False)`
- 抛 `AppiumRestError` 且满足下列任一条件时进入 self-healing：
  - `status_code == 404`
  - `body`（lowercase）含 `"element not found"`
- 其他错误（如 session 失效）**原样向上抛**，由 `execute_intent` 顶层 except 兜底

### 5.2 Android fallback 链（`platform == 1`）
按 `AppiumSelfHealingEngine.ANDROID_FALLBACK` 顺序遍历，每个策略 `asyncio.wait_for(find_element, 10.0)`：

1. `accessibility id` （canonical name: `accessibility_id`）
2. `xpath` （`xpath`）
3. `class name` （`class_name`）
4. `-android uiautomator` （`uiautomator`）

### 5.3 iOS fallback 链（`platform == 2`）
按 `AppiumSelfHealingEngine.IOS_FALLBACK`：

1. `accessibility id` （`accessibility_id`）
2. `xpath` （`xpath`）
3. `class name` （`class_name`）
4. `-ios predicate string` （`predicate_string`）

### 5.4 `preferred_strategy` 重排
- 若 `try_locate(value, preferred_strategy=...)` 传入先前记录的 `resolved_strategy`，`_reorder_chain` 会把对应项调到链首；不匹配则原序

### 5.5 LLM 兜底触发条件
规则链全部失败（每个策略要么超时要么抛异常）后：

1. 调 `self._driver.page_source()` 抓取 UI 层级 XML
2. 调 `infer_selector_from_page_source(intent=self._intent, page_source=xml, platform=self._platform)`
3. 用 LLM 返回的 `(using, value)` 再调一次 `self._driver.find_element(using, value)`
4. 命中后写 `self._step["resolved_strategy"] = {"using": using, "value": value}`（仅当 `self._step` 存在且是 dict）
5. 返回 `(element_id, "llm")`

### 5.6 LLM 返回 schema
```json
{
  "using": "accessibility id" | "xpath" | "class name" | "id"
        | "-android uiautomator" | "-ios predicate string" | "name",
  "value": "<locator expression>",
  "confidence": 0.0   // float [0,1]，缺省由 infer_selector 补 0.5
}
```

### 5.7 异常传递规则
- LLM 调用抛 `LLMLocatorError` 时：
  - 日志 warning 记录失败原因
  - **不吞**：若规则链留下了 `last_exc`，**重新抛 `last_exc`**（即规则链最后一项的异常）
  - 若 `last_exc is None`（理论上不会发生，因为进入 LLM 分支必先失败），则抛 `RuntimeError("Self-healing exhausted all strategies; LLM fallback failed: ...")` from `e`
- 即调用方看到的最终异常类型永远是规则链最后一项的异常类型，而不是 `LLMLocatorError`

---

## 6. Native ↔ WebView 上下文切换流程

### 6.1 入口：`pre_step_hook(step)`
- 解析 `step.get("context")`
- **取值**：
  - `None` / 缺省：幂等，不切换，保留当前 context
  - `"NATIVE_APP"` / `"native"`：切到 `NATIVE_APP`
  - `"WEBVIEW"` / `"webview"`：切到首个可用 `WEBVIEW_*`
  - 具名 webview，如 `"WEBVIEW_com.example.app"`：切到指定 context
- 若 `target.upper()` 已等于 `_current_context`，跳过
- 否则保存 `self._previous_context = self._current_context` 后调 `_switch_context(target)`

### 6.2 `_switch_context` 自动选首个 `WEBVIEW_*` 策略
- `target == "NATIVE_APP"`：直接 `set_context("NATIVE_APP")`，更新 `_current_context`
- `target == "WEBVIEW"`（pattern）：
  1. 调 `driver.get_contexts()` 获取全部 context 列表
  2. 用 `next((c for c in contexts if c.startswith("WEBVIEW")), None)` 取首个
  3. 找不到抛 `RuntimeError("No WEBVIEW context available. Current contexts: ...")`
  4. 找到则把 `target` 替换为具体名（如 `WEBVIEW_com.example.app`）
- 具名：直接 `driver.set_context(target)`，更新 `_current_context`

### 6.3 `post_step_hook(step, result)` auto-revert 规则
- 若 `step.get("keep_context")` 为真 → **跳过 revert**（保留当前 context 给后续 step 复用）
- 否则：当 `_previous_context` 非空且 `_current_context != _previous_context` 时，调 `_switch_context(_previous_context)` 切回原 context，并清空 `_previous_context`

### 6.4 典型场景示例
| step 序号 | `step.context` | `step.keep_context` | 行为 |
| --- | --- | --- | --- |
| 1 | `"WEBVIEW"` | false | 切到首个 `WEBVIEW_*`；记 `_previous_context = "NATIVE_APP"` |
| 2 | 缺省 | false | 不切；post_step 切回 `NATIVE_APP` |
| 3 | `"WEBVIEW"` | true | 切到 `WEBVIEW_*`；post_step 跳过 revert |
| 4 | 缺省 | false | 不切；post_step 检测到 `_previous_context` 还在 → revert 回 `NATIVE_APP` |

---

## iOS Alert 处理

AppiumManager 在 iOS capabilities 中默认 `autoDismissAlerts: False`，保留显式控制权。
测试用例可通过 step 字段触发 alert 处理：

- `step["accept_alert"] = True` → pre_step_hook 自动接受当前 alert
- `step["dismiss_alert"] = True` → pre_step_hook 自动拒绝当前 alert

> 两个字段都不为真则不调用 `handle_alert`；同时设置时按 `accept` → `dismiss` 顺序执行（第二次调用因无 alert 会返回 `False`）。

### AppAdapter.handle_alert

签名：`async def handle_alert(self, action: str = "accept") -> bool`
- `action`：`"accept"` 或 `"dismiss"`
- 返回 `True` 表示 alert 存在且处理成功；`False` 表示无 alert
- 内部调 `mobile: alert` execute_script

#### 实现要点

- 调用 `self._driver.execute_script("mobile: alert", {"action": action})`，对应 `POST /session/{sid}/execute/sync`，body `{"script": "mobile: alert", "args": [{"action": action}]}`
- 捕获 `AppiumRestError`：当错误体含 `"no such alert"`（或 `status_code == 404` 且 body 含 `"alert"`）时返回 `False`，表示当前无 alert；其余错误仍向上抛
- 不修改 `AppiumRestClient`（直接复用现有 `execute_script` 方法）

#### iOS caps 配置（`AppiumManager._create_driver`）

iOS 分支 capabilities 默认包含：

```python
caps["automationName"] = "XCUITest"
caps["wdaPort"] = int(os.getenv("IOS_WDA_PORT", "8100"))
caps["autoDismissAlerts"] = False
```

`autoDismissAlerts: False`（JSON bool）显式禁用 Appium 自动 dismiss，让 `pre_step_hook` 通过 `accept_alert` / `dismiss_alert` 字段显式控制 alert 命运，便于在用例层断言 alert 出现时机。

### pre_step_hook 字段检测顺序

`pre_step_hook` 在 context 切换之后依次检测：

1. `step.get("accept_alert")` 真值 → `await self.handle_alert("accept")`
2. `step.get("dismiss_alert")` 真值 → `await self.handle_alert("dismiss")`

两者均缺省/假值时不调，幂等。

---

## App 切换

`AppAdapter` 提供 3 个 App 切换方法（Task 10），通过 `mobile: activateApp` / `mobile: terminateApp` / `mobile: queryAppState` 实现，用于跨 App 测试场景（如调起相机 → 回到主 App）。

测试用例可通过 step 字段触发：

- `step["activate_app"] = "com.example.app"` → `pre_step_hook` 自动激活 App（拉到前台）
- `step["terminate_app"] = "com.example.app"` → `pre_step_hook` 自动终止 App

### pre_step_hook 字段检测顺序（含 App 切换 + alert）

完整顺序（Task 10 落地后）：

1. `step.get("terminate_app")` 真值 → `await self.terminate_app(bundle_id)`（先终止旧 App）
2. `step.get("activate_app")` 真值 → `await self.activate_app(bundle_id)`（再激活新 App）
3. `step.get("accept_alert")` 真值 → `await self.handle_alert("accept")`
4. `step.get("dismiss_alert")` 真值 → `await self.handle_alert("dismiss")`
5. `step.get("context")` → context 切换

> 顺序设计意图：先 terminate 再 activate 确保 App 是新状态；alert 处理在 context 切换之前，避免 alert 阻挡 context 切换。

### AppAdapter.activate_app / terminate_app / query_app_state

签名：

```python
async def activate_app(self, bundle_id: str) -> bool
async def terminate_app(self, bundle_id: str) -> bool
async def query_app_state(self, bundle_id: str) -> int
```

#### 实现要点

- `activate_app`：调 `self._driver.execute_script("mobile: activateApp", {"bundleId": bundle_id})`，返回 `True` 表示成功
- `terminate_app`：调 `self._driver.execute_script("mobile: terminateApp", {"bundleId": bundle_id})`，返回 `True` 表示成功
- `query_app_state`：调 `self._driver.execute_script("mobile: queryAppState", {"bundleId": bundle_id})`，返回 int 状态码：
  - `0` = not installed
  - `1` = not running
  - `2` = running in background
  - `3` = running in foreground
  - `4` = data only（仅 iOS，应用刚被 launched 但未完成切换）
- 不修改 `AppiumRestClient`（直接复用现有 `execute_script` 方法）
- 跨平台：Android / iOS 均支持这 3 个 endpoint

---

## 7. 环境变量与异常清单

### 7.1 Appium 相关环境变量（6 个）
| 变量名 | 读取位置 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `APPIUM_SERVER_URL` | `AppiumManager.__init__` / `_create_driver` | `http://localhost:4723` | Appium Server REST 根 URL |
| `ANDROID_HOME` | `AppiumManager.__init__` | — | Android SDK 路径（仅读，供 caps/驱动校验） |
| `IOS_WDA_PORT` | `AppiumManager.__init__` / `_create_driver` | `8100` | iOS WDA 端口，写入 caps 的 `wdaPort` |
| `APPIUM_APPS_DIR` | `AppiumManager.__init__` / `_create_driver` | `.` | app 包目录；Android caps 的 `app` = `<dir>/android-debug.apk` |
| `APPIUM_MAX_SESSIONS` | `AppiumManager.__init__` | `4` | 并发 session 信号量；解析失败或 ≤0 时回退 4 |
| `APPIUM_IDLE_TIMEOUT` | `_idle_cleanup_loop` | `600`（秒） | idle session 被 cleanup 的阈值，每 60s 扫一次 |

> **注**（spec adapt-appium-to-harness）：harness 17-stage 接入新增的 `FAKE_APPIUM_URL` / `APPIUM_PRECHECK_SESSION_SMOKE` 两个变量由 `semantic_harness` 侧模块读取（非 `AppiumManager`），清单与 server 解析优先级见 §10.5。

### 7.2 LLM 相关环境变量（3 个）
| 变量名 | 读取位置 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `OPENAI_API_BASE` | `infer_selector_from_page_source` | — | AzureOpenAI `azure_endpoint`；缺则抛 `LLMLocatorError` |
| `OPENAI_API_KEY` | `infer_selector_from_page_source` | — | AzureOpenAI `api_key`；缺则抛 `LLMLocatorError` |
| `OPENAI_API_VERSION` | `infer_selector_from_page_source` | `2024-10-21` | AzureOpenAI `api_version` |

> `openai` 包通过延迟 import 引入（`from openai import AsyncAzureOpenAI`）；缺失时抛 `LLMLocatorError("openai package not installed: ...")`

### 7.3 异常类型清单
| 异常类 | 抛出位置 | 触发条件 | 调用方处理 |
| --- | --- | --- | --- |
| `AppiumRestError` | `AppiumRestClient._request` / `create_session` / `find_element` / `page_source` 等 | HTTP 4xx/5xx、httpx 异常、响应缺 element id | `_locate_with_self_healing` 对 404/"element not found" 走 self-healing；`execute_intent` 顶层捕获并包装成 `{"success": False, "error": "..."}`；`_execute_normal_path` 再兜底捕获 |
| `LLMLocatorError` | `infer_selector_from_page_source` | 缺 env、`openai` 包未装、调用超时 15s、响应非 JSON、缺 `using`/`value` | `AppiumSelfHealingEngine.try_locate` 捕获后重新抛规则链最后一项异常（不外泄 `LLMLocatorError`） |
| `NotImplementedError` | `action_codegen.build_sample_code` | `intent.platform > 0` 时主动抛出，提示走 `appium_executor.execute_intent` 异步路径，**不**走同步 codegen | 由调用方决定（提示性异常，实际生产路径已通过 `_execute_normal_path` 的早返回避开 codegen） |
| `ValueError` | `AppiumManager.get_or_create_session` | `platform == 0` 时拒绝（应走 PlaywrightManager） | 调用方应保证 `platform ∈ {1, 2}` 才进入 Appium 路径 |
| `RuntimeError` | `AppiumSelfHealingEngine.try_locate` / `AppAdapter._switch_context` | 规则链 + LLM 全失败且无 `last_exc`；或无可用 `WEBVIEW_*` context | 上层兜底捕获 |

---

## 8. 扩展指引：新增 intent action

参考 spec 的 "编写新 intent" 场景，新增 action（如 `long_press` / `drag`）需三步：

1. **`AppiumExecutor.execute_intent` 的 dispatch 中新增分支**：在 `if action == "tap"` 链尾追加 `elif action == "long_press": return await _do_long_press(client, intent)`
2. **实现 `_do_long_press(client, intent) -> dict`**：返回结构须遵循 §4.3（`{"success", "element_id?", "fallback?", "error?"}`）；若需定位元素，复用 `_locate_with_self_healing` 以获得 self-healing 能力
3. **`AppiumRestClient` 补充对应 REST endpoint**：若 Appium 原生 endpoint 不够（如 long press 需 `mobile: longClickGesture`），通过 `execute_script(script, args)` 调用 `mobile: *` 命令；新增独立方法时仿照 `click` / `send_keys` 的 `async def` 签名风格

> 同步更新本文档 §3.3 表格、§4.1 映射表、§4.2 字段需求表，并跑一遍 grep 自检（§9）

---

## 9. 自检结果（grep 命中）

本文档方法名清单与源码 `async def` / `def` 行一一对照，自检通过的方法数：
- `AppiumRestClient`：24 个 async 公开方法 + `_request` 私有 + `AppiumRestError` ✓（含 Task 1/2/5/6 新增 4 个：`get_window_size` / `press_keycode` / `wait_for_element` / `element_screenshot`）
- `AppiumManager`：5 个公开 async 方法 + `_idle_cleanup_loop` / `_create_driver` 私有 + `get_appium_manager` 单例 ✓（含 Task 8 退避重试 + Task 3 iOS autoDismissAlerts caps）
- `appium_executor`：`execute_intent` + 12 个 `_do_*` + 4 个辅助（含 Task 7 `_capture_failure_artifacts`）✓（含 Task 2/4/9/11 新增 7 个 `_do_*`）
- `AppAdapter`：9 个公开 async 方法 + `_switch_context` 私有 ✓（含 Task 3 `handle_alert` + Task 10 `activate_app` / `terminate_app` / `query_app_state`）
- `AppiumSelfHealingEngine`：3 个公开 async 方法 + `_reorder_chain` 私有 + 2 个 fallback 常量 ✓（含 Task 5 `try_locate_with_wait`）
- `llm_locator`：`infer_selector_from_page_source` + `_build_prompt` + `LLMLocatorError` ✓
- `appium_intent_adapter`（§3.7，spec adapt-appium-to-harness Task 5 新增）：`hint_to_appium_intent` 1 个公开函数 + `AppiumIntentMappingError` 异常 + 8 个私有 helper（`_hint_target` / `_hint_label` / `_build_selector` / `_input_text` / `_deep_link_url` / `_scroll_direction` / `_keycode` / `_map_drag`）+ 4 组模块常量 ✓
- MCP 路由：`_execute_normal_path` + `get_appium_manager` + `appium_execute_intent`（`execute_intent` 别名）+ `build_sample_code` 抛 `NotImplementedError` ✓

共 **49 个公开方法 / 函数名** 在源码中 grep 命中（详见 §3 方法清单，附录表为部分典型对照；含 harness 接入层新增的 `hint_to_appium_intent`）。

---

## 10. harness 17-stage 流水线接入（spec adapt-appium-to-harness）

> 本章节描述 §1-§9 的 Appium 执行链如何接入 `scripts/semantic_harness/` 的 17-stage 用例生产流水线（Phase 1 发现 → Phase 2 理解 → Phase 3 生成与执行）。设计与差距依据：[`docs/harness-17-stage-mechanism-notes.md`](./harness-17-stage-mechanism-notes.md)（G1-G12 差距清单）、[`docs/appium-harness-adaptation-design.md`](./appium-harness-adaptation-design.md)（决策 1-8）。Python 仓库侧零 C# 改动；C# 侧待对齐事项见 §10.6。

### 10.1 platform 标记载体与分流判定（零 DB 加列）

platform 标记采用三层载体，全部**无 schema / DB 列变更**：

| 载体 | 位置 | 说明 |
| --- | --- | --- |
| `ProjectConfig.platform` | `scripts/semantic_harness/_00_config/project_config.py:52` | 项目级源头，取值 `"web"`（默认）/ `"app"`；项目级 stage 用 `_is_app_project(config)`（`run_pipeline.py:1240`）判定 |
| `case["platform"]` | case_generator 生成时盖章（`case_generator_v2.py` `save_cases(..., platform=config.platform)`） | case 级；app case 可附带可选覆盖块 `case["appium"] = {"platform_num", "capabilities", ...}`（dry_run/precheck/census 逐 case 合并） |
| `StartUrl` 列 `app://` 前缀 | `case_importer._absolute_start_url` 对 app case 早退、**原样落库**（不做 urljoin） | 唯一落库通道；C# AutoJob 按前缀路由（§10.6）；legacy/regen case dict 丢失 `platform` 字段时由此兜底识别 |

**分流判定函数**（均带回退：字段异常/缺省 → `"web"`，走原路径，Web 流水线逐行不变）：
- 项目级 stage（census / standardize 全量 / semantic_finalize 等）：`_is_app_project(config)`
- case 级 stage（validation / precheck / import / auto_execute / classifier）：`is_app_case(case)`（`case_importer.py:569`）——别名统一走 `project_config.resolve_platform_value`（unified platform alias contract）：`"app"/"android"/"mobile"/"ios"` 均 app 渠道、显式 `"web"` 短路 False、空/未知值按 `start_url` 的 `app://` 前缀兜底；与 C# `TestPlatformHelper.ResolveFromEntity`（"ios"→2、"app"/"android"/"mobile"→1、"web"→0、未知落出→`app://`）同构，跨仓契约锁 `TestPlatformHelperContractTests` 防漂移

### 10.2 17-stage 支持状态总表

> 状态图例：✅ = 有显式 App 分支（分流支持）；⚠️ = 机制复用但有降级/前提（部分）；❌ = 本期显式不支持（设计文档 C 决策）。依据列的 G 编号对齐设计文档 §2 的 G1-G12 决策表，"决策 N" 对齐其 §1 的 8 项设计决策。

| # | Stage | 状态 | Appium 分支行为（依据） |
| --- | --- | --- | --- |
| 0 | prerun_check | ⚠️ | 环境检查单不含 Appium server / 设备就绪项；App 可用性由 Stage 7.5 连接性预检兜底。mobile 登录/账号/环境建模本期不支持（G12-C） |
| 1 | source_probe | ❌ | G8-C：`config.platform=="app"` 早退，产出最小骨架 + WARNING——mobile 无 React/tsx 源码可扫 |
| 1.5 | entity_classification | ⚠️ | 平台无关机制复用；输入由 mobile_pages.json / business_flows 承担（决策 1） |
| 1.6 | cq_quality_assurance | ⚠️ | CQ 语义平台无关；executable_rate 判定仍基于 Web 操作词表 |
| 2 | runtime_census | ✅ | G8-B：`_run_runtime_census` 头部 `_is_app_project` 分流 → `run_appium_census`（page_source 控件普查，Playwright 依赖不在 App 分支加载）；产物 `runtime_dom_inventory.json` + `test_points.json` 与 Web 同构 + `execution_engine:"appium"` 标注 |
| 2.5 | ontology_audit | ⚠️ | mobile census 空清单 → 沿用既有"空清单告警跳过"路径，无需改动 |
| 3 | semantic_builder | ⚠️ | 机制复用；label 语义来自 census page_source（`resource-id`/`text`/`content-desc`） |
| 4 | semantic_finalize | ✅ | G9-B：`finalizer.finalize(..., require_template=False)` 放行 BLOCKING 模板门，manifest 标注无模板；连带 Stage 6.7 / executor_extender 对 App 工程 skip |
| 5 | case_generator | ✅ | G4-B（决策 2）：case 盖章 `case["platform"]` + 可选 `case["appium"]` 覆盖块 |
| 5.5 | scenario_coverage_check | ⚠️ | G11 生成侧规避：App 用例跳过 verify 类补洞（强断言引擎为 C 项遗留） |
| 6 | validation | ✅ | G7-B（决策 7）：`is_app_case` 分组 → app cases 走 `mobile_dry_run_cases`（12-action 链冒烟）；dry_run_audit / convergence_audit 对 app cases 非阻塞降级（Check 2/10/13 的 Web 数据前提不成立） |
| 6.5 | whole_case_validation | ⚠️ | 纯静态校验机制复用；helper_manifest / DNA 注册表为 Web 资产 |
| 6.7 | capabilitygap_processing | ⚠️ | App 工程 skip（无 `page_template.py.tpl` 可扩展；gap 只记录报告） |
| 7 | import_postprocess | ✅ | G5-A + 决策 2：`app://` StartUrl 原样落库；无 Step-1 Web 项目切换步；executor_extender 跳过；IntentHints DB envelope 5 字段零变更（`Target.value` 内嵌 `{"strategy","value"}` dict 经 C# JObject passthrough） |
| 7.5 | precheck | ✅ | G6-B（决策 4）：app cases 走 `AppiumConnectivityPrecheck` 连接性预检（`/status` 探活 + 可选 session 冒烟），verdict 折回同一 `precheck_results.json` |
| 8 | standardize | ✅ | 决策 3：`platform` 参数切换加载 Mobile prompt 变体（移动动作白名单 + Appium locator 约定）；变体缺失响亮失败，不回退 Web prompt |
| 9 | resolver | ✅ | G3-B：app cases 不查 Web 菜单目录——导航型 hint 注入 `app://` 锚点（deep link 或 `app://main`），非导航 hint 原样返回；Web 默认行为字节不变 |
| 12 | auto_execute | ✅ | 决策 5：入队 payload `{ProjectId, EnvironmentId, TestCaseIds[, SuiteId]}` 不变；`auto_execute_report.json` 增加 `platform_breakdown`（app/web 入队分桶）；C# 侧路由待对齐（§10.6） |

### 10.3 五处分流点说明

统一约定：项目级 stage 用 `_is_app_project(config)`，case 级 stage 用 `is_app_case(case)`。除 census 外，App 分支失败均为**非阻塞**（对齐 Web stage 语义），由 import 落库标记而非 StageError 中止管线。

1. **census（Stage 2）** — 分流条件：`_is_app_project(config)`。App 分支：`run_appium_census` 逐页面清单项 deep_link（best-effort）→ `page_source` dump → XML 解析（`resource-id` 降级 `text`/`content-desc`），产出同构产物。页面清单来自 `notes/<project>/harness/mobile_pages.json`。**失败语义与 Web 不同**：页面清单缺失 / server 不可达 / 解析失败为 LOUD（`AppiumCensusError` → StageError），因为 census 是 App 工程语义输入的唯一源头。
2. **standardize（Stage 8）+ resolver（Stage 9）** — 分流条件：`config.platform`（全量）/ `case["platform"]`（增量）。App 分支：`batch_standardizer._load_raw_standardize_prompt(platform)`（`batch_standardizer.py:936`）加载 `config/prompts/01-StandardizeTestSteps-Mobile-System.txt`（文件缺失抛 `RuntimeError`，绝不静默回退 Web prompt——词表错乱必须响亮失败）；resolver `resolve_intent_hint(..., platform)`（`intent_resolver.py:284`）对导航型 hint 注入 `app://` 锚点（deep link 取 `target.semantic_locator.url`，否则 `app://main`），非导航 hint 原样返回。产物仍写链式文件名（`generated_cases_v2_standardized.json` → `_resolved.json`），下游无感。
3. **dry_run（Stage 6 validation）** — 分流条件：`is_app_case(case)` 分组（`app_cases` / `web_cases`，防御混批）。App 分支：`mobile_dry_run_cases`（`_65_dryrun/appium_dry_run.py`）逐 case 逐 step 经 `hint_to_appium_intent`（§3.7）转 intent → `appium_executor.execute_intent` 冒烟；报告与 Web `DryRunReport.to_dict()` 同构 + 顶层 `execution_engine:"appium"`；`failed_stage ∈ {intent_map, session_create, execute}`，server 不可达标 `environment_unavailable=True`；**用例级失败非阻塞**，Web 组仍走 dry_run_engine（虚拟 DOM），两组报告合并写入 `dry_run_report.json`。
4. **precheck（Stage 7.5）** — 分流条件：`is_app_case(case)` 分组（质量门过滤之后）。App 分支：`AppiumConnectivityPrecheck`（连接性是**环境级**检查：批级一次 `/status` 探活 + 至多一次 create→delete session 冒烟，共享 verdict 摊到全部 case；并发恒为 1）。verdict 映射对齐 Web 语义：server 不可达 → 全部 `skipped`（环境问题，落库 `PrecheckResult='skipped'`）；session 冒烟失败 → `failed`（落库 `RunStatus=Blocked`）；通过 → `passed`。`verify_template_fingerprint` 恒写 `"appium_no_template"`，保持 `--from-stage` 的 P-Fix-PrecheckSameSource 指纹比较可比较且恒等。结果折回同一 `precheck_results.json`。
5. **import + execute（Stage 7 + Stage 12）** — 分流条件：`is_app_case(case)`。import 分支：`StartUrl` 按 `app://` 原样写列（不 urljoin）；无 Step-1 Web 平台切换步（与 `_is_platform_case` 同款归并防御）；executor_extender 对 app case 跳过（Playwright 模板体系）；`build_intent_hints_json` 主体不动——envelope 5 字段与契约守卫不变，mobile selector dict 原样透传。execute 分支：入队 payload 不变（决策 5），`_auto_execute_platform_breakdown`（`run_pipeline.py:9095`）在 `auto_execute_report.json` 写 app/web 入队分桶 + 路由标记审计字段；app 用例入队时打 WARNING"路由依赖后端支持"。

> **附带短路**：`llm_fallback_classifier.classify_case_steps` 对 app case 入口短路，所有步骤判 `(False, "mobile_appium_executor")`——Web 9 规则与 Playwright IntentDirect 执行链耦合（iframe / KNOWN_ACTION_VERBS 等），对 mobile 只会产生误判；App 用例执行失败由执行端走 appium `llm_locator` 自愈链（§5），不走 Web 的 LLM fallback Playwright 脚本路径。

### 10.4 新增模块清单（harness 接入层）

| 模块文件 | 公开 API（签名对齐源码） | 职责 |
| --- | --- | --- |
| `scripts/semantic_harness/_12_runtime_probe/appium_census.py` | `run_appium_census(config, *, server_url="", platform_num=1, capabilities=None, pages=None) -> dict`；`resolve_appium_server_url() -> str`；`class AppiumCensusError(Exception)` | Stage 2 App 分支：Appium page_source 控件普查，替代 Playwright DOM census；产出同构 `runtime_dom_inventory.json` + `test_points.json` |
| `src/appium_server/appium_intent_adapter.py` | `hint_to_appium_intent(intent_hint, *, platform_num=1, package="") -> Optional[dict]`；`class AppiumIntentMappingError(ValueError)`；`STRATEGY_WHITELIST` | IntentHint → `execute_intent` 入参的**唯一转换出口**（§3.7 详表）；dry_run 与 C# 执行端参考实现共同消费 |
| `scripts/semantic_harness/_65_dryrun/appium_dry_run.py` | `mobile_dry_run_cases(cases, *, project="", server_url="", platform_num=1, capabilities=None, package="", intent_timeout=SESSION_TIMEOUT_SEC) -> dict`；`resolve_appium_server_url() -> str` | Stage 6 App 分支：12-action 链冒烟；报告与 Web 同构、非阻塞；per-case `case["appium"]` 覆盖 platform_num/capabilities |
| `scripts/semantic_harness/_80_precheck/appium_connectivity_precheck.py` | `class AppiumConnectivityPrecheck`：`__init__(*, project="", output_dir=None, server_url="", platform_num=1, capabilities=None, session_smoke=None, timeout=10.0)` + `async run(cases) -> list[dict]`；模块级 `run_appium_connectivity_precheck(...)`、`make_appium_precheck_result` / `fold_appium_results` / `write_appium_precheck_results` / `session_smoke_enabled()` | Stage 7.5 App 分支：连接性预检（`/status` 探活 + 可选 session 冒烟）；常量 `APPIUM_NO_TEMPLATE_FINGERPRINT="appium_no_template"` |
| `config/prompts/01-StandardizeTestSteps-Mobile-System.txt` | —（prompt 文本，非代码） | Stage 8 App 分支：移动动作白名单 + `target.value={"strategy","value"}` 定位约定 + deep_link 导航约定 + `llm_fallback_eligible=false` 规则 |

> 私有辅助（排查用）：`appium_census._parse_page_source` / `_build_mobile_selector` / `_load_mobile_pages` / `_probe_all_pages`；`appium_intent_adapter` 8 个 helper 见 §3.7；`appium_dry_run._dry_run_one_case` / `_ServerProbe` / `_environment_unavailable_entry`。

### 10.5 环境变量清单与 server 解析优先级

harness 接入新增/复用 3 个环境变量（`AppiumManager` 侧其余 6 个见 §7.1）：

| 变量名 | 读取位置 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `FAKE_APPIUM_URL` | `appium_census` / `appium_dry_run` / `appium_connectivity_precheck` 三个模块各自的 `resolve_appium_server_url()` | — | 无设备 fake Appium server 地址；**优先级高于 `APPIUM_SERVER_URL`**，保证无设备环境默认走 fake 模式（无副作用冒烟：intent 可映射 + session 可建 + action 被接受） |
| `APPIUM_PRECHECK_SESSION_SMOKE` | `appium_connectivity_precheck.session_smoke_enabled()` | OFF | precheck session 冒烟开关；truthy（`1`/`true`/`yes`/`on`）时执行一次 create→delete 冒烟，OFF 只探活 `/status`（真实设备零副作用） |
| `APPIUM_SERVER_URL` | 同上三个模块 + `AppiumManager.__init__`（§7.1） | `http://localhost:4723` | 既有变量；`FAKE_APPIUM_URL` 未设时由 harness 模块读取 |

**server 解析优先级（census / dry_run / precheck 三处一致）**：

```
显式 server_url 参数 > FAKE_APPIUM_URL > APPIUM_SERVER_URL > 默认 http://127.0.0.1:4723
```

### 10.6 C# AutoJob 侧待对齐事项（本仓库不实现，接口说明留档）

1. **识别**：`TestCaseEntity.StartUrl` 以 `app://` 开头（OrdinalIgnoreCase）⇒ App 用例；去 scheme 后即 deep link 或启动占位（`app://main`）。
2. **路由**：TestCaseEnqueueService / AutoJob 入队时按上述前缀将用例路由到 Appium 执行通道（对应 MCP 侧 `nl_tools_registry` 的 `platform > 0` 早返回分支，§2 流程图）；Python 侧 payload 结构不变，路由完全由后端按 `app://` 前缀实现——**未对齐前 App 用例入队后不会被执行**（harness 侧已打 WARNING 提示）。
3. **IntentHints 消费零变更**：`IntentHintLoader` 按 StepNo join 机制不变；`IntentHintEntry.Target` 是 JObject passthrough，`target.value` 内嵌 `{"strategy","value"}` dict 无需 DTO 变更。
4. **llm_fallback**：App 用例 `LlmFallbackEligible` 恒 false（harness 侧 classifier 短路保证）；执行失败直接走 appium `llm_locator` 自愈链，不走 Web 的 LLM fallback Playwright 脚本路径。
5. **映射契约**：执行端从 Target 组装 `execute_intent` 入参的参考实现 = `src/appium_server/appium_intent_adapter.py`（docstring 即契约，两端映射表必须一致）。
6. **不消费字段**：AccountId/RoleId 落库解析照常（AgentAccountSecret），但 App 执行端本期不消费（G12-C 遗留）；EnvironmentId 沿用 Web 解析。

---

## 附：方法名 → 源文件 grep 对照表

| 方法名 | 源文件 | 行号（截至本次提交） |
| --- | --- | --- |
| `AppiumRestError` | `appium_rest_client.py` | 20 |
| `AppiumRestClient` | `appium_rest_client.py` | 29 |
| `create_session` | `appium_rest_client.py` | 44 |
| `delete_session` | `appium_rest_client.py` | 62 |
| `find_element` | `appium_rest_client.py` | 69 |
| `find_elements` | `appium_rest_client.py` | 81 |
| `click` | `appium_rest_client.py` | 95 |
| `send_keys` | `appium_rest_client.py` | 98 |
| `clear` | `appium_rest_client.py` | 102 |
| `get_text` | `appium_rest_client.py` | 105 |
| `is_displayed` | `appium_rest_client.py` | 109 |
| `is_enabled` | `appium_rest_client.py` | 113 |
| `attribute` | `appium_rest_client.py` | 117 |
| `get_rect` | `appium_rest_client.py` | 121 |
| `get_contexts` | `appium_rest_client.py` | 127 |
| `get_current_context` | `appium_rest_client.py` | 132 |
| `set_context` | `appium_rest_client.py` | 137 |
| `execute_script` | `appium_rest_client.py` | 143 |
| `screenshot` | `appium_rest_client.py` | 155 |
| `page_source` | `appium_rest_client.py` | 162 |
| `get_orientation` | `appium_rest_client.py` | 182 |
| `set_orientation` | `appium_rest_client.py` | 186 |
| `_request` | `appium_rest_client.py` | 192 |
| `AppiumManager` | `appium_manager.py` | 31 |
| `start` | `appium_manager.py` | 67 |
| `stop` | `appium_manager.py` | 78 |
| `get_or_create_session` | `appium_manager.py` | 92 |
| `release_session` | `appium_manager.py` | 129 |
| `close_all` | `appium_manager.py` | 140 |
| `_idle_cleanup_loop` | `appium_manager.py` | 155 |
| `_create_driver` | `appium_manager.py` | 190 |
| `get_appium_manager` | `appium_manager.py` | 227 |
| `_strategy_to_using` | `appium_executor.py` | 34 |
| `_build_selector_payload` | `appium_executor.py` | 39 |
| `_locate_with_self_healing` | `appium_executor.py` | 47 |
| `execute_intent` | `appium_executor.py` | 87 |
| `_do_tap` | `appium_executor.py` | 124 |
| `_do_input` | `appium_executor.py` | 134 |
| `_do_scroll` | `appium_executor.py` | 145 |
| `_do_swipe` | `appium_executor.py` | 159 |
| `_do_find_element` | `appium_executor.py` | 173 |
| `AppAdapter` | `app_adapter.py` | 23 |
| `switch_context` | `app_adapter.py` | 45 |
| `get_current_context` | `app_adapter.py` | 57 |
| `list_contexts` | `app_adapter.py` | 61 |
| `pre_step_hook` | `app_adapter.py` | 68 |
| `post_step_hook` | `app_adapter.py` | 89 |
| `_switch_context` | `app_adapter.py` | 101 |
| `AppiumSelfHealingEngine` | `engine_self_healing_appium.py` | 32 |
| `try_locate` | `engine_self_healing_appium.py` | 69 |
| `heal_and_record` | `engine_self_healing_appium.py` | 157 |
| `_reorder_chain` | `engine_self_healing_appium.py` | 185 |
| `LLMLocatorError` | `llm_locator.py` | 16 |
| `_build_prompt` | `llm_locator.py` | 21 |
| `infer_selector_from_page_source` | `llm_locator.py` | 51 |
| `AppiumIntentMappingError` | `appium_intent_adapter.py` | 92 |
| `hint_to_appium_intent` | `appium_intent_adapter.py` | 193 |
| `_execute_normal_path` | `nl_tools_registry.py` | 1089 |
| `build_sample_code` | `action_codegen.py` | 111 |
