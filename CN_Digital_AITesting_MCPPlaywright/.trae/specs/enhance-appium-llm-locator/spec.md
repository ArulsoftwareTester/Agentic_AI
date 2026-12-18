# Enhance Appium LLM Locator Spec

## Why

当前 Appium 元素定位存在两个关键缺陷：
1. **selector 盲猜无兜底**：`intent.selector` 由 LLM 在 NL 阶段（无 UI 上下文）直接生成，`appium_executor.py` 直接用它调 `find_element`，失败时只能抛 `AppiumRestError` 返回 `{"success": False}`。
2. **`AppiumSelfHealingEngine` 定义但未启用**：`engine_self_healing_appium.py`（169 行纯规则回退）在仓库中仅在自身文件被引用，executor/manager 都未 import——整个 Appium 链路当前完全没有回退兜底。

应引入"现状 + 规则回退 + LLM 自修复"混合方案（方案 C）：90%+ 元素首次命中走快路径（零延迟零 token），失败时先按规则链回退（accessibility_id→xpath→class_name→uiautomator/predicate），仍失败再抓 `page_source` 喂 LLM 推断 selector 重试。同时顺手启用既有但废弃的 `AppiumSelfHealingEngine`。

## What Changes

### 新增 `AppiumRestClient.page_source()` async 方法
- 对应 Appium `/session/{sid}/source` 端点（W3C 标准端点）
- 返回 XML 字符串（Android UiAutomator2 输出 `<hierarchy>` XML，iOS XCUITest 输出 `<AppiumAUT>` XML）
- 参照现有 `screenshot()` 方法模式（`appium_rest_client.py:155-160`）

### 新建 LLM 推断辅助模块
- 新建 `src/appium_server/llm_locator.py`
- 提供 `async def infer_selector_from_page_source(intent: dict, page_source: str, platform: int) -> dict`
- 内部调用 AzureOpenAI（复用 `nl_converter.py:1716-1734` 三参数模式：`base_url` / `api_key` / `api_version`，模型 `gpt-5.2`）
- Prompt：传 intent（action + 期望 selector）+ page_source XML，要求返回严格 JSON `{"using": "<W3C using>", "value": "<定位表达式>", "confidence": 0-1}`
- 失败时抛 `LLMLocatorError`（被 engine 捕获回退到原异常）
- 环境变量复用 `OPENAI_API_BASE` / `OPENAI_API_KEY` / `OPENAI_API_VERSION`（`mcp_client.py:25-27` 已在用）
- LLM 调用参数：`max_completion_tokens=4096`、`temperature=0`、超时 15s（参照 `nl_converter.py:1729-1731`）

### 修改 `engine_self_healing_appium.py`
- 构造函数新增 `intent: dict` 参数（用于 LLM prompt）
- `try_locate` 末尾（规则链全部失败后）插入 LLM 兜底分支：
  1. 调 `await driver.page_source()` 抓 XML
  2. 调 `await llm_locator.infer_selector_from_page_source(intent, xml, platform)` 获取新 selector
  3. 用新 selector 调 `await driver.find_element(using=..., value=...)`
  4. 命中后写 `step["resolved_strategy"]`（已有机制 L149）供下次复用
- `try_locate` 改为 `async def`（当前若为同步需改）

### 修改 `appium_executor.py`
- 在 `_do_tap` / `_do_input` / `_do_find_element` 中把 `client.find_element` 包 try/except
- 捕获 `AppiumRestError`（status_code=404 / element not found）时：
  1. 构造 `AppiumSelfHealingEngine(client, platform, intent=intent)`
  2. 委托 `element_id = await engine.try_locate(original_using, original_value)`
  3. 命中后继续执行原 action（click / send_keys 等）
- 仍失败则保留原异常返回 `{"success": False, "error": ...}`

### 不变项
- `appium_rest_client.py` 其他 20 个 async 方法签名不变
- `appium_manager.py` session 池管理不变
- `app_adapter.py` 不变
- `action_codegen.py` / `nl_tools_registry.py` 不变（已在前一 spec 改造完毕）
- Playwright 路径不变
- C# 后端 / Web 前端 / 模板加载机制不变

## Impact

### Affected specs
- `add-appium-driver`（其 AppiumExecutor Requirement 被修改为含自修复）
- `deprecate-appium-codegen`（executor 主入口新增自修复委托分支）

### Affected code
- `c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\src\appium_server\appium_rest_client.py`（新增 page_source 方法）
- `c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\src\appium_server\llm_locator.py`（新建）
- `c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\src\appium_server\engine_self_healing_appium.py`（修改 try_locate 加 LLM 兜底）
- `c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\src\appium_server\appium_executor.py`（_do_* 包 try/except 委托 engine）

## ADDED Requirements

### Requirement: AppiumRestClient.page_source 异步方法
系统 SHALL 在 `AppiumRestClient` 提供 `async def page_source(self) -> str` 方法，对应 Appium `/session/{sid}/source` 端点，返回 UI XML 字符串。

