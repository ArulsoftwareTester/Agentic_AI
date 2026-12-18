# Appium 适配三原则符合性审查 Spec（audit-appium-harness-conformance）

## Why

Appium→Harness 适配已交付（Python 侧 `adapt-appium-to-harness`、C#/前端侧 `verify-appium-harness-completeness` 均已完结）。用户提出三条架构级验收原则，需要对已交付代码做一次系统性符合性审查：

1. **定义符合**：新增的 Appium app 测试符合 harness 的定义，并完整配合 harness pipeline 的执行
2. **过程同构**：App 测试用例的执行过程与 Web 测试用例相同——该有的环节都相同，Appium 只是平行的另一个执行渠道
3. **横向扩展**：既有功能不变，Appium app 测试只是在已有框架结构上横向扩展出来的一个服务

本 spec 为**只读审计**：不修改任何生产代码，产出证据化裁决报告；若发现缺口，仅分级记录（已接受的已知缺口 vs 需后续修复缺口），修复由后续 spec 决策。

## What Changes

- **纯审计（只读）**，零源码改动
- 产出三原则逐条裁决（conformant / partial / gap），每条附 file:line 证据锚点
- 产出 17-stage 逐 stage 对照表（app case 行为 = web 同构 或 显式跳过+理由）
- 缺口分级清单（如发现）

## Impact

### Affected specs
- `adapt-appium-to-harness`（Python 侧交付物，审计对象）
- `verify-appium-harness-completeness`（C#/前端交付物，审计对象）
- `compare-web-appium-unification`（17-stage 表骨架来源，其"预判"列在本审计中替换为"已交付现实"）

### Affected code（只读分析对象）
- CMP：`scripts/semantic_harness/`（run_pipeline STAGE_ORDER 17 stage、case_importer、appium_census / appium_dry_run / appium_intent_adapter / appium_connectivity_precheck、standardize mobile prompt）
- MCP：`src/mcp_server/nl_tools_registry.py`（platform 路由 L1126 区域）、appium_executor、intent_models.py
- C#：OrchestratorEngine / TestPlatformHelper / OrchestratorStepExecutor（intent 注入 ×5 + 双守卫）/ PrecheckRerunBLL / WriteBackBLL / TestStepSaveMergeHelper
- 前端：createTestCase.tsx / TestSuite.tsx / decodeActualResult.ts

## ADDED Requirements

### Requirement: 原则 1 — Harness 定义符合性

App 用例（case JSON）SHALL 满足 harness 的 case 定义契约（顶层 platform 字段 + StartUrl `app://` 兜底双载体、IntentHints 20 ActionLiteral 含 6 个 mobile 动作、Appium locator envelope `target.value={"strategy","value"}` + 5 字段 DB envelope），且 17-stage pipeline 的每个 stage SHALL 对 App 用例有明确定义的行为（平台适配执行、平台无关复用、或显式跳过+文档化理由），不允许静默吞没。

#### Scenario: App 用例全流水线行为可追溯
- **WHEN** 一个 platform="app" 的 case 走 census→…→auto_execute 全链
- **THEN** 每个 stage 产出与 Web 用例同构的产物，或该 stage 有明确跳过理由（附代码证据），无任何 stage 静默按 Web 语义处理

#### Scenario: 契约三端一致
- **WHEN** 对照 CMP 生成端（case_importer/intent_models.py）、C# 解析端（TestPlatformHelper/IntentHintSchema.Generated.cs）、MCP 路由端（nl_tools_registry.py）
- **THEN** platform 判定与 ActionLiteral 集合三端语义一致（IntentHintSchemaTests 全绿为证）

### Requirement: 原则 2 — 执行过程同构（平行渠道）

App 用例执行 SHALL 复用与 Web 用例相同的编排骨架（相同执行入口 → 相同 stage/phase 序列 → 相同结果解析/回写/历史产物路径），差异 SHALL 仅收敛在执行渠道层（Playwright page_executor vs Appium executor），不得出现仅 App 或仅 Web 独有的编排环节。

#### Scenario: 环节对照无缺失
- **WHEN** 逐环节对照 Web 与 App 用例的执行链（入口→引擎编排→步骤执行→结果解析→回写/历史）
- **THEN** 两链环节一一对应，差异点全部落在"执行渠道"单一层，且每处差异附证据

#### Scenario: 渠道路由对称
- **WHEN** 审查 C# 引擎 5 处 intent 注入与 MCP nl_tools_registry 路由
- **THEN** Web/App 走同一套代码路径，platform 仅是路由参数（>0→Appium，=0→Playwright），接口签名同构

### Requirement: 原则 3 — 横向扩展零回归

Appium 适配 SHALL 为纯增量：Web 用例默认行为、既有 API 契约、DB schema（零加列）、默认代码路径 SHALL 与适配前一致；所有平台分叉点 SHALL 有显式守卫（platform>0 / is_app_case 才走 App 分支），platform=0 时全链行为与适配前 diff=0。

#### Scenario: 分叉点守卫完备
- **WHEN** 清单化全部平台分叉点（CMP 五处分流 + C# 引擎守卫 + intent 注入 + PrecheckRerun + 前端 payload）
- **THEN** 每处分叉均有显式判定，无隐式平台假设，无未守卫的 App 泄漏路径

#### Scenario: Web 默认路径不变
- **WHEN** 追踪 platform=0 / 无 platform 字段的用例全链
- **THEN** 与适配前行为逐点一致（不注入 intent platform、Playwright 路由、预导航/NavigateRetry 照常、PrecheckRerun 走 Web 预检），既有测试全绿

## 审计方法（约束）

- 逐 stage 对照：以 `run_pipeline.py STAGE_ORDER` 17 stage 为骨架，逐 stage 记录 app case 实际行为 + 证据
- 逐分叉点审查：穷举分叉点清单，验证守卫显式性
- 回归面审查：platform=0 路径逐点论证 + 引用/补跑既有测试证据
- 诚实标注：证据可核验的才标 conformant；无法核验的标 gap 并说明验证手段缺失原因（对齐用户 review 风格：低置信度要诚实标注，不硬撑结论）
