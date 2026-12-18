# Appium 流程缺口审计 Spec

## Why

`add-appium-driver` + `enhance-appium-llm-locator` 两个 spec 已经把 Appium 基础链路打通，但端到端移动测试常见的 11 个能力缺口尚未覆盖。当前实现只支持 5 个 action（tap/input/scroll/swipe/find_element）、scroll/swipe 用硬编码边界框、没有显式等待、没有 iOS alert 处理、失败时没有自动截图兜底。本 spec 对这些缺口做系统审计并按优先级排序补全任务，避免后续每次写新用例都打补丁。

## What Changes

- **新增** Appium 流程缺口审计报告（本 spec 自身即报告），按 P0-P3 优先级列 11 个缺口
- **不直接修改**任何源代码；本 spec 是审计型，列出补全工作的具体任务清单（tasks.md）
- **依赖** `add-appium-driver` / `enhance-appium-llm-locator` / `appium-test-flow-reference` 三个已完成 spec 的代码现状
- 实施方可按 P0/P1/P2 优先级**选择性落地**，无需一次性完成所有任务

## Impact

### Affected specs
- `add-appium-driver`（5 个 action 已落地，本 spec 列出补全新 action）
- `enhance-appium-llm-locator`（fallback 链已就绪，本 spec 增补 wait + element screenshot）
- `appium-test-flow-reference`（参考文档需随实现同步更新）

### Affected code
- `src/appium_server/appium_rest_client.py`（新增 6 个 REST endpoint 方法）
- `src/appium_server/appium_executor.py`（新增 4 个 `_do_*` 分支 + 1 个动态边界框修复）
- `src/appium_server/engine_self_healing_appium.py`（新增 wait_until 轮询）
- `src/appium_server/app_adapter.py`（新增 App 切换 + alert 处理 hook）
- `src/appium_server/appium_manager.py`（新增 session 失败重试 + on_failure 截图回调）
- C# `IntentHintSchema.cs` + Python `intent_models.py`（如新增 action 需同步 schema）

## 已识别的 11 个缺口

### P0（影响测试可用性，必须补）

1. **`_DEFAULT_SCROLL_RECT` 硬编码 1080x1920**：不同分辨率设备 scroll/swipe 坐标错位
   - 现状：`appium_executor.py` L31 `_DEFAULT_SCROLL_RECT = {"left": 0, "top": 0, "width": 1080, "height": 1920}`
   - 修复：调用 `client.get_window_size()` 动态获取屏幕尺寸

2. **缺 `back` / `home` / `press_keycode` action**：原生导航按键无法触发
   - 现状：`execute_intent` 只支持 tap/input/scroll/swipe/find_element
   - 修复：新增 `_do_back` / `_do_home` / `_do_press_keycode`，调 `mobile: pressKey` 或 `press_keycode` endpoint

3. **iOS 系统 alert 无自动处理**：权限弹窗阻断测试
   - 现状：`AppiumManager._create_driver` capabilities 没有 `autoAcceptAlerts` / `autoDismissAlerts`
   - 修复：iOS caps 加默认 `autoAcceptAlerts: false` + 新增 `AppAdapter.handle_alert(action)` 显式接受/拒绝

### P1（影响测试覆盖率，应补）

4. **缺 `long_press` / `drag` action**：长按菜单、拖拽排序无法测
   - 修复：`appium_executor._do_long_press` 调 `mobile: longClickGesture`；`_do_drag` 调 `mobile: dragGesture`

5. **缺显式等待**：toast/loading 出现时机无法稳定断言
   - 修复：`AppiumRestClient.wait_for_element(using, value, *, timeout=10, poll=0.5)` 轮询 `find_element`；`engine_self_healing_appium.try_locate_with_wait` 包装之

6. **缺 element screenshot**：无法对单个元素区域做 OCR 验证
   - 修复：`AppiumRestClient.element_screenshot(element_id) -> bytes` 调 `GET /session/{sid}/element/{eid}/screenshot`

### P2（影响诊断与稳定性，可补）

7. **失败时无自动截图兜底**：`AppiumRestError` 只记日志，事后无法复现
   - 修复：`appium_executor.execute_intent` 兜底 except 块加 `await client.screenshot()` + `await client.page_source()` 写入 result

8. **`session` 池失败无重试**：`_create_driver` 失败立即抛错，设备冷启动场景容易抖动
   - 修复：`AppiumManager._create_driver` 包 3 次指数退避重试（base=2s）

### P3（高级特性，按需补）

9. **缺 deep link 启动**：无法直接进入特定页面
   - 修复：`appium_executor._do_deep_link` 调 `mobile: deepLink`（Android `am start -W -d <url>`、iOS `mobile: openDeepLink`）

10. **缺 App 切换**：跨 App 测试（如调起相机 → 回到主 App）无法测
    - 修复：`AppAdapter.activate_app(bundle_id)` / `terminate_app(bundle_id)` / `query_app_state(bundle_id)`

11. **缺 Android UiScrollable 精确滚动**：当前 scrollGesture 是基于坐标，列表项精确定位不够
    - 修复：`appium_executor._do_scroll_to_element` 调 `mobile: scroll` + UiScrollable selector（仅 Android）

## ADDED Requirements

### Requirement: Appium 流程缺口审计

系统 SHALL 在本 spec 中以 P0-P3 优先级列出 11 个 Appium 流程缺口，每个缺口注明现状、影响、修复路径，便于实施方按优先级选择性落地。

#### Scenario: 选择性补全 P0
- **WHEN** 实施方决定先落地 P0 三项
- **THEN** 应实现：动态边界框、back/home/press_keycode 三个 action、iOS alert 处理，并在 `appium-test-flow-reference.md` 同步更新

#### Scenario: 跳过 P3
- **WHEN** 实施方判断当前业务不需要 deep link / App 切换 / UiScrollable
- **THEN** 可以仅完成 P0-P2，跳过 P3 三项，不影响其他任务

## MODIFIED Requirements

无（本 spec 是审计型，不修改既有 spec 的需求；具体实现需求由后续任务清单承载）

## REMOVED Requirements

无
