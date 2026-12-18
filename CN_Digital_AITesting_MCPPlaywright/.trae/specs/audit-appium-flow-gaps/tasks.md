# Tasks

> 按优先级分组（P0 → P3），可选择性落地。建议至少完成 P0 + P1，P2/P3 按业务需要选做。

## P0：影响测试可用性（必须）

- [x] **Task 1**: 动态获取屏幕尺寸替代硬编码 `_DEFAULT_SCROLL_RECT`
  - [x] SubTask 1.1: `appium_rest_client.py` 新增 `async def get_window_size(self) -> dict`（GET `/session/{sid}/window/size`，返回 `{"width", "height"}`）
  - [x] SubTask 1.2: `appium_executor.py` 删除 `_DEFAULT_SCROLL_RECT` 常量
  - [x] SubTask 1.3: `_do_scroll` / `_do_swipe` 调 `await client.get_window_size()` 动态构造 `{left:0, top:0, width, height}` payload
  - [x] SubTask 1.4: 单测：mock client.get_window_size 返回 `{width:1440, height:3120}`，验证 payload 与设备一致

- [x] **Task 2**: 新增 `back` / `home` / `press_keycode` action
  - [x] SubTask 2.1: `appium_rest_client.py` 新增 `async def press_keycode(self, keycode: int, *, metastate: int=0) -> None`（POST `/session/{sid}/appium/device/press_keycode`）
  - [x] SubTask 2.2: `appium_executor.py` 新增 `_do_back`（press_keycode=4）、`_do_home`（press_keycode=3）、`_do_press_keycode`（透传 intent.keycode）
  - [x] SubTask 2.3: `execute_intent` dispatch 新增 3 个分支
  - [x] SubTask 2.4: IntentHintSchema.cs + intent_models.py 同步新增 `back` / `home` / `press_keycode` Literal（受 SchemaSyncTests 约束）

- [x] **Task 3**: iOS 系统 alert 自动处理
  - [x] SubTask 3.1: `appium_manager._create_driver` iOS 分支 caps 加 `autoDismissAlerts: false`（默认不自动，保留显式控制）
  - [x] SubTask 3.2: `app_adapter.py` 新增 `async def handle_alert(self, action: str = "accept") -> bool`（POST `/session/{sid}/execute/sync` script=`mobile: alert` args=`{"action": "accept"/"dismiss"}`）
  - [x] SubTask 3.3: `pre_step_hook` 检测 `step["dismiss_alert"]` / `step["accept_alert"]` 字段，自动调用 `handle_alert`
  - [x] SubTask 3.4: 文档：在 `appium-test-flow-reference.md` 新增 alert 处理章节

## P1：影响测试覆盖率（应补）

- [x] **Task 4**: 新增 `long_press` / `drag` action
  - [x] SubTask 4.1: `appium_executor._do_long_press` 调 `mobile: longClickGesture`（参数：selector + duration=1500ms）
  - [x] SubTask 4.2: `appium_executor._do_drag` 调 `mobile: dragGesture`（参数：start/end selector 或坐标）
  - [x] SubTask 4.3: `execute_intent` dispatch 新增 2 个分支
  - [x] SubTask 4.4: IntentHintSchema.cs + intent_models.py 同步 `long_press` / `drag` Literal

- [x] **Task 5**: 显式等待 `wait_for_element`
  - [x] SubTask 5.1: `appium_rest_client.py` 新增 `async def wait_for_element(self, *, using, value, timeout=10, poll=0.5) -> str`，循环调 `find_element`，捕获 `AppiumRestError(status_code=404)` 重试
  - [x] SubTask 5.2: `engine_self_healing_appium.py` 新增 `async def try_locate_with_wait(value, *, timeout) -> tuple[str, str]` 包装 `wait_for_element`
  - [x] SubTask 5.3: `appium_executor._locate_with_self_healing` 新增 `wait` 字段从 intent 读取，命中后调 `try_locate_with_wait`
  - [x] SubTask 5.4: 单测：mock client 前两次抛 404、第三次返回 element_id，验证 wait_for_element 重试逻辑

- [x] **Task 6**: element screenshot
  - [x] SubTask 6.1: `appium_rest_client.py` 新增 `async def element_screenshot(self, element_id: str) -> bytes`（GET `/session/{sid}/element/{eid}/screenshot`，base64 解码）
  - [x] SubTask 6.2: `appium_executor._do_find_element` 失败分支可选调 `element_screenshot` 写入 result（intent 截图标志 `include_screenshot=true` 时）

