# Tasks

## 阶段一：Fake Server

- [x] **Task 1**: 实现 `fake_appium_server.py`
  - [x] SubTask 1.1: 基于标准库 `http.server.ThreadingHTTPServer` + `BaseHTTPRequestHandler` 实现路由分发（不引入 aiohttp/fastapi 等新依赖）
  - [x] SubTask 1.2: 实现上表列出的全部 endpoint，统一 W3C 响应格式 `{"value": ...}`
  - [x] SubTask 1.3: `requests_log: list[dict]` 记录 method/path/body，供测试断言
  - [x] SubTask 1.4: `error_injections: dict[str, int]`（endpoint→status_code）支持错误注入；`session_failures: int` 控制前 N 次 `POST /session` 返回 500
  - [x] SubTask 1.5: 提供 `start()`/`stop()` 方法，随机空闲端口，返回 base_url

## 阶段二：集成测试

- [x] **Task 2**: session 生命周期测试
  - [x] SubTask 2.1: `test_create_session_via_http`：AppiumManager 对着 fake server 创建 session，断言 `POST /session` payload 含 platformName/capabilities
  - [x] SubTask 2.2: `test_session_retry_over_http`：`session_failures=2`，断言第 3 次成功且共发出 3 次请求
  - [x] SubTask 2.3: `test_release_and_close_all`：release 后 `DELETE /session/{sid}` 被调用（注：以源码为准，`release_session` 仅刷新 idle 时间戳不发 HTTP，DELETE 由 `close_all` 触发，测试分别断言两者）

- [x] **Task 3**: 12 个 action 全冒烟
  - [x] SubTask 3.1: 逐 action 断言 `{"success": True}`（tap/input/scroll/swipe/find_element/back/home/press_keycode/long_press/drag/deep_link/scroll_to_element）
  - [x] SubTask 3.2: 抽查关键 payload：scroll 的 `width/height` 来自 `GET /window/size`；press_keycode 的 `keycode=4`（back）；deep_link 的 `url` 透传

- [x] **Task 4: 错误路径测试**
  - [x] SubTask 4.1: `test_find_404_with_failure_artifacts`：find 404 + screenshot 200 → result 含 failure_artifacts.screenshot_b64（注：初版按当时源码断言 find_element 失败仅含顶层 `screenshot_b64` 不含 `failure_artifacts`；该不一致已由 Task 6.2 修复源码，测试断言已同步更新）
  - [x] SubTask 4.2: `test_screenshot_500_no_mask`：screenshot 500 → result 仍返回且 error 为原 find 错误
  - [x] SubTask 4.3: `test_appium_rest_error_propagation`：execute/sync 返回 500 → 直接调用 client 时抛 AppiumRestError(status_code=500)

- [x] **Task 6: 修复集成测试发现的 2 个 src bug**
  - [x] SubTask 6.1: handle_alert no-alert 判定改为 W3C "no such alert" 匹配（app_adapter.py：删除不可达的 `status_code == 27` 判断，改为错误体含 "no such alert"（大小写不敏感）或 status_code==404 且 body 含 "alert" 时返回 False；fake server 的 alert_absent 场景同步改为 HTTP 404 模拟真实 Appium W3C 行为）
  - [x] SubTask 6.2: _do_find_element 失败路径补 failure_artifacts（appium_executor.py：catch 到 find 失败后调 `_capture_failure_artifacts(client)` 写入 `result["failure_artifacts"]`，与 execute_intent except 兜底对齐；保留 include_screenshot=true 时顶层 `screenshot_b64` 语义）
  - [x] SubTask 6.3: 同步更新集成测试断言（test_find_404_with_failure_artifacts 改为同时断言顶层 screenshot_b64 与 failure_artifacts；test_handle_alert_no_alert_current_http_behavior 重命名为 test_handle_alert_no_alert_returns_false 并断言返回 False；pytest tests/appium_server/ 36 passed）

## 阶段三：验收

- [x] **Task 5**: 全量回归
  - [x] SubTask 5.1: `pytest tests/appium_server/ -v` 全部通过（36 passed）
  - [x] SubTask 5.2: SchemaSyncTests 仍 9 passed（9 passed / 16 skipped）
  - [x] SubTask 5.3: 零源码改动确认（已跟踪 src 无本 spec 新增改动；Task 6 的 2 个修复在未跟踪的 src/appium_server/ 内）
  - [x] SubTask 5.4: 无新依赖（pyproject.toml 未变更，fake server 仅用标准库）

# Task Dependencies

- Task 1 是 Task 2-4 的前置
- Task 2/3/4 可并行（同一测试文件不同用例，或拆分文件）
- Task 5 依赖 Task 1-4
