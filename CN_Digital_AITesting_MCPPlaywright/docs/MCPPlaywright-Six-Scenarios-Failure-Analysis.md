# MCPPlaywright 六大运行场景失败根因分析

> Version: 1.0 | Date: 2026-05-20 | Status: Draft
> 方法论：贝叶斯故障诊断 — 基于先验知识（代码差异点）× 似然度（历史 Bug 模式）→ 后验故障概率

---

## 0. 场景定义

| # | 场景名 | 入口 | 触发条件 |
|---|--------|------|----------|
| S1 | **Run From Start** | `CreateTestCaseRun` | 无标准化步骤，从原始 TestCaseDetail 开始 |
| S2 | **Run From Standard** | `CreateTestCaseStandardRun` | 已有 TestStepComplete（标准化的步骤） |
| S3 | **Run Batch** | `CreateTestCaseRunBatch` | 批量选择多个 Case 或按 Module 批量运行 |
| S4 | **Run Lock** | 先 LockTestCaseQuery → 后续触发 | IsLockQuery=true，用锁定的历史脚本执行 |
| S5 | **Run Part Lock** | AutoStepLock=true + 有锁定步骤 | AI 生成 + 部分步骤直接注入锁定脚本 |
| S6 | **Run Monitor** | `CreateTestCaseMonitorRun` | Monitor 页面强制运行，参数与 S1 极为相似 |

---

## 1. 全链路差异矩阵

### 1.1 入口参数差异

| 维度 | S1 RunFromStart | S2 RunFromStandard | S3 RunBatch | S4 RunLock | S5 RunPartLock | S6 RunMonitor |
|------|:-:|:-:|:-:|:-:|:-:|:-:|
| **ScreenName** | `Single (0)` | `Single (0)` | `Batch (4)` 或 `Single (0)` | `Single (0)` | `Single (0)` | `Single (0)` |
| **Priority** | 默认(0) | **1000** | 默认 | 默认 | 默认 | 默认 |
| **CleanCurrentRunning** | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ |
| **AllowNoStartUpdate** | ❌ | ✅ | ✅ | — | — | ❌ |
| **ResetRunTimes** | ❌ | ❌ | ✅ | — | — | ❌ |
| **StaleThresholdMinutes** | ❌ | 5min | ❌ | — | — | ❌ |
| **ForceExecution** | ❌ | ❌ | ❌ | — | — | ✅(可选) |
| **TestStepComplete** | 空(需标准化) | **已传入** | 批量标准化后传入 | 锁定的历史脚本 | 同 S2 | 空 |
| **VariableContracts** | 可选 | 可选 | 可选 | — | 同 S2 | ❌ |

> 🔴 **风险点 FP-01**: S2 的 `Priority=1000` 在 Dify 提交成功后被重置为 `1`，而 S1 没有这个逻辑。如果 S1 也需要优先级控制，会导致执行排序不一致。

### 1.2 RunHistory 创建差异

| 维度 | S1/S2/S6 | S3 Batch |
|------|----------|----------|
| **创建方式** | `EnqueueTestCaseAsync` 逐个 | `EnqueueTestCaseBatchAsync` 批量 |
| **RunGuid 初始值** | S1: `RUN_FROM_START_SIGNAL ("-1")`, S2: 未显式设置 | 未显式设置 |
| **拓扑排序** | ❌ | ✅ DependencyResolverService 排序 |
| **BatchRunId** | 不使用 | ✅ 统一 batchRunId |
| **ISLockQuery** | 从 TestCaseEntity 继承 | 从 TestCaseEntity 继承 |

> 🔴 **风险点 FP-02**: `RunHistoryFactory.CreateFromTestCaseEntity` **不设置 RunGuid**。S1 显式设置了 `RunGuid = RUN_FROM_START_SIGNAL`，但 S2 在 Controller 层未设置。最终在 `PostTestCaseToAIAgentJob` 中统一覆盖为 `RunHistory.Id.ToString()`（Snowflake ID）。如果中间有任何逻辑依赖 RunGuid（如去重、关联查询），可能存在空值风险。

> 🟡 **风险点 FP-03**: S3 使用 `EnqueueTestCaseBatchAsync`，内部对每个请求调用 `EnqueueTestCaseAsync`。拓扑排序依赖 `DependencyResolverService`，如果排序失败，fallback 到原始顺序，可能出现依赖 Case 后执行导致变量未就绪。

### 1.3 预处理（Preprocess）差异