#### Scenario: 成功获取 page source
- **WHEN** 调用 `xml = await client.page_source()`
- **THEN** 发送 `GET {base_url}/session/{sid}/source`
- **AND** 返回 XML 字符串（Android 为 `<hierarchy>...</hierarchy>`，iOS 为 `<AppiumAUT>...</AppiumAUT>`）

#### Scenario: session 失效
- **WHEN** session_id 已失效
- **THEN** 抛 `AppiumRestError(status_code=404, ...)`

### Requirement: LLM Locator 推断器
系统 SHALL 提供 `llm_locator.infer_selector_from_page_source(intent, page_source, platform)` async 函数，调用 AzureOpenAI 传 intent + page_source，返回严格 JSON `{"using": str, "value": str, "confidence": float}`。

#### Scenario: LLM 成功推断
- **WHEN** 调用 `result = await infer_selector_from_page_source({"action":"tap","selector":{"strategy":"accessibility_id","value":"login"}}, "<hierarchy>...</hierarchy>", platform=1)`
- **THEN** 调用 AzureOpenAI（base_url/api_key/api_version 三参数，模型 gpt-5.2）
- **AND** 传 intent + page_source XML 作 prompt
- **AND** 返回 `{"using": "xpath", "value": "//android.widget.Button[@text='Login']", "confidence": 0.92}`

#### Scenario: LLM 返回非 JSON
- **WHEN** LLM 返回非合法 JSON
- **THEN** 抛 `LLMLocatorError("invalid LLM response: <raw>")`

#### Scenario: AzureOpenAI 调用超时
- **WHEN** LLM 调用超过 15s
- **THEN** 抛 `LLMLocatorError("LLM timeout after 15s")`

### Requirement: AppiumSelfHealingEngine LLM 兜底
系统 SHALL 在 `AppiumSelfHealingEngine.try_locate` 规则链全部失败后，触发 LLM 兜底分支：抓 page_source → LLM 推断新 selector → 重试 find_element。

#### Scenario: 规则链命中（快路径）
- **WHEN** `try_locate(using="accessibility id", value="login")` 第一项命中
- **THEN** 不抓 page_source、不调 LLM
- **AND** 返回 element_id

#### Scenario: 规则链失败 → LLM 兜底命中
- **WHEN** 规则链 4 项全部抛 AppiumRestError
- **THEN** 调 `await driver.page_source()` 抓 XML
- **AND** 调 `await llm_locator.infer_selector_from_page_source(intent, xml, platform)` 获取新 selector
- **AND** 用新 selector 调 `await driver.find_element(using=..., value=...)`
- **AND** 命中后写 `step["resolved_strategy"]` 供下次复用
- **AND** 返回 element_id

#### Scenario: 规则链失败 + LLM 也失败
- **WHEN** 规则链失败 + LLM 兜底也失败（或抛 LLMLocatorError）
- **THEN** 抛原规则链最后一项的 AppiumRestError
- **AND** 不向上吞异常（让 executor 的 try/except 捕获）

### Requirement: AppiumExecutor 自修复委托
系统 SHALL 在 `appium_executor._do_tap` / `_do_input` / `_do_find_element` 中把 `client.find_element` 包 try/except，捕获 `AppiumRestError`（element not found）时委托 `AppiumSelfHealingEngine.try_locate` 重试。

#### Scenario: 首次命中（快路径）
- **WHEN** `await client.find_element(using=..., value=...)` 首次命中
- **THEN** 不构造 engine、不调自修复
- **AND** 继续执行 click / send_keys / is_displayed

#### Scenario: 首次失败 → 自修复命中
- **WHEN** `await client.find_element(...)` 抛 AppiumRestError
- **THEN** 构造 `AppiumSelfHealingEngine(client, platform, intent=intent)`
- **AND** 调 `element_id = await engine.try_locate(using, value)`
- **AND** 用新 element_id 继续执行原 action
- **AND** 返回 `{"success": True, "element_id": element_id, "fallback": "self_healing"}`

#### Scenario: 首次失败 + 自修复也失败
- **WHEN** 自修复也抛异常
- **THEN** 返回 `{"success": False, "error": "element not found + self_healing failed: <reason>"}`
- **AND** 不向上抛异常（避免破坏调度层）

## MODIFIED Requirements

### Requirement: AppiumSelfHealingEngine 启用
**原**：`engine_self_healing_appium.py` 定义 `AppiumSelfHealingEngine` 类但整个仓库无任何位置 import 它（孤儿类）。
**改**：`appium_executor._do_tap` / `_do_input` / `_do_find_element` 在捕获 `AppiumRestError` 时构造 `AppiumSelfHealingEngine(client, platform, intent=intent)` 并委托 `try_locate`。`try_locate` 改为 async，末尾新增 LLM 兜底分支。

## REMOVED Requirements

（无——本 spec 不删除任何需求，仅增强既有）
