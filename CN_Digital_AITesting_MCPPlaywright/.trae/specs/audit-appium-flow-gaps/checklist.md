# Checklist

## P0 缺口修复

### Task 1: 动态边界框

- [x] `appium_rest_client.py` 新增 `get_window_size` async 方法
- [x] `appium_executor.py` 删除 `_DEFAULT_SCROLL_RECT` 常量
- [x] `_do_scroll` / `_do_swipe` 调 `get_window_size` 动态构造 payload
- [x] 单测验证：mock 不同分辨率（1080x1920 / 1440x3120）→ payload 与设备一致

### Task 2: back / home / press_keycode

- [x] `appium_rest_client.press_keycode` 方法已新增
- [x] `_do_back` / `_do_home` / `_do_press_keycode` 三个分支已实现
- [x] `execute_intent` dispatch 新增 3 个分支
- [x] IntentHintSchema.cs + intent_models.py 已同步 3 个 Literal
- [x] SchemaSyncTests 通过

### Task 3: iOS alert 处理

- [x] `_create_driver` iOS 分支 caps 含 `autoDismissAlerts: false`
- [x] `AppAdapter.handle_alert(action)` 方法已新增
- [x] `pre_step_hook` 检测 `step["accept_alert"]` / `step["dismiss_alert"]`
- [x] `appium-test-flow-reference.md` 已新增 alert 处理章节

## P1 缺口修复

### Task 4: long_press / drag

- [x] `_do_long_press` 调 `mobile: longClickGesture`（含 duration）
- [x] `_do_drag` 调 `mobile: dragGesture`（含 start/end 坐标或 selector）
- [x] `execute_intent` dispatch 新增 2 个分支
- [x] IntentHintSchema.cs + intent_models.py 已同步 2 个 Literal

### Task 5: 显式等待

- [x] `appium_rest_client.wait_for_element` 方法已新增（含 timeout / poll 参数）
- [x] `engine_self_healing_appium.try_locate_with_wait` 方法已新增
- [x] `_locate_with_self_healing` 读 `intent.wait` 字段触发 wait 路径
- [x] 单测：mock 前两次抛 404、第三次成功 → 验证重试次数与延迟

### Task 6: element screenshot

- [x] `appium_rest_client.element_screenshot(element_id)` 方法已新增
- [x] `_do_find_element` 失败分支按 `intent.include_screenshot=true` 触发截图
- [x] result 包含 `screenshot_b64` 字段

## P2 缺口修复

### Task 7: 失败自动截图兜底

- [x] `execute_intent` 兜底 except 块调 `screenshot()` + `page_source()`
- [x] result 含 `failure_artifacts: {screenshot_b64, page_source}`
- [x] `page_source` 截断前 5000 字符避免日志膨胀
- [x] 单测：mock 抛 AppiumRestError → result 含 failure_artifacts

### Task 8: session 池失败重试

- [x] `_create_driver` 包 3 次指数退避重试（base=2s, jitter=±0.5s）
- [x] 重试日志：warning 每次失败、error 最终失败
- [x] 单测：mock 前两次抛错、第三次成功 → 验证重试次数与退避间隔

## P3 缺口修复（按需）

### Task 9: deep link

- [x] `_do_deep_link` Android 分支调 `mobile: deepLink`
- [x] `_do_deep_link` iOS 分支调 `mobile: openDeepLink`
- [x] IntentHintSchema.cs + intent_models.py 已同步 `deep_link` Literal + `url` 字段

### Task 10: App 切换

- [x] `AppAdapter.activate_app` / `terminate_app` / `query_app_state` 三个方法已新增
- [x] `pre_step_hook` 检测 `step["activate_app"]` / `step["terminate_app"]`
- [x] REST endpoint：`mobile: activateApp` / `mobile: terminateApp` / `mobile: queryAppState`

### Task 11: UiScrollable 精确滚动

- [x] `_do_scroll_to_element` 调 `mobile: scroll` + UiScrollable selector
- [x] `execute_intent` dispatch 新增 `scroll_to_element` 分支
- [x] IntentHintSchema.cs + intent_models.py 已同步 `scroll_to_element` Literal

## 文档同步（Task 12）

- [x] `appium-test-flow-reference.md` 已同步所有新增 method / action
- [x] `docs/appium-setup.md` 如有 alert/autoDismiss 配置说明已补充

## 全局自检

- [x] Grep `src/appium_server/` 下 `_DEFAULT_SCROLL_RECT` 已无残留
- [x] Grep `IntentHintSchema.cs` 与 `intent_models.py` 的 Literal 联合类型完全一致（SchemaSyncTests 通过）
- [x] 所有新增 async 方法均无 `asyncio.to_thread` 包裹（与既有 REST 风格一致）
- [x] 未引入 `Appium-Python-Client` 依赖（pyproject.toml 不变）
- [x] 未修改 `action_codegen.py` 的 platform>0 防御性分支（保留契约性 assert）