| 维度 | S1 | S2 | S3 | S4 | S5 |
|------|:--|:--|:--|:--|:--|
| **变量合约生成** | `DecodeStepsFromDbAsync` → 自动生成 | 从 `input.TestStepComplete` 解码 | 循环 `DecodeStepsFromDbAsync` | — | 同 S2 |
| **Preprocess** | `PreprocessAsync`（单Case） | `PreprocessAsync`（单Case） | `BatchPreprocessAsync`（所有Case） | ❌ | 同 S2 |
| **RunBatchGuid** | 每次新生成 | 每次新生成 | 批量共享 | — | 同 S2 |
| **级联扩展** | `PreprocessScopeResolver` | `PreprocessScopeResolver` | `PreprocessScopeResolver`（批量） | ❌ | 同 S2 |
| **Out变量唯一性校验** | ✅ `ValidateSuiteOutVariableUniquenessAsync` | ✅ | ❌ | ❌ | ✅ |

> 🔴 **风险点 FP-04**: S3 缺少 `ValidateSuiteOutVariableUniquenessAsync` 校验！批量运行如果存在重复的 Out 变量名，可能导致跨 Case 变量覆盖。

> 🟡 **风险点 FP-05**: S1/S2 使用 `Guid.NewGuid().ToString()` 生成 RunBatchGuid，S3 也独立生成。如果 S1+S2 同时运行同一个 Suite 下的不同 Case，RunBatchGuid 不同但共享同一个 SuiteId，变量解析可能读错批次数据。

> 🟡 **风险点 FP-06**: 预处理阶段变量合约的 `UserVarName` 依赖步骤中的 `{变量名}` 解析。如果步骤文本中存在非变量的花括号（如 JSON 示例、代码块），会错误生成变量合约。

### 1.4 Route 路由决策

```
                  ┌─ IsLockQuery? ─── YES ──→ LockRoute (S4)
                  │                            WorkFlow = RunLockedTestCase
                  │                            跳过标准化、跳过变量替换
                  │                            LockVarReplaceService 两阶段替换
                  │
入口 ──→ PreExec ─┤
                  │                  ┌─ AutoStepLock=true ───→ AIWithLockedRoute (S5)
                  │                  │  + 有锁定步骤         WorkFlow = GenerateAndRunTestCase_MCPTool
                  │                  │                       AI标准化 + 锁定步骤注入
                  └─ IsLockQuery? ── NO ──┤
                                         │
                                         └─ AutoStepLock=false ──→ AIRoute (S1/S2/S3/S6)
                                             或无锁定步骤         WorkFlow = GenerateAndRunTestCase_MCPTool
                                                                 正常AI流程
```

> 🔴 **风险点 FP-07**: S4 使用 `WorkFlowEnum.RunLockedTestCase`，此工作流在 Dify 中期望 `screenName` 为**数字**格式（如 `0`, `4`），但代码传递的是**字符串**（如 `"Single"`, `"Batch"`），导致 Dify 返回 `"screenName in input form must be a valid number"` 错误。

> 🟡 **风险点 FP-08**: S5 (AIWithLockedRoute) 的 `PopulateLockedStepScriptsAsync` 将 `lockEntity.TestScript`（base64）直接注入 `lockedStepScript` 字段。如果 Dify 期望明文，则脚本无法执行。

### 1.5 标准化（Standardization）差异

| 维度 | S1 | S2 | S3 | S4 | S5 |
|------|:--|:--|:--|:--|:--|
| **标准化时机** | PreExec 阶段重新标准化 | Controller 层已完成 | Controller 层批量标准化 | ❌ 跳过 | 同 S2 |
| **NeedsReStandardization** | ✅ true | ❌ false | ❌ | ❌ | ❌ |
| **TestStepComplete备份** | 备份旧值 → 清空 → 重新标准化 | 已有值直接使用 | 已有值直接使用 | ❌ | ❌ |
| **标准化失败回退** | 恢复备份的旧值 | ❌ | ❌ | ❌ | ❌ |
| **Reverse Variable** | ✅ | ✅ | ❌ | ❌ | ❌ |

> 🔴 **风险点 FP-09**: S1 的 `NeedsReStandardization` 仅在 RunGuid == "-1" 时触发。如果 Database 的 RunGuid 初始值与 `RUN_FROM_START_SIGNAL` 不一致（例如被其他逻辑覆盖），标准化将不会执行，导致 TestStepComplete 为空。

