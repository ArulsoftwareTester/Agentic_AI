# Appium 驱动集成 Spec（最终态）

> 本 spec 为 Appium 集成的真相之源。演进历程（5 个 spec delta 已合并）：
> - 初版（add-appium-driver）：建立 Appium driver 平行于 Playwright 的基础架构
> - 精修（refine-appium-syntax）：对照官方文档修复 Android scrollGesture/swipeGesture 缺 percent、import 不自包含等偏差
> - 迁移（migrate-to-appium-rest-api）：脱离 Appium-Python-Client 库，改用 httpx.AsyncClient 直接调用 Appium Server REST API
> - 清理（cleanup-appium-templates）：删除 5 个机械生成的废弃 .appium.py.tpl 模板（21K 行）
> - 废弃 codegen（deprecate-appium-codegen）：删除孤儿 appium_action_codegen.py（125 行），新建 appium_executor.py 高层 intent 执行器
>
> 后续 4 个 spec 的 delta 已合并到本文档；它们保留作历史参考。

## Why

让项目具备移动端 APP 自动化测试能力（Android / iOS 原生 + Hybrid WebView），与既有 Playwright Web 测试共存。最终采用 Appium Server REST API + `httpx.AsyncClient` 直接交互，与项目其他 HTTP 调用风格一致，与 Playwright 路径无依赖耦合，单一 MCP 端点内部按 `platform` 路由分派。最新进展：废弃孤儿 codegen（生成的代码字符串无 exec 消费方），引入 high-level executor 直接调 RestClient，执行链路清晰、无 exec 注入风险。

## What Changes

### Python CMP 项目（`CN_Digital_AITesting_MCPPlaywrightCMP`）
- **新建 `src/appium_server/` 模块**，与 `src/playwright_server/` 平行组织，共 5 个 Appium 相关 Python 文件
- 新建 `appium_rest_client.py`：`AppiumRestClient` 异步 REST API 客户端（`httpx.AsyncClient`，不依赖 Appium-Python-Client）；文件头注释已更新为"被 appium_executor.py 直接调用"
- 新建 `appium_manager.py`：`AppiumManager` session 池（`dict[str, AppiumRestClient]` + 信号量 + idle 回收）
- 新建 `app_adapter.py`：`AppAdapter` Native↔WebView 上下文切换（`pre_step_hook` / `post_step_hook`）
- 新建 `engine_self_healing_appium.py`：`AppiumSelfHealingEngine` 元素定位回退链（W3C using 字符串字面量）
- **新建 `appium_executor.py`**：高层 intent 执行器（`execute_intent(client, intent)` async 函数，5 个 `_do_*` 分支直调 RestClient，返回结构化结果，不生成代码字符串、不 exec）
- `src/mcp_server/action_codegen.py`：dispatch 改造——`platform>0` 抛 `NotImplementedError`（提示走 `appium_executor.execute_intent` 异步路径），`platform=0` Playwright 路径保留
- `src/mcp_server/nl_tools_registry.py`：`_execute_normal_path` 中 `platform>0` 早返回分支，调 `get_appium_manager` + `get_or_create_session`，再调 `appium_executor.execute_intent`，异常对齐 `AppiumRestError`
- `pyproject.toml`：移除 `Appium-Python-Client`，保留 `httpx>=0.28.1` 与 `aiohttp`
- `src/mcp_server/template_base.py`：删除 `_resolve_template_path` 函数
- `src/mcp_server/projects/oneforma/page_executor.py`：简化为直接 `Path` 拼接 `.py.tpl`
- 删除 5 个废弃 `.appium.py.tpl` 模板文件（共 21K 行）
- 删除孤儿 `src/mcp_server/appium_action_codegen.py`（125 行死代码，生成的代码字符串无 exec 消费方）
- `docs/appium-setup.md`：Appium 2.x Server 与 driver 安装文档

