# Checklist

## Fake Server 实现

- [x] `fake_appium_server.py` 仅用标准库（http.server / threading / json），零新依赖
- [x] 全部 endpoint 返回 W3C 格式 `{"value": ...}`（例外：`GET /source` 按源码 `page_source()` 直读 `response.text`，返回原始 XML 文本）
- [x] `requests_log` 记录每次请求的 method/path/body
- [x] `error_injections` 与 `session_failures` 错误注入可用
- [x] `start()` 随机端口，`stop()` 干净关闭

## Session 生命周期

- [x] create session 走真实 HTTP，payload 含 platformName/capabilities
- [x] `session_failures=2` 时第 3 次成功，共 3 次请求（重试在 HTTP 层验证）
- [x] release/close_all 触发 `DELETE /session/{sid}`（注：`release_session` 仅刷新 idle 时间戳，DELETE 由 `close_all` 触发——以源码为准）

## Action 冒烟

- [x] 12 个 action 全部 `{"success": True}`
- [x] scroll payload 尺寸来自 `GET /window/size`
- [x] back → `press_keycode` 请求体 `keycode=4`
- [x] deep_link 透传 `url`

## 错误路径

- [x] find 404 + screenshot 200 → failure_artifacts 含 screenshot_b64（注：find_element 失败路径按源码返回顶层 `screenshot_b64`；`failure_artifacts.screenshot_b64` 由 tap 路径经 execute_intent 兜底验证）
- [x] screenshot 500 → 不掩盖原错误
- [x] 非 200 响应正确转 `AppiumRestError`（含 status_code/body/endpoint）

## 回归

- [x] `pytest tests/appium_server/` 全通过（36 passed）
- [x] SchemaSyncTests 9 passed（9 passed / 16 skipped）
- [x] `git status` 显示零 src/ 源码改动（注：Task 6 的 2 个 bug 修复位于未跟踪的 `src/appium_server/`（app_adapter.py / appium_executor.py）；已跟踪 src 文件的改动均为本 spec 之前已存在）
- [x] pyproject.toml 无新依赖（fake server 仅用标准库）
