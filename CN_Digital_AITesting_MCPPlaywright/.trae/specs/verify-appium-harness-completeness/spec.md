# Appium 适配 Harness 全链路完整性审计与补全 Spec

> Change-id: `verify-appium-harness-completeness`
> 关联 spec: adapt-appium-to-harness（Python 侧已实施并验证）、add-appium-driver（三仓集成基线）

## Why

Appium→Harness 适配的 Python 侧（CMP）已实施并全绿（131 harness 测试 + 36 appium_server 测试 + e2e 冒烟 5/5），C# 侧路由 plumbing 刚补全（ResolveTestPlatform + platform 五处 intent 注入 + StartUrl/NavigateRetry 守卫，build 0 error + SchemaSync 24 passed）。但**全链路仍存在断点**：UI 手工创建的 App 用例，前端 platform 值在 API 边界丢失（TestCaseEntity 无 Platform 属性、TestCaseService 不接收、CliRunBLL 不处理 Platform）——执行时 ResolveTestPlatform 只能解析出 0，App 用例被错误路由到 Playwright。需要一次三仓（Web 前端 / C# WebAPI / Python MCP）系统性完整性审计，把断点补全，保证 Web 与 App 用例都能被正确路由并完整执行。

## 现状事实锚点（审计基线）

| 环节 | 状态 | 证据 |
|---|---|---|
| Python MCP 路由+执行 | ✅ 全绿 | nl_tools_registry.py L1126-1140 platform 分流；131+36 测试通过；e2e demo 5/5 |
| C# 路由 plumbing | ✅ 已补全（未提交） | OrchestratorEngine.ResolveTestPlatform L1156；StepExecutor 5 处 intent 注入（L1903/L3527/L4009/L4553/L7560）；StartUrl 守卫 L2362；NavigateRetry 守卫 L2765 |
| UI 创建 App 用例持久化 | ❌ **断链** | 前端 createTestCase.tsx L313 platform 表单字段（5 选项，默认 0）；TestCaseEntity 无 Platform 属性；CliTriggerRunRequest.Platform 存在但 CliRunBLL 零引用 |
| C# 其他执行入口 | ⚠️ 未审计 | PostTestCaseToAIAgentJob 走 engine.ExecuteAsync（继承 plumbing ✅）；PrecheckRerunBLL / CliRunBLL 未确认 |
| Schema 同步 | ✅ | IntentHintSchema.Generated.cs 20 动作；SchemaSyncTests 24 passed |
| Web 前端展示 | ⚠️ 待核 | decodeActualResult.ts 含 5 个 appium 信号（L10-16）；编辑用例时 platform 回显/保留未核 |

## What Changes

- **核心修复（零 DB 加列，与 harness 载体约定一致）**：UI 创建/编辑 App 用例时，C# TestCaseService 接收前端 platform 字段，映射为载体值写入 TestStepComplete JSON 顶层 `"platform"` 键（"app"/"ios"），执行时既有 ResolveTestPlatform 无需改动即可正确路由。所有重写 TSC JSON 的代码路径（LLM 步骤重生成、引擎 L874-902 重编码等）必须保留该顶层键。
- **执行入口全覆盖**：审计 DirectRun / AutoJob / PrecheckRerun / CLI 四条执行入口的 platform 到达性；不可达的入口补齐或显式声明不支持。
- **前端闭环核验**：编辑用例时 platform 回显与保留；Appium 执行信号在前端结果展示正确解码。
- **Python 侧回归终验**：既有测试套件全绿 + e2e 冒烟，确认 C# 注入的 intent JSON platform 字段被 Python 正确消费（capabilities 空对象时 appium_manager 默认值可用）。

**不做什么（边界）**：不加 DB 列（沿用 harness 零加列决策）；不实现 iOS 真机适配的新能力（iOS 仅路由映射 3/4→2）；不量化 IntentHint 语义准确率（已知缺口，维持不阻塞标记）。

## Impact

- Affected specs: adapt-appium-to-harness（载体约定延续）、add-appium-driver（platform 字段契约落地）
- Affected code:
  - **Web**：createTestCase.tsx（payload 确认）、用例编辑回显
  - **C#**：TestCaseService/TestCaseController（platform 接收+持久化）、TSC 重写点保键、CliRunBLL（显式决策）、PrecheckRerunBLL（审计结论）
  - **Python CMP**：无需功能性改动；仅回归验证（appium_manager 默认 capabilities 审计确认）

## ADDED Requirements

### Requirement: UI 创建 App 用例的 platform 持久化
系统 SHALL 在用例创建/更新 API 中接收前端 `platform` 字段（0-4），按映射 0→不写（Web 默认）、1/2→`"app"`、3/4→`"ios"` 写入 TestStepComplete JSON 顶层 `"platform"` 键；不新增 DB 列。

#### Scenario: 创建 Android Native 用例
- **WHEN** 用户在 CreateTestCaseDrawer 选择 Android Native（platform=1）并提交
- **THEN** TestCaseEntity.TestStepComplete JSON 顶层含 `"platform": "app"`
- **AND** 执行时 OrchestratorEngine.ResolveTestPlatform 返回 1，Python MCP 路由到 Appium

#### Scenario: 编辑 Web 用例不受影响
- **WHEN** 用户创建/编辑 platform=0 的用例
- **THEN** TSC JSON 不写入 platform 键（或写 "web"），执行路由为 Playwright，行为与改动前一致

#### Scenario: TSC 重写保键
- **WHEN** 任一流程重写 TestStepComplete JSON（LLM 步骤重生成、引擎重编码等）
- **THEN** 原有顶层 `"platform"` 键被保留，不被静默丢弃

### Requirement: 执行入口 platform 到达性
四条执行入口（DirectRun / AutoJob / PrecheckRerun / CLI 批量跑）SHALL 全部使 platform 到达 OrchestratorEngine inputs["platform"]，或显式声明不支持 App 用例并给出可诊断的失败信息（拒绝静默走 Web 路由）。

#### Scenario: 入口审计矩阵
- **WHEN** 审计四条入口的调用链
- **THEN** 每条入口有明确结论：继承 plumbing / 需补齐（本 spec 内补齐）/ 显式不支持

### Requirement: 端到端回归验证
验收 SHALL 包含：C# build 0 error、SchemaSyncTests 全过（C# 对照不 skip）、Python appium_server + semantic_harness 测试全绿、e2e 冒烟（UI 语义层：TSC 带 platform 的用例经 ResolveTestPlatform → Python 路由 → fake server 执行成功）。