### C# 后端项目（`CN_Digital_AITesting_MCPPlaywright`）
- `OrchestratorEngine.cs`（L567）：构造 MCP 请求体时附加 `platform` 字段（值来自 `TestCase.PlatformType`），单一 MCP 端点内部路由策略
- `TestCaseController.cs`：委托 `OrchestratorEngine.ExecuteAsync`，自动透传
- `ProjectEntity.cs` / `ProjectCreateOrUpdateInput.cs`：清理 `PlaywrightMcpEndpoint` 字段「废弃」注释
- `Startup.cs`：保留 `ORCHESTRATOR_MCP_PLAYWRIGHTENDPOINT` 作为统一 MCP 端点名

### Web 前端项目（`CN_Digital_AITesting_MCPPlaywrightWeb`）
- `src/pages/TestSuite/components/CreateTestCaseDrawer/createTestCase.tsx`：5 选项平台 `Select`（Web / Android Native / Android Hybrid / iOS Native / iOS Hybrid），按平台动态切换 Test Steps / Expected Results 占位符
- `src/utils/decodeActualResult.ts`：扩展解码 Appium 信号（activity_changed / context_switched / element_found / scroll_completed / app_crashed）
- `src/pages/SiteDetail/components/testCasePage/useStepEditor.ts`：移动端语义（tap / swipe / scroll / find_by_accessibility_id 等）

### 配置与环境
- 环境变量：`APPIUM_SERVER_URL` / `ANDROID_HOME` / `IOS_WDA_PORT` / `APPIUM_APPS_DIR` / `APPIUM_MAX_SESSIONS` / `APPIUM_IDLE_TIMEOUT`
- `appsettings.json`：`Orchestrator:MCP` 节下新增 `AppiumServerUrl` 子项（可选）

### 保持稳定
- 三层架构（React ↔ C# ↔ Python MCP）、C# 解决方案结构、React + Ant Design + Vite + TypeScript 技术栈、MCP HTTP API 契约（仅新增 `platform` 参数）、数据库核心 schema（`PlatformType` 已存在）、变量管理系统、CI/CD pipeline

## Impact

### Affected code
- **CMP Python**：
  - 新建：`src/appium_server/appium_rest_client.py`
  - 新建：`src/appium_server/appium_manager.py`
  - 新建：`src/appium_server/app_adapter.py`
  - 新建：`src/appium_server/engine_self_healing_appium.py`
  - 新建：`src/appium_server/appium_executor.py`（高层 intent 执行器）
  - 修改：`src/mcp_server/action_codegen.py`（`platform>0` 抛 `NotImplementedError`）
  - 修改：`src/mcp_server/nl_tools_registry.py`（`platform>0` 走 executor 异步路径）
  - 修改：`src/mcp_server/template_base.py`（删 `_resolve_template_path`）
  - 修改：`src/mcp_server/projects/oneforma/page_executor.py`（直接 `Path` 拼接）
  - 删除：5 个 `.appium.py.tpl` 模板（`shared_ui_helpers` / `page_template` / `form_template` / `table_template` / `verify_runtime`）
  - 删除：`src/mcp_server/appium_action_codegen.py`（125 行孤儿代码）
  - 修改：`pyproject.toml`
  - 新建：`docs/appium-setup.md`
- **C#**：`OrchestratorEngine.cs`（L567）/ `TestCaseController.cs` / `ProjectEntity.cs` / `ProjectCreateOrUpdateInput.cs` / `Startup.cs`
- **Web**：`createTestCase.tsx` / `decodeActualResult.ts` / `useStepEditor.ts`

## ADDED Requirements

### Requirement: AppiumRestClient 异步 HTTP 封装
系统 SHALL 提供 `AppiumRestClient` 类（`src/appium_server/appium_rest_client.py`），用 `httpx.AsyncClient` 封装 Appium Server REST API，不依赖 `Appium-Python-Client` 库。类含 `AppiumRestError(status_code, body, endpoint)` 异常类、`DEFAULT_TIMEOUT = 30.0`、`__init__(base_url, session_id, http_client)`，以及 20 个 async 方法（含 `create_session` classmethod）。文件头注释明确"被 appium_executor.py 直接调用"。