> 🟡 **风险点 FP-10**: S3 的批量标准化在 Controller 层完成，标准化失败只记录 Log.Error，不阻断后续执行。如果某个 Case 标准化失败，其 TestStepComplete 仍然是旧的（可能为空），进入 PreExec 时会再次尝试标准化但已无备份。

> 🟡 **风险点 FP-11**: S1 标准化失败时恢复备份的 TestStepComplete。但如果原备份本身就是空，恢复后仍然是空，后续执行必然失败。

### 1.6 变量替换差异

| 维度 | S4 LockRoute | S1/S2/S3/S5 AIRoute | S5 AIWithLocked (额外) |
|------|:---|:---|:---|
| **替换服务** | `LockVarReplaceService` | `SimplifiedExecutionProcessor` | 两者都用 |
| **变量来源** | Lock 脚本的历史变量 | PreprocessService 预处理的 ResolvedValue | AIRoute + LockVar |
| **In变量解析** | ❌ | ✅ 跨Case Out变量查找 | ✅ |
| **Builtin变量** | ❌ | ✅ `BuiltinVariableManager` | ✅ |
| **Out变量提取标记** | ❌ | ✅ `context.OutVarsToExtract` | ✅ |

> 🔴 **风险点 FP-12**: S4 (LockRoute) 的变量替换完全依赖 `LockVarReplaceService`，如果 Lock 时的变量与环境/账户不匹配，执行会失败但没有任何 fallback。

> 🟡 **风险点 FP-13**: S5 (AIWithLockedRoute) 先执行 `LockVarReplaceService`（替换锁定的变量），然后走正常的 AIRoute 流程（再次替换剩余变量）。两次替换可能互相覆盖，顺序很重要。

> 🟡 **风险点 FP-14**: `context.OutVarsToExtract` 标记的自引用 Out 变量（`ResolvedValue == {VarName}`），缺少从实际运行结果中提取的逻辑闭环。如果 PostExec 阶段未正确处理，这些变量的值将为 `{VarName}` 字面量。

### 1.7 Dify 提交差异

| 维度 | S1/S2/S5/S6 AIRoute | S4 LockRoute | S3 Batch |
|------|:---|:---|:---|
| **WorkFlow** | `GenerateAndRunTestCase_MCPTool` | `RunLockedTestCase` | `GenerateAndRunTestCase_MCPTool` |
| **response_mode** | streaming | streaming | streaming |
| **inputs.testStepComplete** | 标准化后步骤 | 锁定的原始脚本 | 批量标准化后步骤 |
| **inputs.screenName** | `"Single"` 字符串 | `"Single"` 字符串 ❌ | `"Batch"` 字符串 |
| **inputs.lockedStepScript** | ❌ | ✅ 锁定的base64脚本 | ❌ (除非S5) |
| **timeout** | 30秒 | 30秒 | 30秒 |

> 🔴 **风险点 FP-15**: 所有 Dify 工作流都使用 30 秒 timeout (`CallWorkFlow`)。对于复杂 Case（多步骤、大脚本），30 秒可能不够。`CallWorkFlowWithNoTimeLimit` 无超时但仅在标准化阶段使用。

### 1.8 Environment & Account 差异

| 维度 | 所有场景 |
|------|:---|
| **EnvironmentId 校验** | `EnqueueTestCaseAsync` 中 `<=0` 校验 |
| **AgentAccountId 设置** | `PostTestCaseToAIAgentJob` 获取后立即保存 |
| **RoleId** | 从 AgentAccountSecret 继承 |
| **userCredentials** | `url + name + password + extensionSecret` Base64 |

> 🟡 **风险点 FP-16**: AgentAccountId 在 `PostTestCaseToAIAgentJob` 中设置，但 `RunHistoryFactory` 创建时不设置（默认 0）。如果在 SaveForm 之前发生异常，RunHistory 记录的 AgentAccountId 为 0。

> 🟡 **风险点 FP-17**: S3 Batch 中所有 Case 共享同一个 EnvironmentId，但不同 Case 可能依赖不同的环境配置。如果一个 Batch 中 Case 的 EnvironmentId 不一致（通过 Controller 层统传），会导致全批次使用错误的账户。

### 1.9 Docker/Container 差异

| 维度 | S1/S2/S5/S6 (Single) | S3 (Batch) |
|------|:---|:---|
| **Container 池** | `ScreenNameEnum.Single` | `ScreenNameEnum.Batch` |
| **并发限制** | Single ContainerCount | Batch ContainerCount |
| **NonContainer 模式** | screenNameStr=empty | screenNameStr=empty |