## P2：影响诊断与稳定性（可补）

- [x] **Task 7**: 失败时自动截图兜底
  - [x] SubTask 7.1: `appium_executor.execute_intent` 兜底 `except AppiumRestError` / `except Exception` 块新增 `try { screenshot + page_source } catch {}` 写入 result `{"failure_artifacts": {"screenshot_b64", "page_source"}}`
  - [x] SubTask 7.2: 日志：截断 page_source 前 5000 字符避免日志膨胀
  - [x] SubTask 7.3: 单测：mock client find_element 抛 AppiumRestError，验证 result.failure_artifacts 包含 screenshot

- [x] **Task 8**: session 池失败重试
  - [x] SubTask 8.1: `appium_manager._create_driver` 包 3 次指数退避重试（base=2s, jitter=±0.5s）
  - [x] SubTask 8.2: 重试日志：每次失败记 warning，最终失败记 error 并抛 `AppiumRestError`
  - [x] SubTask 8.3: 单测：mock create_session 前两次抛错、第三次成功，验证重试逻辑

## P3：高级特性（按需）

- [x] **Task 9**: deep link 启动
  - [x] SubTask 9.1: `appium_executor._do_deep_link` Android 分支调 `mobile: deepLink`（args: `{url, package}`）
  - [x] SubTask 9.2: iOS 分支调 `mobile: openDeepLink`（args: `{url}`）
  - [x] SubTask 9.3: IntentHintSchema.cs + intent_models.py 同步 `deep_link` Literal + `url` 字段

- [x] **Task 10**: App 切换
  - [x] SubTask 10.1: `app_adapter.py` 新增 `async def activate_app(self, bundle_id)` / `async def terminate_app(self, bundle_id)` / `async def query_app_state(self, bundle_id) -> int`
  - [x] SubTask 10.2: REST endpoint：`mobile: activateApp` / `mobile: terminateApp` / `mobile: queryAppState`
  - [x] SubTask 10.3: pre_step_hook 检测 `step["activate_app"]` / `step["terminate_app"]` 字段触发

- [x] **Task 11**: Android UiScrollable 精确滚动
  - [x] SubTask 11.1: `appium_executor._do_scroll_to_element` 调 `mobile: scroll`（args: `{strategy: "accessibility id", selector: <value>}`，仅 Android）
  - [x] SubTask 11.2: `execute_intent` dispatch 新增 `scroll_to_element` 分支
  - [x] SubTask 11.3: IntentHintSchema.cs + intent_models.py 同步 `scroll_to_element` Literal

## 验收

- [x] **Task 12**: 文档同步
  - [x] SubTask 12.1: `appium-test-flow-reference.md` 同步更新所有新增 method / action
  - [x] SubTask 12.2: `docs/appium-setup.md` 如有 alert/autoDismiss 配置说明补充

# Task Dependencies

- Task 1 独立（动态边界框，先做后 Task 2-11 scroll/swipe 分支才能复用）
- Task 2/4/9/11 都涉及 IntentHintSchema + intent_models.py 同步，**必须串行或锁文件并行**避免 Literal 联合冲突
- Task 5 依赖 Task 4 完成（long_press 也会改 executor）
- Task 6 依赖 Task 5（element_screenshot 失败兜底复用 wait_for_element）
- Task 7 依赖 Task 1-6 完成（兜底覆盖所有 action）
- Task 8 独立（manager 层改动，与 executor 解耦）
- Task 10 依赖 Task 2（press_keycode 是 App 切换 fallback）
- Task 12 依赖所有完成的 Task

# 并行化建议

- **Wave 1（独立基础）**：Task 1 / Task 8（互不冲突，并行）
- **WAVE 2（schema 锁定）**：Task 2 / Task 4（两个都改 IntentHintSchema，**串行执行**避免冲突）
- **WAVE 3**：Task 3 / Task 5 / Task 6（依赖 WAVE 2，三个并行）
- **WAVE 4**：Task 7（依赖 WAVE 3）
- **WAVE 5（按需）**：Task 9 / Task 10 / Task 11
- **WAVE 6**：Task 12 文档同步