#### Scenario: 创建会话
- **WHEN** 调用 `await AppiumRestClient.create_session("http://localhost:4723", {"platformName": "Android", "automationName": "uiautomator2", "app": "/path/app.apk"})`
- **THEN** 向 `POST /session` 发送 `{"capabilities": {"alwaysMatch": {...}, "firstMatch": [{}]}}`
- **AND** 解析响应 `sessionId`（兼容 `data.sessionId` 与 `data.value.sessionId` 两种风格）返回 `AppiumRestClient` 实例

#### Scenario: 定位元素
- **WHEN** 调用 `await client.find_element(using="accessibility id", value="login-button")`
- **THEN** 向 `POST /session/{sid}/element` 发送 `{"using": "accessibility id", "value": "login-button"}`
- **AND** 返回 element_id 字符串（兼容 `element-6066-11e4-...` 与 `ELEMENT` 两种响应 key）

#### Scenario: mobile: scrollGesture 执行
- **WHEN** 调用 `await client.execute_script("mobile: scrollGesture", {"left": 0, "top": 0, "width": 1080, "height": 1920, "direction": "down", "percent": 0.75})`
- **THEN** 向 `POST /session/{sid}/execute/sync` 发送 `{"script": "mobile: scrollGesture", "args": [{...}]}`
- **AND** 不再依赖 `driver.execute_script` 同步调用

#### Scenario: 上下文切换
- **WHEN** 调用 `await client.set_context("WEBVIEW_com.example.app")`
- **THEN** 向 `POST /session/{sid}/appium/context` 发送 `{"name": "WEBVIEW_com.example.app"}`
- **AND** 不再调用 `driver.switch_to.context(...)`

#### Scenario: 截图
- **WHEN** 调用 `await client.screenshot()`
- **THEN** 向 `GET /session/{sid}/screenshot` 请求
- **AND** 返回 base64 解码后的 `bytes`

#### Scenario: HTTP 错误
- **WHEN** 任何端点响应 status_code >= 400
- **THEN** 抛出 `AppiumRestError(status_code, body, endpoint)`，含 endpoint 描述便于诊断

### Requirement: AppiumManager REST 风格 session 池
系统 SHALL 在 `AppiumManager`（`src/appium_server/appium_manager.py`）内部维护 `_sessions: dict[str, AppiumRestClient]` 池，所有 driver 调用通过 REST client 完成；并发用 `asyncio.Semaphore(APPIUM_MAX_SESSIONS)` 控制，空闲超 `APPIUM_IDLE_TIMEOUT` 秒的 session 由后台 loop 调 `await client.delete_session()` 回收。

#### Scenario: 创建 session
- **WHEN** `AppiumManager.get_or_create_session(session_id="abc", platform=1, capabilities={"appPackage": "com.example"})` 被调用
- **THEN** 内部 `await AppiumRestClient.create_session(server_url, caps)`，caps 含 `platformName="Android"` / `automationName="uiautomator2"` / `app`
- **AND** 返回 `AppiumRestClient` 实例存入 `_sessions["abc"]`
- **AND** 不再出现 `webdriver.Remote` 调用

#### Scenario: platform=0 拒绝
- **WHEN** 调用 `get_or_create_session` 时 `platform=0`
- **THEN** 抛 `ValueError`（Web/Playwright 应走 `PlaywrightManager`）

#### Scenario: 空闲回收
- **WHEN** session 空闲超过 `APPIUM_IDLE_TIMEOUT`（默认 600s）
- **THEN** `_idle_cleanup_loop` 调用 `await client.delete_session()`
- **AND** 从 `_sessions` 与 `_idle_times` 字典移除

### Requirement: AppiumExecutor 高层 intent 执行器
系统 SHALL 提供 `execute_intent(client, intent)` async 函数（`src/appium_server/appium_executor.py`），接收 `AppiumRestClient` 实例与 intent dict，按 `action` 字段分派到 5 个 `_do_*` 分支（tap / input / scroll / swipe / find_element），每个分支直接 `await client.xxx()` 调用 RestClient 方法，返回 `{"success": bool, "element_id": str?, "error": str?}` 结构化结果，不生成代码字符串、不 exec。