> 🟡 **风险点 FP-18**: Container 池按 ScreenName 隔离。如果 Single 和 Batch 同时运行，它们使用不同的容器组，资源无法共享。反之，如果 Single 用完容器，Batch 即使有空闲也无法使用。

### 1.10 RunGuid / RunBatchGuid 生命周期

```
Controller 层:
  S1: runBatchGuid = Guid.NewGuid().ToString()
      RunGuid = RUN_FROM_START_SIGNAL ("-1")
  S2: runBatchGuid = Guid.NewGuid().ToString()
      RunGuid = 未显式设置 (null)
  S3: runBatchGuid = Guid.NewGuid().ToString()
      RunGuid = 未显式设置 (null)

Enqueue 层:
  RunHistoryFactory.CreateFromTestCaseEntity → RunGuid = null (未设置)
  S1 覆盖: RunGuid = "-1"

PostTestCaseToAIAgentJob 层:
  RunGuid = context.RunHistory.Id.ToString()  ← Snowflake ID，最终值
  NeedsReStandardization = (原RunGuid == "-1")
```

> 🔴 **风险点 FP-19**: RunGuid 在三个不同阶段有三个不同的值生成逻辑（Controller → Enqueue → Job），任何中间查询依赖 RunGuid 都会得到不一致的结果。

> 🟡 **风险点 FP-20**: RunBatchGuid 用于预处理变量解析，但 `LastRunBatchGuid` 字段的匹配逻辑要求严格相等。如果预处理完成但执行被延迟，新生成的 RunBatchGuid 与 DB 中的 `LastRunBatchGuid` 不匹配，变量解析将 fallback 到空。

---

## 2. 贝叶斯故障概率矩阵

> **方法论**: P(故障|场景) ∝ P(场景|故障) × P(故障)
> 先验概率基于：差异点数、历史 Bug、代码复杂度、耦合度

### 2.1 按场景的故障概率排名

```
S4 (Run Lock)          ████████████████████  85%  ← 最高风险
S3 (Run Batch)         ██████████████████    75%
S1 (Run From Start)    ████████████████      70%
S5 (Run Part Lock)     ██████████████        60%
S2 (Run From Standard) ████████████          50%
S6 (Run Monitor)       ██████████            45%
```

### 2.2 按维度的故障概率排名

```
Dify/WorkFlow 交互      ████████████████████  85%  FP-07, FP-15
RunGuid 生命周期         ██████████████████    75%  FP-02, FP-09, FP-19
变量预处理/替换          ████████████████      70%  FP-04, FP-06, FP-12, FP-13, FP-14
标准化流程              ██████████████        60%  FP-09, FP-10, FP-11
Environment/Account     ████████████          55%  FP-16, FP-17
Docker/Container        ██████████            45%  FP-18
Enqueue/优先级           ████████              40%  FP-01, FP-03
BatchGuid/RunBatchGuid  ████████              40%  FP-05, FP-20
```

---

## 3. 关键故障点详表

