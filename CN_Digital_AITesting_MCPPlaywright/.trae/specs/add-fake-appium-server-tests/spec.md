# Fake Appium Server 集成测试 Spec

## Why

当前 Appium 集成的 16 个单测都在 mock `AppiumRestClient` 层，HTTP 层从未被真实 exercised——URL 拼接错误、payload 字段名拼错、W3C `value` 解包遗漏、非 200 响应转 `AppiumRestError` 的路径，这些 bug 只有真实 HTTP 往返才能暴露。用户环境没有手机/模拟器，需要一套 Fake Appium Server 让 `AppiumRestClient → AppiumManager → appium_executor → AppAdapter` 全链路在纯本地跑通，作为无设备 CI 的标准验证手段。

## What Changes

- **新建** `tests/appium_server/fake_appium_server.py`：轻量 HTTP 服务器（标准库 `http.server` + 线程，不引入 aiohttp 等新依赖），模拟 Appium W3C REST API 的关键 endpoint
- **新建** `tests/appium_server/test_fake_server_integration.py`：端到端集成测试，真实 HTTP 往返验证全链路
- **覆盖 endpoint**（记录请求到 `requests_log` 供断言）：
  - `POST /session`（create，含 capabilities 校验）
  - `DELETE /session/{sid}`（delete）
  - `GET /session/{sid}/window/size`
  - `POST /session/{sid}/element`（find）
  - `POST /session/{sid}/element/{eid}/click`、`/value`（send_keys）、`/clear`
  - `GET /session/{sid}/element/{eid}/text`、`/displayed`、`/enabled`、`/attribute/{name}`、`/rect`、`/screenshot`
  - `POST /session/{sid}/execute/sync`（mobile: 手势脚本分发）
  - `GET /session/{sid}/screenshot`、`/source`、`/contexts`、`/context`、`/orientation`
  - `POST /session/{sid}/appium/device/press_keycode`
  - 错误注入：可配置对指定 endpoint 返回 404/500/27，验证 `AppiumRestError` 传播与重试
- **验证链路**：AppiumManager session 创建/重试/释放 → execute_intent 12 个 action → failure_artifacts 兜底 → AppAdapter handle_alert/activate_app
- **不修改**任何 `src/` 源代码

## Impact

### Affected specs
- `audit-appium-flow-gaps`（其落地的 17 个方法在此获得 HTTP 层验证）
- `add-appium-driver`（REST client 协议契约被此测试锁定）

### Affected code
- 新增 `tests/appium_server/fake_appium_server.py`
- 新增 `tests/appium_server/test_fake_server_integration.py`
- 可能新增 `tests/appium_server/conftest.py`（server fixture 共享）
- 零源码改动

## ADDED Requirements

### Requirement: 无设备全链路验证

系统 SHALL 提供基于 Fake Appium Server 的集成测试，在没有手机/模拟器的环境下验证 Appium 全链路可用。

#### Scenario: session 生命周期
- **WHEN** 测试调 `AppiumManager.get_or_create_session(platform=1)`
- **THEN** 真实 HTTP `POST /session` 发出，fake server 返回 capabilities，session 池持有 client

#### Scenario: 全 action 冒烟
- **WHEN** 对 fake server 依次执行 12 个 action（tap/input/scroll/swipe/find_element/back/home/press_keycode/long_press/drag/deep_link/scroll_to_element）
- **THEN** 每个返回 `{"success": True}`，且 `requests_log` 中对应 endpoint 的 method/path/payload 符合 W3C/Appium 协议

#### Scenario: 错误注入验证兜底
- **WHEN** fake server 配置 find_element 返回 404、screenshot 返回 500
- **THEN** execute_intent 返回 `success=False` 且含 `failure_artifacts`（screenshot 失败仅 warning 不掩盖原错）

#### Scenario: session 重试走真实 HTTP
- **WHEN** fake server 配置前 2 次 `POST /session` 返回 500、第 3 次 200
- **THEN** `_create_driver` 重试后成功，证明重试逻辑在 HTTP 层有效