#### Scenario: tap 动作
- **WHEN** 调用 `await execute_intent(client, {"action": "tap", "selector": {"strategy": "accessibility_id", "value": "login"}})`
- **THEN** 内部 `element_id = await client.find_element(using="accessibility id", value="login")` + `await client.click(element_id)`
- **AND** 返回 `{"success": True, "element_id": "<id>"}`
- **AND** 不生成任何代码字符串、不 exec

#### Scenario: scroll 动作（Android）
- **WHEN** 调用 `await execute_intent(client, {"action": "scroll", "direction": "down", "platform": 1})`
- **THEN** 调用 `await client.execute_script("mobile: scrollGesture", {"left": 0, "top": 0, "width": 1080, "height": 1920, "direction": "down", "percent": 0.75})`
- **AND** 返回 `{"success": True}`

#### Scenario: scroll 动作（iOS）
- **WHEN** 调用 `await execute_intent(client, {"action": "scroll", "direction": "down", "platform": 2})`
- **THEN** 调用 `await client.execute_script("mobile: scroll", {"direction": "down"})`
- **AND** 返回 `{"success": True}`

#### Scenario: swipe 动作
- **WHEN** 调用 `await execute_intent(client, {"action": "swipe", "direction": "left", "platform": 1})`
- **THEN** 调用 `await client.execute_script("mobile: swipeGesture", {**边界框, "direction": "left", "percent": 0.75})`
- **AND** iOS 走 `mobile: swipe` + direction

#### Scenario: find_element 动作
- **WHEN** 调用 `await execute_intent(client, {"action": "find_element", "selector": {...}})`
- **THEN** 调用 `element_id = await client.find_element(...)` + `is_displayed = await client.is_displayed(element_id)`
- **AND** 不可见时返回 `{"success": False, "element_id": ..., "error": "element not displayed"}`

#### Scenario: 元素未找到（异常兜底）
- **WHEN** `client.find_element(...)` 抛 `AppiumRestError`（status_code=404）
- **THEN** `execute_intent` 捕获并返回 `{"success": False, "error": "..."}`
- **AND** 不向上抛异常（避免破坏调度层）；未知 action 返回 `{"success": False, "error": "unknown action: ..."}`

### Requirement: AppAdapter 上下文切换
系统 SHALL 在 `AppAdapter`（`src/appium_server/app_adapter.py`）中接收 `AppiumRestClient` 实例，通过 `await self._driver.get_contexts()` / `await self._driver.set_context(name)` 完成上下文操作；`pre_step_hook` 解析 `step["context"]` 元数据，`post_step_hook` 默认 auto-revert 回 `previous_context`（除非 `step["keep_context"]` 为 True）。

#### Scenario: Native → WebView
- **WHEN** `step["context"]` 为 `"webview"` 或 `"WEBVIEW"`
- **THEN** `pre_step_hook` 调 `await self._driver.get_contexts()` 找首个以 `WEBVIEW` 开头的 context
- **AND** `await self._driver.set_context(webview_name)` 切换

#### Scenario: WebView → Native 回切
- **WHEN** step 完成且 `post_step_hook` 触发，且 `step["keep_context"]` 未设置
- **THEN** 调用 `await self._driver.set_context("NATIVE_APP")` 回切
- **AND** 清空 `_previous_context`

### Requirement: AppiumSelfHealingEngine W3C using 字符串
系统 SHALL 在 `AppiumSelfHealingEngine`（`src/appium_server/engine_self_healing_appium.py`）中使用 W3C using 字符串字面量（`"accessibility id"` / `"xpath"` / `"class name"` / `"-android uiautomator"` / `"-ios predicate string"`）作为定位策略，不再依赖 `AppiumBy.*` 常量；每策略默认 10s 超时，命中后写入 `step["resolved_strategy"]` 字段供下次复用。