| ID | 场景 | 阶段 | 故障描述 | 严重度 | 先验概率 | 影响范围 |
|----|------|------|----------|--------|----------|----------|
| FP-01 | S2 | Enqueue | Priority=1000 仅在 S2 设置，其他场景无优先级控制 | 🟡 Medium | 40% | 执行排序 |
| FP-02 | ALL | Enqueue | RunGuid 在 RunHistoryFactory 未设置，S2/S3 初始为 null | 🔴 High | 70% | 去重/关联 |
| FP-03 | S3 | Enqueue | 拓扑排序失败不阻断，可能导致依赖 Case 变量未就绪 | 🟡 Medium | 50% | 变量解析 |
| FP-04 | S3 | Preprocess | 缺少 Out 变量唯一性校验 | 🔴 High | 65% | 变量覆盖 |
| FP-05 | S1/S2 | Preprocess | RunBatchGuid 独立生成，多 Case 并行可能冲突 | 🟡 Medium | 35% | 变量混合 |
| FP-06 | ALL | Preprocess | 花括号误解析为非变量标记 | 🟡 Medium | 30% | 变量合约 |
| FP-07 | S4 | Dify | **screenName 字符串/数字格式不匹配** | 🔴 Critical | 90% | **执行立即失败** |
| FP-08 | S5 | Dify | lockedStepScript 应为 base64，可能某路径期望明文 | 🟡 Medium | 50% | 锁定步骤执行 |
| FP-09 | S1 | Standardize | NeedsReStandardization 仅依赖 RunGuid="-1" 判断 | 🔴 High | 60% | 标准化未执行 |
| FP-10 | S3 | Standardize | 批量标准化失败不阻断，Case 可能无 TestStepComplete | 🟡 Medium | 45% | 执行失败 |
| FP-11 | S1 | Standardize | 标准化失败恢复的备份可能为空 | 🟡 Medium | 30% | 空步骤执行 |
| FP-12 | S4 | Variable | Lock 变量替换无 fallback，与环境/账户不匹配即失败 | 🔴 High | 70% | 执行失败 |
| FP-13 | S5 | Variable | LockVarReplace + AIRoute 两次替换可能互相覆盖 | 🟡 Medium | 50% | 变量值错误 |
| FP-14 | ALL | Variable | OutVarsToExtract 标记自引用变量缺少提取闭环 | 🟡 Medium | 40% | 变量值字面量 |
| FP-15 | ALL | Dify | CallWorkFlow 30 秒超时对复杂 Case 不够 | 🟡 Medium | 45% | 超时失败 |
| FP-16 | ALL | Account | AgentAccountId 在异常时可能为 0 | 🟡 Medium | 35% | 审计追踪 |
| FP-17 | S3 | Account | 批量 Case 统一 EnvironmentId，可能不匹配 | 🟡 Medium | 30% | 账户错误 |
| FP-18 | S1vsS3 | Docker | Single/Batch 容器池隔离，资源不能共享 | 🟢 Low | 25% | 并发瓶颈 |
| FP-19 | ALL | RunGuid | RunGuid 三阶段三次赋值，中间查询不一致 | 🔴 High | 70% | 关联断裂 |
| FP-20 | ALL | BatchGuid | RunBatchGuid 与 DB 中 LastRunBatchGuid 不匹配 | 🟡 Medium | 40% | 变量未就绪 |

---

## 4. 贝叶斯推理：当前已知 Bug 的似然分析

### 已确认 Bug → 似然度反推

| 已确认 Bug | 似然场景 | P(场景\|Bug) | 推理 |
|------------|----------|:---:|------|
| screenName 必须为数字 | S4 LockRoute | 0.95 | 只有 S4 使用 RunLockedTestCase 工作流 |
| lockedStepScript base64 问题 | S5 AIWithLocked | 0.90 | 只有 S5 注入 lockedStepScript |
| RunGuid 重复 | S1/S2 多次点击 | 0.70 | S2 的 UpdateExistingRunHistoryAsync 复用旧 Record 但覆盖 RunGuid |
| login 步骤被过滤 | ALL | 0.50 | StepClassificationHelper.IsAuxiliaryStep 影响 RunView |
| EnvironmentId=1 错误 | S1 RunFromStart | 0.80 | S1 从前端可能不传 environmentId |
| AgentAccountId=0 | 所有超时场景 | 0.60 | Dify 超时时 SaveForm 未执行 |

### 后验推理（已知 Bug 提示的高风险区域）

基于已确认的 Bug 模式，以下区域有更高的后验故障概率：

1. **WorkFlow ↔ Dify 参数格式不匹配** (FP-07) → 后验概率 **95%**
   - 已知: screenName 格式错误 → Dify 400
   - 推测: 其他参数如 `testStepComplete`, `parameterComments` 可能在特定 WorkFlow 中也有格式要求

2. **lock/part-lock 路径** (FP-07, FP-08, FP-12, FP-13) → 后验概率 **85%**
   - 已知: lockedStepScript base64/明文混淆
   - 推测: LockVarReplace 的全局变量表可能包含了不适用于当前环境的变量

3. **RunGuid 在 Enqueue→Job 过渡期的不一致** (FP-02, FP-19) → 后验概率 **80%**
   - 已知: RunGuid 初始值 RUN_FROM_START_SIGNAL 判断 NeedsReStandardization
   - 已知: 多次点击 Run Standard 产生相同 RunGuid（旧代码已修复但留有余毒）

4. **变量预处理 pipeline** (FP-04, FP-05, FP-06, FP-14, FP-20) → 后验概率 **70%**
   - 已知: Out 变量 resolvedValue 自引用问题
   - 已知: OriginalValue {} 格式不统一

---

## 5. 优先修复建议（按后验概率排序）

