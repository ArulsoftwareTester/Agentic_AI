# Appium 测试流程参考文档 Spec

## Why

Appium 集成的实现已经完成（5 个 spec delta 合并到 `add-appium-driver`，加上 `enhance-appium-llm-locator` 的 LLM 兜底），但缺少一份面向使用者的「测试流程 + 方法清单」参考文档。每次需要回顾 Appium 测试调用链、定位某个方法属于哪个模块、或排查失败分支时，都要打开多个源文件对照才能拼出全貌。本 spec 把分散在 6 个 Python 文件中的公开方法、调用顺序、失败兜底路径汇总为一份单一参考文档，便于后续排查问题、写测试用例、对接 CI/CD。

## What Changes

- **新建** `docs/appium-test-flow-reference.md`：单一参考文档，覆盖以下内容
  - 端到端测试流程图（从 C# Orchestrator 触发 → MCP 路由 → AppiumManager 取/建 session → AppiumExecutor 执行 intent → 结果回传）
  - 6 个模块的公开方法清单（方法名、签名、用途、所属文件）
  - intent action 与对应执行分支映射表（tap/input/scroll/swipe/find_element）
  - 元素定位策略链（accessibility_id → xpath → class_name → uiautomator/predicate → LLM 兜底）
  - Native↔WebView 上下文切换流程（pre_step_hook / post_step_hook / auto-revert）
  - 环境变量清单（APPIUM_SERVER_URL / ANDROID_HOME / IOS_WDA_PORT / APPIUM_APPS_DIR / APPIUM_MAX_SESSIONS / APPIUM_IDLE_TIMEOUT / OPENAI_API_BASE / OPENAI_API_KEY / OPENAI_API_VERSION）
  - 失败兜底路径与异常类型（AppiumRestError / LLMLocatorError / NotImplementedError）
- **不修改**任何源代码文件，仅产出文档
- **不重复**已有 `docs/appium-setup.md` 的 Appium Server 安装步骤，仅引用

## Impact

### Affected specs
- `add-appium-driver`（实现态真相之源，本文档复述其方法清单）
- `enhance-appium-llm-locator`（LLM 兜底路径，本文档复述其触发条件）
- `cleanup-appium-templates`（已删模板不再列出）

### Affected code
- 仅新增 `docs/appium-test-flow-reference.md` 一个文档文件
- 不修改 `src/appium_server/` 下任何 .py 文件

## ADDED Requirements

### Requirement: Appium 测试流程参考文档

系统 SHALL 在 `docs/appium-test-flow-reference.md` 提供一份独立文档，列出 Appium 测试全链路方法清单与调用顺序。

#### Scenario: 查阅方法清单
- **WHEN** 开发者打开 `docs/appium-test-flow-reference.md`
- **THEN** 应能看到 6 个模块（appium_rest_client / appium_manager / appium_executor / app_adapter / engine_self_healing_appium / llm_locator）的公开方法列表，每个方法注明签名、用途、所属文件路径

#### Scenario: 排查失败兜底路径
- **WHEN** 元素定位失败时
- **THEN** 文档应清晰说明 fallback 链执行顺序：规则链 accessibility_id → xpath → class_name → uiautomator/predicate_string → LLM 兜底 → 抛原规则链最后一项异常

#### Scenario: 编写新 intent
- **WHEN** 开发者需要新增 Appium 测试动作（如 long_press / drag）
- **THEN** 文档应说明在 `appium_executor.execute_intent` 的 dispatch 中新增分支 + 实现 `_do_xxx` 函数 + 在 RestClient 补充对应 REST endpoint 三步流程

## MODIFIED Requirements

无（本 spec 为纯增量文档，不修改既有 spec 的需求）

## REMOVED Requirements

无