#### Scenario: accessibility_id 失败回退
- **WHEN** `try_locate(value="login", preferred_strategy="accessibility_id")` 在 10s 内未找到元素
- **THEN** 按链 `accessibility id → xpath → class name → -android uiautomator`（Android）或 `→ -ios predicate string`（iOS）顺序尝试
- **AND** 命中后返回 `(element_id, strategy_name)`，`heal_and_record` 写入 `step["resolved_strategy"]`

### Requirement: nl_tools_registry 分支调度
系统 SHALL 在 `nl_tools_registry.py::_execute_normal_path` 中根据 platform 字段分流：platform=0 走 Playwright codegen+exec 路径（`build_sample_code` + encode + upload + exec），platform>0 走 `appium_executor.execute_intent` 异步直调路径（先 `await get_appium_manager()` + `get_or_create_session(...)` 取 client，再 `await appium_execute_intent(client, parsed)`），异常对齐 `AppiumRestError`。

#### Scenario: platform=0（Playwright）
- **WHEN** `parsed["platform"] == 0`（或缺失）
- **THEN** 走原 `build_sample_code` + encode + upload + exec 路径
- **AND** 不调用 `appium_executor`

#### Scenario: platform>0（Appium）
- **WHEN** `parsed["platform"] > 0`（1=Android，2=iOS）
- **THEN** 跳过 `build_sample_code`，改为 `await get_appium_manager()` + `await _appium_mgr.get_or_create_session(session_id, platform, capabilities)` 取 client
- **AND** 调 `await appium_execute_intent(_client, parsed)`，结果直接 return
- **AND** `AppiumRestError` 被捕获后 return `{"success": False, "error": "..."}`

### Requirement: platform 字段透传
系统 SHALL 在 C# `OrchestratorEngine.cs`（L567）构造 MCP 请求体时附加 `["platform"] = ((int)projectPlatform).ToString()`，值来自 `TestCase.PlatformType`，单一 MCP 端点内部按 `platform` 路由。

#### Scenario: Android 用例透传
- **WHEN** C# 后端执行一个 `PlatformType=1` 的 TestCase
- **THEN** MCP 请求体含 `platform=1`
- **AND** Python MCP server 跳过 Playwright_manager，调 appium_manager 与 appium_executor

#### Scenario: Web 用例兼容
- **WHEN** TestCase `PlatformType=0`
- **THEN** MCP 请求体含 `platform=0`，Python MCP 走原 Playwright 路径

### Requirement: 5 选项平台 Select
系统 SHALL 在 Web 前端 `createTestCase.tsx` 提供平台 `Select` 控件，含 5 个选项：`0=Web` / `1=Android Native` / `2=Android Hybrid` / `3=iOS Native` / `4=iOS Hybrid`，并按所选平台动态切换 Test Steps 与 Expected Results 占位符。

#### Scenario: 选择 Android Native
- **WHEN** 用户选择 `Android Native`
- **THEN** Test Steps 占位符变为 `tap "login" / scroll down / input "username" into field`
- **AND** Expected Results 占位符变为 `element "success-toast" is displayed`

#### Scenario: 选择 Web
- **WHEN** 用户选择 `Web`
- **THEN** 占位符保持现有 Playwright 语义（`navigate to / click / fill`），与变更前一致

### Requirement: 模板加载简化为单一 Playwright 路径
系统 SHALL 在 `template_base.py` 中移除 `_resolve_template_path` 函数定义，所有模板加载直接用 `Path` 拼接 `.py.tpl`（Playwright 风格），不再有 `.appium.py.tpl` sibling 查找逻辑，不再读 `CMP_PLATFORM` env。

#### Scenario: 加载 shared_ui_helpers
- **WHEN** `page_executor.py` 加载 shared 模板
- **THEN** 直接用 `Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"`
- **AND** 不调用 `_resolve_template_path`

## MODIFIED Requirements