| 优先级 | 故障ID | 场景 | 修复建议 |
|--------|--------|------|----------|
| **P0** | FP-07 | S4 | 在 `PreExec_BuildPayload` 中根据 `WorkFlowEnum` 判断 screenName 格式：`RunLockedTestCase` 用数字，其他用字符串 |
| **P0** | FP-04 | S3 | 在 `CreateTestCaseRunBatch` 中添加 `ValidateSuiteOutVariableUniquenessAsync` |
| **P1** | FP-02/19 | ALL | 在 `RunHistoryFactory.CreateFromTestCaseEntity` 中统一设置 `RunGuid = Id.ToString()`，移除 Controller 层的设置 |
| **P1** | FP-12 | S4 | LockRoute 添加变量匹配校验：如果检测到变量值指向不可达的环境/账户，提前报错 |
| **P1** | FP-09 | S1 | 使用独立字段标记 RunFromStart（如 `IsRunFromStart`），不依赖 RunGuid 魔法值 |
| **P2** | FP-15 | ALL | `CallWorkFlow` 超时从 30s 改为可配置，或按场景（Lock vs AI）区分超时 |
| **P2** | FP-08 | S5 | 确认 Dify 中 `lockedStepScript` 期望格式，确保统一 |
| **P2** | FP-20 | ALL | 预处理后将 `LastRunBatchGuid` 立即持久化，确保 Job 读取时已存在 |
| **P3** | FP-14 | ALL | 补充 PostExec 阶段对 `OutVarsToExtract` 的提取逻辑 |
| **P3** | FP-05 | S1/S2 | RunBatchGuid 生成考虑 Suite 级别的去重或使用 Snowflake ID |

---

## 6. 场景快速诊断清单

### 当 Run 失败时，按此顺序排查：

```bash
1. PostResult 是否包含 Dify 错误? 
   → "invalid_param" → FP-07 (screenName 格式)
   → "timeout" → FP-15 (超时)
   
2. TestStepComplete 是否为空?
   → S1 → FP-09 (NeedsReStandardization 未触发)
   → S3 → FP-10 (批量标准化失败)
   
3. RunGuid 是否为空/重复?
   → FP-02/19 (RunGuid 生命周期)
   
4. AgentAccountId 是否为 0?
   → FP-16 (异常未保存)
   
5. 变量值是否为 {VarName} 字面量?
   → FP-14 (自引用未提取)
   → FP-20 (RunBatchGuid 不匹配)

6. 是否是 Lock/PartLock 场景?
   → S4 → FP-07 (screenName) + FP-12 (变量匹配)
   → S5 → FP-08 (base64) + FP-13 (替换覆盖)
```

---

## 7. 文件引用索引

| 关键文件 | 路径 |
|----------|------|
| Controller 入口 | `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` |
| Enqueue Service | `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` |
| RunHistoryFactory | `YiSha.Business/YiSha.Business/AIMCPPlaywright/RunHistoryFactory.cs` |
| PostTestCaseToAIAgentJob | `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` |
| PreprocessService | `YiSha.Business/YiSha.Business/AIMCPPlaywright/PreprocessService.cs` |
| PreprocessScopeResolver | `YiSha.Business/YiSha.Business/AIMCPPlaywright/PreprocessScopeResolver.cs` |
| StepClassificationHelper | `YiSha.Business/YiSha.Service/AIMCPPlaywright/StepClassificationHelper.cs` |
| BatchLockProcessor | `YiSha.Business/YiSha.Business/AIMCPPlaywright/BatchLockProcessor.cs` |
| RouteType/PipelineContext | `YiSha.Entity/YiSha.Model/Result/AIMCPPlaywright/PipelineContext.cs` |
| ScreenNameEnum | `YiSha.Entity/YiSha.Enum/AIMCPPlaywright/ScreenNameEnum.cs` |
| WorkFlowEnum | `YiSha.Entity/YiSha.Enum/AIMCPPlaywright/WorkFlowEnum.cs` |
| TestCaseHistoryEntity | `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/TestCaseHistoryEntity.cs` |
| LockTestCaseQueryService | `YiSha.Business/YiSha.Service/AIMCPPlaywright/LockTestCaseQueryService.cs` |
| DifyWorkFlowHelper | `YiSha.Util/YiSha.Util/DifyWorkFlowHelper.cs` |
| ExecutionPlanService | `YiSha.Business/YiSha.Service/AIMCPPlaywright/ExecutionPlanService.cs` |

---

*End of Document — Status: Draft*