### Requirement: action_codegen.py 主入口 dispatch
**原**：`build_sample_code(intent_json)` 在 `platform>0` 时委托给 `generate_appium_action_code(intent)` 返回 Appium 风格代码字符串。
**改**：`build_sample_code(intent_json)` 在 `platform>0` 时抛 `NotImplementedError("Appium platform should use appium_executor.execute_intent async path, not build_sample_code (sync codegen path is deprecated for Appium)")`，提示调用方走异步 executor 路径。`platform=0` Playwright 路径字节级保持不变。**BREAKING**：`build_sample_code` 同步返回 str 的契约对 platform>0 不再适用（调用方 `nl_tools_registry.py` 已改为按 platform 分流，platform>0 不再调 `build_sample_code`）。

## REMOVED Requirements

### Requirement: Appium-Python-Client 依赖
**Reason**：迁移到 REST API 后不再使用 `appium.webdriver.Remote` / `UiAutomator2Options` / `XCUITestOptions` / `AppiumBy` 等类。
**Migration**：`pyproject.toml` 已移除 `Appium-Python-Client>=4.0.0`；4 个 appium_server Python 文件中所有 `from appium...` 导入已删；Grep 验证无残留。

### Requirement: asyncio.to_thread 包裹 Appium 阻塞调用
**Reason**：原 Python-Client 的 `webdriver.Remote` 是同步阻塞，必须 `asyncio.to_thread` 包裹；REST API 调用原生 async，无需包裹。
**Migration**：4 个 appium_server Python 文件中所有 `await asyncio.to_thread(driver.xxx, ...)` 已改为直接 `await client.xxx()`；Grep 验证无残留。

### Requirement: 平台路由模板加载（_resolve_template_path）
**Reason**：`add-appium-driver` Task 6 设计的 `_resolve_template_path(template_path, platform)` 函数意图按 `CMP_PLATFORM` env 路由到 `.appium.py.tpl`。但：1) `CMP_PLATFORM` env 从未配置，默认 0；2) 仅 `page_executor.py` 调用此函数，其他 executor 硬编码 `.py.tpl`；3) 即便触发加载 `.appium.py.tpl`，模板内 `from appium.webdriver...` 也会因依赖移除触发 `ImportError`；4) Appium 集成入口已转为 `appium_executor.execute_intent`，模板不再是入口。
**Migration**：函数已删，`page_executor.py` 直接 `Path` 拼接 `.py.tpl`；测试文件清理引用。

### Requirement: 5 个 .appium.py.tpl 模板文件
**Reason**：机械生成 + 死代码 + broken 语法（`from appium.webdriver...` 导入 + `await len(...)` 等运行即崩）。
**Migration**：5 个文件已删（`shared_ui_helpers.appium.py.tpl` / `page_template.appium.py.tpl` / `form_template.appium.py.tpl` / `table_template.appium.py.tpl` / `verify_runtime.appium.py.tpl`，共 21K 行）；Glob 验证 `**/*.appium.py.tpl` 返回 0 结果。未来如需 Appium 模板应由新 spec 基于 REST 风格重建。

### Requirement: Appium Action Codegen 输出协议
**Reason**：`appium_action_codegen.py` 生成的代码字符串（`await client.click(await client.find_element(...))`）无任何 exec 消费方。仓库中无位置注入 `client: AppiumRestClient` 变量。codegen + exec 间接层对 Appium 是纯冗余，且与"Appium 实际执行已是直接调 RestClient"的现状不符。
**Migration**：
- 删除 `src/mcp_server/appium_action_codegen.py`（125 行死代码）
- 修改 `action_codegen.py` `platform>0` 分支抛 `NotImplementedError`，不再委托 codegen
- 修改 `nl_tools_registry.py` 调用方走 `appium_executor.execute_intent` 异步路径
- 新建 `src/appium_server/appium_executor.py` 承接 intent→REST 调用逻辑（5 个 `_do_*` 分支）
- 更新 `appium_rest_client.py` 文件头注释（"被 appium_executor.py 直接调用"）
