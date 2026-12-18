# 两阶段变量架构 Spec

> 版本: 8.0 | 日期: 2026-05-19 | 状态: Design Review (Round 8 - V3.0 Unified Three-Phase Architecture)

---

## 〇、核心原则（v3.0 修订）

```
┌──────────────────────────────────────────────────────────────────────────────┐
│  铁律1: 预处理只跟 Run 绑定，没有 Run 就没有预处理                            │
│  铁律2: TestStepComplete/GenPhase_TestScript 是模板，运行时变量替换永远不修改    │
│         - TestCaseEntity.TestStepComplete → 主表模板（人工Save编辑可修改）      │
│         - TestCaseRunHistoryEntity.TestStepComplete → 运行时快照（人工Save编辑可修改）│
│         - LockTestCaseQueryEntity.GenPhase_TestScript → Lock脚本模板（不被替换修改）│
│         ⚠️ 人工Save编辑是TestStepComplete的唯一合法写入路径                    │
│         运行时变量替换结果写入：PreExecContext.TestStepComplete(非Lock,内存) 或 │
│                             LockTestCaseQueryEntity.TestScript(Lock,写DB)   │
│  铁律3: 所有 {XXX} 都是 {UserVarName}，统一走 ResolvedValue                 │
│  铁律4: Global Variable 页面只读，不允许修改/Reset/加临时变量                 │
│  铁律5: AI Agent 不会动态产出 Out 变量，Out 值在预处理时确定                  │
│  铁律6: WriteBack 后步骤变化 → 必须走 Run From Start                         │
│  铁律7: PostExec 禁止写入 ResolvedValue，禁止回写变量池，禁止更新 LastRunGuid │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 〇-A、V3.0 Unified Three-Phase Architecture — Architect Tips

> **Architect Tip**: The system evolves from a two-phase (Preprocess → Execute) model to a **four-phase** model with clear boundaries: **Edit → PreExec → Exec → PostExec**. Each phase has strict data-flow constraints — data may only flow forward, never backward. This eliminates side-effects, race conditions, and implicit state mutations that plagued the earlier design.

### 0A.1 Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     V3.0 Unified Three-Phase Architecture                   │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │          Phase 0: Edit Stage (Variable Contract Definition)         │   │
│  │  └── Stores facts only: UserVarName, In/Out, OriginalValue,        │   │
│  │      ContainsBuiltin                                                │   │
│  │  └── No value computation, no RunGuid generation                    │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                        │
│                                    ▼                                        │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │          Phase 1: PreExec (Pre-processing + Variable Resolution)    │   │
│  │                                                                       │   │
│  │  ┌─────────────────────────────────────────────────────────────┐     │   │
│  │  │ 1. Variable Pre-processing (Core)                            │     │   │
│  │  │    ├── Generate RunGuid                                      │     │   │
│  │  │    ├── Collect all VariableContracts                         │     │   │
│  │  │    ├── Sort: Out before In, supports cross-Case dependency   │     │   │
│  │  │    ├── Out variables: template resolution (builtin + var     │     │   │
│  │  │    │   reference) → ResolvedValue                            │     │   │
│  │  │    ├── In variables: take ResolvedValue from resolved Out    │     │   │
│  │  │    └── Produce ResolvedValueMap (RunGuid → VarName → Value)  │     │   │
│  │  └─────────────────────────────────────────────────────────────┘     │   │
│  │                                    │                                  │   │
│  │  ┌─────────────────────────────────────────────────────────────┐     │   │
│  │  │ 2. Execution Pre-processing (Existing)                       │     │   │
│  │  │    ├── Route resolution (PreExec_ResolveRoute)               │     │   │
│  │  │    ├── Step standardization (PreExec_StandardizeSteps)       │     │   │
│  │  │    ├── Variable replacement (PreExec_ReplaceVariables)       │     │   │
│  │  │    │   └── Replace {UserVarName} using ResolvedValueMap      │     │   │
│  │  │    ├── Payload construction (PreExec_BuildPayload)           │     │   │
│  │  │    └── Workflow submission (PreExec_SubmitWorkflow)           │     │   │
│  │  └─────────────────────────────────────────────────────────────┘     │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                        │
│                                    ▼                                        │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │          Phase 2: Exec (Dify Workflow Execution)                    │   │
│  │                                                                       │   │
│  │  ┌─────────────────────────────────────────────────────────────┐     │   │
│  │  │ Step Execution (OneForma_MCPPlayRunner)                      │     │   │
│  │  │    ├── Login (login_Oneforma)                                │     │   │
│  │  │    ├── Step parsing (StructuredArray + LLM)                  │     │   │
│  │  │    ├── MCP invocation (Agent - FunctionCalling)              │     │   │
│  │  │    ├── Script generation (AIGeneratePlaywright)              │     │   │
│  │  │    ├── Script execution (execute_script)                     │     │   │
│  │  │    └── Result processing (Processing execution results)      │     │   │
│  │  └─────────────────────────────────────────────────────────────┘     │   │
│  │                                                                       │   │
│  │  ⚠️ Variable replacement is completed in PreExec.                    │   │
│  │  Exec phase only consumes the already-replaced values.               │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                        │
│                                    ▼                                        │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │          Phase 3: PostExec (Post-processing)                        │   │
│  │                                                                       │   │
│  │  ┌─────────────────────────────────────────────────────────────┐     │   │
│  │  │ 1. Execution Post-processing (Existing)                      │     │   │
│  │  │    ├── Generate phase test script (GenerateGenPhaseTestScript)│    │   │
│  │  │    ├── Restore MCP info (PostExec_RestoreMCPInfoFromLock)    │     │   │
│  │  │    ├── Generate locked step results                          │     │   │
│  │  │    │   (PostExec_GenerateLockedStepResults)                  │     │   │
│  │  │    ├── Auto-lock PASS steps (PostExec_AutoLockSteps)         │     │   │
│  │  │    ├── Detect failure pattern (PostExec_DetectFailurePattern)│     │   │
│  │  │    └── Zombie detection (PostExec_ZombieDetection)           │     │   │
│  │  └─────────────────────────────────────────────────────────────┘     │   │
│  │                                    │                                  │   │
│  │  ┌─────────────────────────────────────────────────────────────┐     │   │
│  │  │ 2. Variable Writeback Compliance Constraints                 │     │   │
│  │  │    ├── ❌ FORBIDDEN: PostExec writes ResolvedValue           │     │   │
│  │  │    ├── ❌ FORBIDDEN: WriteOutVariablesToVariablePoolAsync    │     │   │
│  │  │    ├── ❌ FORBIDDEN: Update LastRunGuid                      │     │   │
│  │  │    └── ✅ ALLOWED:  WriteBack solidify step (user-initiated) │     │   │
│  │  └─────────────────────────────────────────────────────────────┘     │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 0A.2 Phase Boundary Rules — Architect Tips

> **Architect Tip #1 — Phase 0 is declarative, never imperative.** The Edit stage stores *what* the user intends (variable names, directions, original templates), never *how* it should be computed. If you find yourself writing logic that calculates a value during Edit, you are violating the phase boundary. Move that logic to PreExec.

> **Architect Tip #2 — PreExec is the single source of truth for ResolvedValue.** Only PreExec may write `ResolvedValue` and `LastRunGuid` to `TestCaseVariableEntity`. No other phase — not Exec, not PostExec, not a background Job callback — may overwrite these fields. This eliminates the multi-writer race condition identified by Architect 1 (§十七).

> **Architect Tip #3 — Exec is a pure consumer.** The Exec phase receives fully-resolved payloads from PreExec. It does not query the variable table, does not call `BuiltinVariableManager`, and does not invoke `ResolveInputVariablesAsync`. Any variable-related computation in Exec is a design violation. If Exec needs a value, PreExec should have already placed it in the payload.

> **Architect Tip #4 — PostExec is read-only with respect to variables.** PostExec may observe execution results, generate GenPhase_TestScript, auto-lock steps, and detect failures — but it must never mutate `ResolvedValue`, `LastRunGuid`, or the variable pool. The only exception is user-initiated WriteBack (solidify step), which is an explicit, auditable action — not an automatic side-effect.

> **Architect Tip #5 — Data flows forward only.** The phase sequence is Edit → PreExec → Exec → PostExec. Data produced in a later phase must never flow back to an earlier phase's storage. Specifically:
> - PostExec must not write to `TestCaseVariableEntity.ResolvedValue` (that belongs to PreExec)
> - Exec must not write to `TestCaseRunHistoryEntity.TestStepComplete` (that belongs to Edit/Save)
> - PreExec must not modify `TestCaseEntity.TestStepComplete` (that belongs to Edit/Save)
>
> This unidirectional flow is the architectural invariant that makes the system predictable and debuggable.

### 0A.3 Phase-to-Code Mapping

| Phase | Entry Point | Key Classes | Writes To | Reads From |
|-------|-------------|-------------|-----------|------------|
| **Phase 0: Edit** | `SaveVariableContracts`, `SyncVariablesFromSteps` | `TestCaseVariableService`, `TestCaseVariableManager` | `TestCaseVariableEntity` (UserVarName, ContractType, OriginalValue, ContainsBuiltin, BuiltinExpression) | `TestCaseEntity.TestStepComplete` (step parsing) |
| **Phase 1: PreExec** | `PreprocessAsync`, `BatchPreprocessAsync` | `PreprocessService`, `PreprocessScopeResolver`, `DependencyResolverService`, `BuiltinVariableManager` | `TestCaseVariableEntity` (ResolvedValue, LastRunGuid), `PreExecContext` (TestStepComplete, payload) | `TestCaseVariableEntity` (contracts), `TestCaseRunHistoryEntity` (step template) |
| **Phase 2: Exec** | `PostTestCaseToAIAgentJob`, `OneForma_MCPPlayRunner` | `SimplifiedExecutionProcessor`, `LockVariableReplacementService` | `TestCaseRunResultEntity` (execution results, via AI Agent callback) | `PreExecContext` (resolved payload), `LockTestCaseQueryEntity.GenPhase_TestScript` (Lock mode) |
| **Phase 3: PostExec** | `UpdateTestCaseRunResultToBatchDetailJob`, `BatchLockProcessor` | `GenPhaseProcessor`, `BatchLockProcessor`, `DebugInfoBLL` | `TestCaseRunResultEntity.GenPhase_TestScript`, `LockTestCaseQueryEntity` (auto-lock), `DebugInfoEntity` | `TestCaseRunResultEntity` (execution results), `TestCaseVariableEntity` (variable names for reverse replacement) |

### 0A.4 Phase Boundary Enforcement Checklist

> **Architect Tip #6 — Every code review must verify phase boundaries.** Use this checklist when reviewing any change that touches variable or execution logic:

- [ ] **PB-01** No value computation in Phase 0 (Edit). Only declarative contract storage.
- [ ] **PB-02** Only `PreprocessService` writes `ResolvedValue` and `LastRunGuid`.
- [ ] **PB-03** No `BuiltinVariableManager` calls in Phase 2 (Exec) or Phase 3 (PostExec).
- [ ] **PB-04** No `ResolveInputVariablesAsync` calls in Phase 2 (Exec). Use `ResolvedValueMap` from PreExec.
- [ ] **PB-05** No `VariablePoolService.SetVariable/GetVariable/RemoveVariable` in any phase (deprecated).
- [ ] **PB-06** PostExec does not call `WriteOutVariablesToVariablePoolAsync`.
- [ ] **PB-07** PostExec does not update `TestCaseVariableEntity.ResolvedValue`.
- [ ] **PB-08** PostExec does not update `TestCaseVariableEntity.LastRunGuid`.
- [ ] **PB-09** Exec does not write to `TestCaseRunHistoryEntity.TestStepComplete`.
- [ ] **PB-10** PreExec does not modify `TestCaseEntity.TestStepComplete` (template isolation).
- [ ] **PB-11** User-initiated WriteBack is the only allowed mutation in PostExec, and it operates on RunHistory copy only.
- [ ] **PB-12** `SaveStepLevelOutVariables` in PostExec records execution results only — never overwrites PreExec's `ResolvedValue`.

### 0A.5 Migration from Two-Phase to Three-Phase Model

> **Architect Tip #7 — The three-phase model is a strict superset of the two-phase model.** The existing "Phase 1: Preprocess" and "Phase 2: Execute" map directly to the new "Phase 1: PreExec" and "Phase 2: Exec". The additions are:
>
> 1. **Phase 0: Edit** — explicitly separates the declarative contract-definition step that was previously implicit.
> 2. **Phase 3: PostExec** — explicitly constrains post-processing operations that previously had no boundary, leading to the multi-writer problem (Architect 1, §十七) and the `SaveStepLevelOutVariables` back-write issue (§10.6).
>
> No existing behavior is removed. The three-phase model adds **constraints** (what PostExec cannot do) without removing **capabilities** (what the system already does).

| Old Model | New Model | Key Change |
|-----------|-----------|------------|
| (implicit) Save contracts | **Phase 0: Edit** | Explicit phase boundary; no value computation |
| Phase 1: Preprocess | **Phase 1: PreExec** | Same logic; now also produces `PreExecContext` payload |
| Phase 2: Execute | **Phase 2: Exec** | Same logic; now consumes `PreExecContext` instead of resolving variables |
| (unconstrained) Post-processing | **Phase 3: PostExec** | New boundary; variable writeback is forbidden |

---

## 一、架构总览

### 1.1 四阶段流程（V3.0 统一三阶段架构）

> ⚠️ 本节保留历史两阶段流程图供参考。V3.0 统一三阶段架构图见 **§〇-A**。

```
Phase 0: Edit → Phase 1: PreExec → Phase 2: Exec → Phase 3: PostExec
(定义契约)      (预处理+变量解析)    (Dify执行)        (后处理+合规约束)
```

历史两阶段流程（保留）：

```
用户点击 Run → 生成 RunGuid → Save契约 → 预处理 → 执行 → 后处理
                   ↑              ↑          ↑         ↑       ↑
               唯一标识      先落库     算ResolvedValue  纯替换  合规约束
```

```mermaid
flowchart LR
    subgraph Trigger["触发: 任何Run操作"]
        T[生成 RunGuid]
    end

    subgraph Save["Save 契约"]
        S1[SaveVariableContracts<br/>落库到变量表]
    end

    subgraph Phase1["阶段1: 预处理(有RunGuid)"]
        A[收集 VariableContract] --> B[建立依赖关系<br/>Out→In]
        B --> C[先处理Out变量<br/>计算ResolvedValue]
        C --> D[再处理In变量<br/>从变量表取ResolvedValue替换]
        D --> E[产出 ResolvedValueMap<br/>写入变量表+LastRunGuid]
    end

    subgraph Phase2["阶段2: 执行"]
        F[从RunHistory取步骤文本] --> G[字符串替换<br/>{UserVarName}→ResolvedValue]
        G --> H[执行替换后脚本]
    end

    T --> S1 --> A
    E --> F
```

### 1.2 RunGuid 生命周期

| 时机 | 操作 | 说明 |
|------|------|------|
| 用户点击 Run From Start | 生成 RunGuid | Detail页面单Case运行 |
| 用户点击 Run From Standard | 生成 RunGuid | Detail页面单Case运行 |
| 用户点击 Batch Run | 生成 RunGuid | Suite页面批量运行 |
| **任何 Save 操作** | **不生成 RunGuid** | **Save ≠ Run，不触发预处理** |

---

## 二、阶段1: 预处理（有 RunGuid）

### 2.1 前置条件

```
预处理触发条件 = 且仅 = 用户点击了某种 Run 按钮
预处理前置动作 = 所有变量契约已 Save 到变量表
```

### 2.2 处理步骤

#### Step 0: Save 契约（预处理前必须完成）

```
Run From Standard: 前端传 variableContracts → SaveVariableContracts → 落库
Run From Start:    标准化步骤 → SyncVariablesFromSteps → 落库
Batch Run:         逐Case Save契约 → 全部落库后 → 批量预处理
```

**关键**：Save 完成后，变量表里的数据就是预处理的唯一数据源。

#### Step 1: 收集 VariableContract

从 `TestCaseVariableEntity` 读取所有变量契约：

```csharp
var contracts = await testCaseVariableService.GetByTestCaseIds(testCaseIds, suiteId);
```

每个 VariableContract 包含：

| 字段 | 存储位置 | 类型 | 说明 |
|------|---------|------|------|
| TestCaseId | TestCaseVariableEntity.TestCaseId | long | 测试用例ID |
| VarName | TestCaseVariableEntity.UserVarName | string | 用户变量名 |
| OriginalValue | TestCaseVariableEntity.OriginalValue | string | 原始值（可能含`{datetime}`等） |
| ContainsBuiltin | TestCaseVariableEntity.**ContainsBuiltin** | bool | **新增** 是否含内置函数 |
| BuiltinExpression | TestCaseVariableEntity.**BuiltinExpression** | string | **新增** 内置函数表达式 |
| Type | TestCaseVariableEntity.ContractType | enum | In=1 / Out=2 |
| StepNo | TestCaseVariableEntity.step_no | int? | 步骤序号 |
| ResolvedValue | TestCaseVariableEntity.ResolvedValue | string | 解析后的值（预处理填充） |
| Source | TestCaseVariableEntity.Source | enum | TestCaseOut=1 |
| VariableState | TestCaseVariableEntity.VariableState | enum | WaitingForInput/AutoAssigned |
| LastRunGuid | TestCaseVariableEntity.**LastRunGuid** | string | **新增** 最后一次预处理的RunGuid |

#### Step 2: 建立依赖关系（Out→In）

```csharp
var dependencyGraph = BuildDependencyGraph(contracts);
// 同一 Suite 内:
//   Out 变量 = 数据提供方
//   In 变量 = 数据消费方
//   In 变量的 OriginalValue 中的 {xxx} → 引用名为 xxx 的 Out 变量
```

依赖关系判断规则：
1. 遍历所有 In 变量的 OriginalValue
2. 提取 `{xxx}` 中的 xxx
3. 查找同 Suite 内名为 xxx 的 Out 变量
4. 建立 Out 变量 → In 变量的依赖边

**循环依赖检测**：
```csharp
if (HasCircularDependency(dependencyGraph))
{
    throw new InvalidOperationException("检测到循环依赖: CaseA.Out → CaseB.In → CaseB.Out → CaseA.In");
}
```

#### Step 3: 先处理 Out 变量

```mermaid
flowchart TD
    A[Out变量] --> B{ContainsBuiltin?}
    B -->|true| C[调用 BuiltinVariableManager<br/>当场计算]
    B -->|false| D[OriginalValue 即为 ResolvedValue]
    C --> E[ResolvedValue = 计算结果]
    D --> E
    E --> F[更新 TestCaseVariableEntity<br/>ResolvedValue + LastRunGuid]
```

Out 变量解析规则：

| ContainsBuiltin | 解析策略 | 示例 |
|----------------|---------|------|
| true | `BuiltinVariableManager.ReplaceDeterministicVariablesAndRecordMapping` | `project-{datetime}` → `project-2026-05-16T10:00:00` |
| false | OriginalValue 直接作为 ResolvedValue | `12345` → `12345` |

**关键**：Out 变量的值在预处理时就完全确定，不会在执行阶段被 AI Agent 修改。

#### Step 4: 再处理 In 变量（分批次）

```mermaid
flowchart TD
    A[In变量] --> B[从变量表取同名Out变量的ResolvedValue]
    B --> C{找到对应Out变量?}
    C -->|是| D[用Out的ResolvedValue替换In中的{xxx}]
    C -->|否| E{ContainsBuiltin?}
    E -->|是| F[计算内置变量]
    E -->|否| G[报错: 变量未定义]
    D --> H[更新 TestCaseVariableEntity<br/>ResolvedValue + LastRunGuid]
    F --> H
```

In 变量解析规则：

| OriginalValue 格式 | 解析策略 | 示例 |
|-------------------|---------|------|
| `{projectId}` | 从变量表取 projectId 的 ResolvedValue | `{projectId}` → `12345` |
| `prefix-{projectId}` | 替换占位符部分 | `project-{projectId}` → `project-12345` |
| `{projectId}-{datetime}` | 先替换用户变量，再计算内置变量 | `{projectId}-{datetime}` → `12345-2026-05-16T10:00:00` |
| 纯文本 | 直接使用 | `staticValue` → `staticValue` |

**核心逻辑**：In 变量的 OriginalValue 中所有 `{xxx}` 都被视为引用 UserVarName=xxx 的 ResolvedValue。`{}` 里面框定的不一定是什么（用户变量名、内置函数名），都会通过对应的 ResolvedValue 来替换。

#### Step 5: 产出 ResolvedValueMap

```csharp
Dictionary<string, string> resolvedValueMap = new Dictionary<string, string>();

foreach (var contract in sorted)
{
    await testCaseVariableService.UpdateResolvedValue(
        contract.TestCaseId,
        contract.UserVarName,
        contract.ResolvedValue,
        runGuid);
}
```

---

## 三、阶段2: 执行（纯字符串替换）

### 3.1 TestStepComplete / GenPhase_TestScript 隔离原则

```
┌──────────────────────────────────────────────────────────────────────────┐
│  TestCaseEntity.TestStepComplete = 主表模板（含 {UserVarName}）          │
│  TestCaseRunHistoryEntity.TestStepComplete = 运行时快照（副本，运行时不被替换修改）│
│  LockTestCaseQueryEntity.GenPhase_TestScript = Lock脚本模板（不被替换修改）│
│                                                                          │
│  TestStepComplete的合法写入路径（v7.2修正）：                              │
│     1. 人工Save编辑 → 同时更新TestCaseEntity和RunHistory（非Lock时）      │
│     2. Run From Start → 回写TestCaseEntity（UpdateTestCaseEntitySteps=true）│
│     3. Run From Standard → 只更新当前RunHistory（不回写TestCaseEntity）   │
│     ⚠️ 运行时变量替换不是TestStepComplete的写入路径！                     │
│                                                                          │
│  运行时变量替换结果写入：                                                 │
│    非Lock → PreExecContext.TestStepComplete（内存）→ 作为Dify输入参数     │
│             → AI Agent执行 → 回调写入 TestCaseRunResultEntity（间接持久化）│
│    Lock   → LockTestCaseQueryEntity.TestScript（DB，持久化）             │
│  永远不回写模板字段：TestCaseEntity / GenPhase_TestScript               │
│  ⚠️ 关键：非Lock模式虽不直接写回TestStepComplete字段，但替换后的值通过    │
│     Dify→RunResult间接持久化到DB，铁律2指的是模板字段本身不被修改         │
└──────────────────────────────────────────────────────────────────────────┘
```

**现有代码已部分实现此隔离**：
- `TestCaseController.CreateNewRunHistoryAsync` 中已有注释："不保存处理后的步骤回 TestCaseEntity，以保持原始模板不变"
- `RunHistoryFactory.CreateFromTestCaseEntity` 将 TestStepComplete 复制到 RunHistory
- `PostTestCaseToAIAgentJob.PreExec_ReplaceVariables` 中：`context.TestStepComplete = processedSteps`（写入内存context），随后在`PreExec_BuildPayload`中作为`inputDIC["testStepComplete"]`发送给Dify，AI Agent执行后回调写入`TestCaseRunResultEntity`（间接持久化到DB），但**不写回`TestCaseRunHistoryEntity.TestStepComplete`字段**
- `LockVariableReplacementService.ReplaceVariablesInLockScriptsAsync` 中：`lockEntity.TestScript = ...`（写入TestScript字段，不写回GenPhase_TestScript）

**需加固**：
- `TestCaseEnqueueService.UpdateExistingRunHistoryAsync` 中存在回写 TestCaseEntity.TestStepComplete 的代码，需移除或加保护
- `ShouldPreserveTemplate` 方法是现有保护机制，但应改为**永远不回写**

**UpdateTestCaseEntitySteps 在不同入口的默认值**（v7.2补充）：

| 入口 | UpdateTestCaseEntitySteps | 是否回写TestCaseEntity | 代码位置 |
|------|--------------------------|----------------------|---------|
| Run From Start（Detail页面） | `true` | ✅ 回写（标准化后步骤） | TestCaseController.cs:2202 |
| Run From Start（Monitor页面） | `true` | ✅ 回写（标准化后步骤） | TestCaseController.cs:2256 |
| Run From Standard（Detail页面） | `false` | ❌ 不回写 | TestCaseController.cs:2313 |
| BatchRun（Suite页面） | 未设置（默认`false`） | ❌ 不回写 | TestCaseController.cs:2049-2057 |
| CLI Run | 未设置（默认`false`） | ❌ 不回写 | CliRunBLL.cs:72-82 |

> 注：`UpdateTestCaseEntitySteps`是`EnqueueTestCaseRequest`的bool属性，C#默认值为`false`。只有Run From Start显式设为`true`。

### 3.2 执行规则

| 执行模式 | 模板来源（读） | 替换目标（写） | 替换方法 | 说明 |
|---------|-------------|-------------|---------|------|
| Lock | `LockTestCaseQueryEntity.GenPhase_TestScript` | `LockTestCaseQueryEntity.TestScript` | `ReplaceVariables` | 读模板→替换→写TestScript，不修改GenPhase_TestScript |
| RunFromStandard | `TestCaseRunHistoryEntity.TestStepComplete` | `PreExecContext.TestStepComplete`（内存）→ Dify `testStepComplete`参数 → `TestCaseRunResultEntity`（间接持久化） | `ReplaceVariablesInJson` | 读快照→替换→发Dify→回调写RunResult，不修改TestStepComplete字段 |
| RunFromStart | `TestCaseRunHistoryEntity.TestStepComplete` | `PreExecContext.TestStepComplete`（内存）→ Dify `testStepComplete`参数 → `TestCaseRunResultEntity`（间接持久化） | `ReplaceVariablesInJson` | 标准化后同RunFromStandard |

### 3.3 执行约束

> **核心约束：执行阶段不做任何变量逻辑判断**

1. 不判断变量类型（In/Out）
2. 不判断变量来源（TestCaseOut/UserTemp）
3. 不计算内置函数（datetime/guid等）
4. 不从数据库查询变量值
5. 只做字符串替换：`{UserVarName}` → `ResolvedValueMap[UserVarName]`

---

## 四、数据库字段映射

### 4.1 新增字段

#### TestCaseVariableEntity 新增字段

| 字段名 | 类型 | 长度 | 默认值 | 说明 |
|--------|------|------|--------|------|
| ContainsBuiltin | bool | - | false | 是否包含内置函数（如`{datetime}`） |
| BuiltinExpression | string | 500 | null | 内置函数表达式（如`datetime`） |
| LastRunGuid | string | 50 | null | 最后一次预处理的RunGuid（用于隔离校验） |

#### 数据库迁移脚本

```sql
ALTER TABLE TestCaseVariableEntity ADD ContainsBuiltin BIT DEFAULT 0;
ALTER TABLE TestCaseVariableEntity ADD BuiltinExpression VARCHAR(500) NULL;
ALTER TABLE TestCaseVariableEntity ADD LastRunGuid VARCHAR(50) NULL;

CREATE INDEX IX_TestCaseVariable_LastRunGuid ON TestCaseVariableEntity(LastRunGuid);
```

### 4.2 不新建 RunResolvedValueEntity 的理由

| 考量 | 分析 |
|------|------|
| 数据冗余 | ResolvedValue 已存在于 TestCaseVariableEntity，新建表会冗余 |
| 一致性 | 两个表需要同步更新，增加一致性风险 |
| 隔离性 | 通过 LastRunGuid 字段实现运行隔离，无需独立表 |
| 审计 | TestCaseVariableHistoryEntity 已记录变量变更历史 |

### 4.3 RunGuid 隔离策略

```
同一 Case 同一时刻不会并发运行（TestCaseCurrentRunningEntity 控制）
→ TestCaseVariableEntity.ResolvedValue 不会被并发覆盖
→ LastRunGuid 用于校验：执行时检查 ResolvedValue 对应的 RunGuid 是否一致
```

---

## 五、全场景闭环（v3.0 修订）

### 5.1 场景总览

| # | 场景 | 入口 | 预处理 | 执行 | v3.0变更 |
|---|------|------|--------|------|---------|
| S1 | Detail页面 Save 按钮 | `SaveVariableContracts` | ❌不触发 | - | 无变更 |
| S2 | Detail页面 SyncVariablesFromSteps | `SyncVariablesFromSteps` | ❌不触发 | - | 无变更 |
| S3 | Detail页面 Run From Start | `CreateTestCaseRun` | ✅触发 | 字符串替换 | 明确RunGuid生成时机 |
| S4 | Detail页面 Run From Standard | `CreateTestCaseStandardRun` | ✅触发 | 字符串替换 | 明确先Save再预处理 |
| S5 | Suite Batch Run - Locked | `CreateTestCaseRunBatch` | ✅触发 | ReplaceVariables | 无变更 |
| S6 | Suite Batch Run - Standard | `CreateTestCaseRunBatch` | ✅触发 | ReplaceVariablesInJson | 无变更 |
| S7 | Global Variable 页面 | `GetGlobalVariables` | ❌不触发 | - | **改为只读** |
| S8 | Case 间数据传递 | 预处理阶段自动处理 | ✅触发 | - | 明确Out→In链路 |
| S9 | WriteBack 逆向替换 | `WriteBackStandardSteps` | ❌不触发 | - | **步骤变化→走Run From Start** |

### 5.2 已移除/简化的场景

| 原场景 | v3.0 决策 | 理由 |
|--------|----------|------|
| ~~Global Variable 页面 Save~~ | **移除** | 预处理跟Run绑定，没有Run时修改值无意义 |
| ~~Global Variable 页面 Delete~~ | **移除** | 不允许删除Out变量，不允许加临时变量 |
| ~~Global Variable 页面 Reset~~ | **移除** | 不允许Reset，没有临时变量可清 |
| ~~AddGlobalVariable (临时变量)~~ | **移除** | 不允许添加临时变量 |
| ~~SetVariableOverride~~ | **移除** | 不允许覆盖变量值 |
| ~~AI Agent 回调更新 Out 变量~~ | **移除** | Out值在预处理时确定，AI Agent不会动态产出新Out值 |
| ~~WriteBack后重新同步变量契约~~ | **简化** | 步骤变化→用户手动加变量→走Run From Start |

### 5.3 场景详细流程

#### S1: Detail页面 Save 按钮

```
用户点击Save → SaveVariableContracts → 保存契约到变量表 → 结束
                                                    ↑
                                          不触发预处理
                                          不更新ResolvedValue
                                          不生成RunGuid
```

**关键**：Save 只保存变量契约定义（ContractType, UserVarName, OriginalValue, step_no, ContainsBuiltin, BuiltinExpression）。ResolvedValue 在下次 Run 时由预处理填充。

#### S2: Detail页面 SyncVariablesFromSteps

```
保存步骤后自动触发 → 从TestStepComplete提取变量 → 检测内置变量
→ 保存契约(ContainsBuiltin, BuiltinExpression) → 结束
                                              ↑
                                    不触发预处理
                                    不更新ResolvedValue
```

#### S3: Detail页面 Run From Start

```mermaid
sequenceDiagram
    participant User as 用户
    participant API as CreateTestCaseRun
    participant Save as Save契约
    participant Pre as 预处理
    participant Exec as 执行

    User->>API: 点击 Run From Start
    API->>API: 生成 RunGuid
    API->>Save: 标准化步骤 + SyncVariablesFromSteps
    Save->>Save: 落库契约(ContainsBuiltin等)
    Save-->>API: Save完成
    API->>Pre: PreprocessAsync(testCaseId, suiteId, runGuid)
    Pre->>Pre: 1.收集VariableContract
    Pre->>Pre: 2.建立依赖关系(Out→In)
    Pre->>Pre: 3.先处理Out(计算内置函数/直接取值)
    Pre->>Pre: 4.再处理In(从变量表取ResolvedValue替换{xxx})
    Pre->>Pre: 5.写入ResolvedValue+LastRunGuid
    Pre-->>API: ResolvedValueMap
    API->>Exec: 在RunHistory副本上字符串替换
    Exec->>Exec: {UserVarName}→ResolvedValue
    Exec-->>API: 执行完成
```

#### S4: Detail页面 Run From Standard

```mermaid
sequenceDiagram
    participant User as 用户
    participant API as CreateTestCaseStandardRun
    participant Save as Save契约
    participant Pre as 预处理
    participant Exec as 执行

    User->>API: 点击 Run From Standard<br/>(含variableContracts)
    API->>API: 生成 RunGuid
    API->>Save: SaveVariableContractsForRunAsync
    Save->>Save: 落库契约
    Save-->>API: Save完成
    API->>Pre: PreprocessAsync(testCaseId, suiteId, runGuid)
    Pre->>Pre: 1.收集VariableContract(刚Save的)
    Pre->>Pre: 2.建立依赖关系
    Pre->>Pre: 3.先Out后In
    Pre->>Pre: 4.写入ResolvedValue+LastRunGuid
    Pre-->>API: ResolvedValueMap
    API->>Exec: 在RunHistory副本上字符串替换
    Exec-->>API: 执行完成
```

**关键**：先 Save 契约，再预处理。预处理使用刚 Save 的最新契约。

#### S5/S6: Suite Batch Run

```mermaid
sequenceDiagram
    participant User as 用户
    participant API as CreateTestCaseRunBatch
    participant Save as Save契约
    participant Pre as 预处理
    participant Exec as 执行

    User->>API: 点击 Batch Run
    API->>API: 生成 RunGuid
    loop 每个Case
        API->>Save: SaveVariableContractsForRunAsync
    end
    Save-->>API: 全部Save完成
    API->>Pre: BatchPreprocessAsync(testCaseIds, suiteId, runGuid)
    Pre->>Pre: 1.收集所有Case的VariableContract
    Pre->>Pre: 2.建立跨Case依赖关系(Out→In)
    Pre->>Pre: 3.按依赖排序(有Out的Case优先)
    Pre->>Pre: 4.逐Case: 先Out后In
    Pre->>Pre: 5.写入ResolvedValue+LastRunGuid
    Pre-->>API: 全局ResolvedValueMap
    API->>Exec: 批量执行
    loop 每个Case
        Exec->>Exec: 在RunHistory副本上替换
        Exec->>Exec: 执行脚本
    end
```

**关键**：Batch Run 时按依赖顺序处理——先处理有 Out 变量的 Case，再处理只有 In 变量的 Case。

#### S7: Global Variable 页面（只读）

```
用户打开Global Variable弹窗 → GetGlobalVariables → 展示Out变量列表
                                                    ↑
                                          只读展示，不可编辑
                                          不可添加临时变量
                                          不可Reset
                                          不可Delete
```

**v3.0 变更理由**：
- 预处理跟 Run 绑定，没有 Run 时修改值无意义
- 不允许添加临时变量，避免运行间状态不一致
- Out 变量的值由预处理确定，不应被手动覆盖

#### S8: Case 间数据传递

```mermaid
flowchart TD
    subgraph Preprocess["预处理阶段"]
        direction TB
        C1["Case1: Out projectId"]
        C2["Case2: In projectId={projectId}"]
        C3["Case3: In projectId={projectId}"]

        C1 -->|1.先处理Out| R1["变量表: projectId.ResolvedValue=12345"]
        R1 -->|2.再处理In| C2
        R1 -->|2.再处理In| C3
    end

    subgraph Execute["执行阶段"]
        direction TB
        E1["Case1: 执行(无{projectId}需替换)"]
        E2["Case2: {projectId}→12345"]
        E3["Case3: {projectId}→12345"]
    end

    Preprocess --> Execute
```

**闭环验证**：
1. ✅ Save 契约先完成 → 变量表有 Out/In 定义
2. ✅ 预处理建立依赖 → Out projectId → In projectId
3. ✅ 先处理 Out → 变量表 projectId.ResolvedValue = 12345
4. ✅ 再处理 In → 从变量表取 projectId.ResolvedValue 替换 {projectId}
5. ✅ 执行阶段 → 纯字符串替换 {projectId} → 12345
6. ✅ TestStepComplete 不被修改 → 模板保持 {projectId} 占位符

#### S9: WriteBack 逆向替换

```
WriteBack → 步骤文本变化 → 用户手动调整变量 → 走 Run From Start → 重新标准化+预处理
```

**v3.0 简化**：WriteBack 后步骤一定变化，每次调整不可能一次成功（需>5次），所以：
- WriteBack 后不自动同步变量契约
- 用户手动在 Detail 页面调整变量
- 走 Run From Start 重新标准化+预处理

---

## 六、Trace 埋点设计

### 6.1 ExecutionTraceEntity 埋点

在预处理阶段和执行阶段的关键节点记录 Trace：

| Phase | Status | InputSnapshot | OutputSnapshot | 触发时机 |
|-------|--------|---------------|----------------|---------|
| `preprocess_start` | `running` | 输入变量契约列表 | - | 预处理开始 |
| `preprocess_dependency` | `success`/`fail` | 依赖图 | 拓扑排序结果 | 依赖关系建立完成 |
| `preprocess_out_resolve` | `success`/`fail` | Out变量OriginalValue | Out变量ResolvedValue | Out变量解析完成 |
| `preprocess_in_resolve` | `success`/`fail` | In变量OriginalValue | In变量ResolvedValue | In变量解析完成 |
| `preprocess_complete` | `success`/`fail` | - | ResolvedValueMap | 预处理完成 |
| `execute_replace` | `success`/`fail` | 步骤文本(替换前) | 步骤文本(替换后) | 字符串替换完成 |
| `execute_script` | `success`/`fail` | 可执行脚本 | 执行结果 | 脚本执行完成 |

### 6.2 TestCaseVariableHistoryEntity 埋点

| ChangeType | 触发时机 | 记录内容 |
|-----------|---------|---------|
| `auto_assigned` | 预处理阶段自动计算 | OriginalValue → ResolvedValue |
| `builtin_resolved` | 内置变量计算 | `{datetime}` → `2026-05-16T10:00:00` |
| `cross_case_resolved` | Case间传递 | 上游Case的Out值 → 当前Case的In值 |

---

## 七、关键规则汇总

### 7.1 预处理阶段规则

| 规则 | 说明 |
|------|------|
| R1: 预处理只跟Run绑定 | 没有Run就没有预处理，Save不触发预处理 |
| R2: 先Save后预处理 | 所有契约先落库，预处理从变量表读取 |
| R3: 先Out后In | 同一步骤内先处理Out变量，确保Out值可用于In变量 |
| R4: 建立依赖关系 | 预处理前先从变量表的Out/In建立依赖图 |
| R5: 内置变量当场计算 | ContainsBuiltin=true时，调用BuiltinVariableManager计算 |
| R6: 所有{xxx}统一走ResolvedValue | {}里框定的内容都通过对应UserVarName的ResolvedValue替换 |
| R7: ResolvedValue持久化 | 预处理完成后更新TestCaseVariableEntity.ResolvedValue+LastRunGuid |
| R8: 循环依赖检测 | 预处理前检测Out→In循环依赖，有则报错 |

### 7.2 执行阶段规则

| 规则 | 说明 |
|------|------|
| R9: 纯字符串替换 | 不做任何变量逻辑判断 |
| R10: 不查询数据库 | 所有值从ResolvedValueMap获取 |
| R11: 不计算内置函数 | 内置变量已在预处理阶段计算 |
| R12: 替换所有位置 | 步骤文本中所有 `{UserVarName}` 都需替换 |

### 7.3 TestStepComplete / GenPhase_TestScript 隔离规则

| 规则 | 说明 |
|------|------|
| R13: TestCaseEntity.TestStepComplete是模板 | 永远保持{UserVarName}占位符，不被替换 |
| R14: 变量替换不修改RunHistory.TestStepComplete | 替换结果写入`PreExecContext.TestStepComplete`（内存），作为Dify输入参数发送，AI Agent回调写入`TestCaseRunResultEntity`（间接持久化），但**不写回`TestCaseRunHistoryEntity.TestStepComplete`字段** |
| R15: 永远不回写TestCaseEntity | 执行后不将替换结果写回TestCaseEntity |
| R16: Lock步骤GenPhase_TestScript也是模板 | `LockTestCaseQueryEntity.GenPhase_TestScript`存{UserVarName}占位符，替换结果写入`LockTestCaseQueryEntity.TestScript`，不修改GenPhase_TestScript |

### 7.4 Global Variable 页面规则

| 规则 | 说明 |
|------|------|
| R17: Global Variable页面只读 | 不允许修改Out变量值 |
| R18: 不允许添加临时变量 | 移除AddGlobalVariable/SetVariableOverride |
| R19: 不允许Reset | 移除ResetGlobalVariables |
| R20: 不允许Delete Out变量 | Out变量由变量契约定义，不能手动删除 |

### 7.5 RunGuid 隔离规则

| 规则 | 说明 |
|------|------|
| R21: RunGuid在Run时生成 | 任何Run操作（单Case/Batch）都生成RunGuid |
| R22: LastRunGuid校验 | 执行时校验ResolvedValue对应的RunGuid是否一致 |
| R23: 并发控制 | 同一Case同一时刻不并发运行（TestCaseCurrentRunningEntity控制） |

---

## 八、代码改造清单

### 8.1 新增代码

| 文件 | 说明 |
|------|------|
| `YiSha.Service/AIMCPPlaywright/PreprocessService.cs` | 预处理服务（核心新增） |
| `YiSha.Service/AIMCPPlaywright/DependencyResolverService.cs` | 依赖关系解析+拓扑排序+循环检测 |

### 8.2 修改代码

| 文件 | 改造内容 |
|------|---------|
| `TestCaseVariableEntity.cs` | 新增 ContainsBuiltin, BuiltinExpression, LastRunGuid 字段 |
| `VariableContracts.cs` (Model) | 新增 ContainsBuiltin, BuiltinExpression 字段 |
| `TestCaseController.cs` | S3/S4: 生成RunGuid → Save契约 → 调用预处理 → 执行 |
| `SuiteController.cs` | Batch Run: 生成RunGuid → 批量Save → 批量预处理 → 执行 |
| `VariableReplacementHelper.cs` | 执行阶段改为从ResolvedValueMap取值 |
| `BuiltinVariableManager.cs` | 预处理阶段调用 |
| `TestCaseVariableManager.cs` | SyncVariablesFromSteps时设置ContainsBuiltin |
| `VariableTraceService.cs` | 增加预处理阶段Trace |
| `ExecutionTraceBLL.cs` | 增加预处理阶段埋点 |
| `TestCaseEnqueueService.cs` | 移除回写TestCaseEntity.TestStepComplete的代码 |

### 8.3 废弃代码

| 文件 | 废弃内容 | 理由 |
|------|---------|------|
| `SuiteController.cs` | `SetVariableOverride` API | 不允许覆盖变量值 |
| `SuiteController.cs` | `ResetVariableOverrides` API | 不允许Reset |
| `SuiteController.cs` | `AddGlobalVariable` API | 不允许添加临时变量 |
| `SuiteController.cs` | `ResetGlobalVariables` API | 不允许Reset |
| `SuiteController.cs` | `SaveGlobalVariable` API | Global Variable页面只读 |
| `SuiteController.cs` | `DeleteGlobalVariable` API | 不允许删除Out变量 |
| `VariablePoolService.cs` | UserTemp相关方法(SetVariable/RemoveVariable等) | 不再有临时变量 |
| `VariablePoolService.cs` | ResetGlobalVariables方法 | 不允许Reset |
| `VariableResolvedValueService.cs` | ResetVariablesAsync方法 | 不允许Reset |

### 8.4 PreprocessService 核心接口

```csharp
public class PreprocessService
{
    public async Task<Dictionary<string, string>> PreprocessAsync(
        long testCaseId, long suiteId, string runGuid);

    public async Task<Dictionary<long, Dictionary<string, string>>> BatchPreprocessAsync(
        List<long> testCaseIds, long suiteId, string runGuid);

    private async Task<string> ResolveOutVariableAsync(
        TestCaseVariableEntity contract, long suiteId, string runGuid);

    private string ResolveInVariable(
        TestCaseVariableEntity contract,
        Dictionary<string, string> resolvedValueMap);
}

public class DependencyResolverService
{
    public DependencyGraph BuildDependencyGraph(List<TestCaseVariableEntity> contracts);
    public List<long> TopologicalSort(DependencyGraph graph);
    public bool HasCircularDependency(DependencyGraph graph);
}
```

---

## 九、场景与规则交叉验证矩阵

| 场景 | R1只Run触发 | R2先Save | R3先Out后In | R4依赖关系 | R6统一ResolvedValue | R13模板隔离 | R17只读GV | R21 RunGuid |
|------|-----------|---------|-----------|-----------|-------------------|-----------|----------|------------|
| S1 Save | ✅不触发 | ✅ | - | - | - | ✅不改 | - | - |
| S2 Sync | ✅不触发 | ✅ | - | - | - | ✅不改 | - | - |
| S3 RunFromStart | ✅触发 | ✅ | ✅ | ✅ | ✅ | ✅ | - | ✅ |
| S4 RunFromStandard | ✅触发 | ✅ | ✅ | ✅ | ✅ | ✅ | - | ✅ |
| S5 Batch-Lock | ✅触发 | ✅ | ✅ | ✅ | ✅ | ✅ | - | ✅ |
| S6 Batch-Standard | ✅触发 | ✅ | ✅ | ✅ | ✅ | ✅ | - | ✅ |
| S7 GV只读 | ✅不触发 | - | - | - | - | - | ✅ | - |
| S8 Case间传递 | ✅触发 | ✅ | ✅ | ✅ | ✅ | ✅ | - | ✅ |
| S9 WriteBack | ✅不触发 | - | - | - | - | ✅不改模板 | - | - |

---

## 十、遗漏场景补充检查

### 10.1 已确认无遗漏的场景

| # | 场景 | 状态 | 说明 |
|---|------|------|------|
| 1 | Detail页面Save按钮 | ✅ | 只Save契约，不触发预处理 |
| 2 | Detail页面RunFromStandard的Save | ✅ | 先Save契约，再预处理 |
| 3 | Case间Out→In传递 | ✅ | 预处理阶段建立依赖，先Out后In |
| 4 | In变量{xxx}替换闭环 | ✅ | 统一走ResolvedValue，{}内容即UserVarName |
| 5 | Global Variable页面Out变量改变 | ✅ | 改为只读，不允许修改 |
| 6 | Reset操作 | ✅ | 移除，不允许Reset |
| 7 | Update操作 | ✅ | 移除，预处理只跟Run绑定 |
| 8 | AI Agent回调更新Out变量 | ✅ | 不会发生，Out值在预处理时确定 |
| 9 | WriteBack逆向替换 | ✅ | 步骤变化→走RunFromStart |
| 10 | BatchRun批量预处理 | ✅ | 按依赖顺序处理 |
| 11 | Trace埋点 | ✅ | 预处理+执行阶段埋点 |
| 12 | TestStepComplete/GenPhase_TestScript隔离 | ✅ | 模板不被修改，非Lock→写PreExecContext(内存)→发Dify→回调写RunResult(间接持久化)，Lock→写TestScript(DB) |

### 10.2 边界场景（v3.1 修订）

| # | 边界场景 | 风险 | 处理方案 |
|---|---------|------|---------|
| B1 | **In变量引用了其他Case的Out变量** | 高 | **级联查找**：预处理时自动找到提供Out变量的Case，纳入预处理范围（见10.3） |
| B2 | **循环依赖: CaseA.Out→CaseB.In, CaseB.Out→CaseA.In** | 高 | DependencyResolverService检测循环依赖 → 写入DebugInfo（见10.4） |
| B3 | **同一变量名在同一Case既是Out又是In** | 中 | 允许（同Case内Out先处理，In后处理） |
| B4 | **OriginalValue含多层嵌套: {a{b}}** | 低 | 不支持嵌套，{}内只识别最外层变量名 |
| B5 | **BatchRun中某Case预处理失败** | 中 | 整批失败 → DebugInfo红色标注失败原因（见10.5） |
| B6 | **RunHistory中TestStepComplete为null** | 中 | 使用TestCaseEntity.TestStepComplete作为fallback |
| B7 | **ContainsBuiltin但BuiltinExpression为空** | 低 | SyncVariablesFromSteps时必须同时设置两个字段 |
| B8 | **现有VariablePoolService的UserTemp数据迁移** | 中 | 废弃UserTemp功能，现有内存数据自然过期 |
| B9 | **SuiteEntity.DebugMode字段** | 低 | DebugMode与UserTemp关联，随UserTemp废弃而废弃 |
| B10 | **SaveStepLevelOutVariables(Job中)** | 中 | 仅记录执行结果到RunResult，不覆盖预处理值 |

### 10.3 B1: 级联查找Case范围（ResolvePreprocessScope）

**场景**：用户单独Run一个只有In变量的Case，该In变量引用了另一个Case的Out变量。

**核心逻辑**：预处理不是报错，而是**自动级联找到提供Out变量的Case，纳入预处理范围**。

```csharp
public class PreprocessScopeResolver
{
    /// <summary>
    /// 根据初始Case列表，级联查找所有需要一起预处理的Case
    /// 规则：
    /// 1. 初始Case的In变量引用了其他Case的Out → 级联拉入提供Out的Case
    /// 2. 被拉入的Case如果也有In变量 → 继续级联查找
    /// 3. 被拉入的Case如果有Out变量但没被引用 → 不需要级联到依赖它的Case
    /// 4. 直到所有In变量都有对应的Out提供方，或无法继续级联
    /// </summary>
    public async Task<List<long>> ResolvePreprocessScopeAsync(
        List<long> initialTestCaseIds, long suiteId)
    {
        var scope = new HashSet<long>(initialTestCaseIds);
        var variableService = new TestCaseVariableService();

        bool expanded;
        do
        {
            expanded = false;
            var allVariables = await variableService.GetBySuiteId(suiteId);

            // 构建Out变量 → TestCaseId映射
            var outVarToCase = allVariables
                .Where(v => v.ContractType == VariableContractTypeEnum.Out)
                .GroupBy(v => v.UserVarName)
                .ToDictionary(g => g.Key, g => g.Select(v => v.TestCaseId).ToList());

            // 查找scope内所有In变量
            var inVars = allVariables
                .Where(v => scope.Contains(v.TestCaseId)
                         && v.ContractType == VariableContractTypeEnum.In)
                .ToList();

            foreach (var inVar in inVars)
            {
                if (outVarToCase.TryGetValue(inVar.UserVarName, out var providerCaseIds))
                {
                    foreach (var providerCaseId in providerCaseIds)
                    {
                        if (!scope.Contains(providerCaseId))
                        {
                            scope.Add(providerCaseId);
                            expanded = true;
                        }
                    }
                }
            }
        } while (expanded);

        return scope.ToList();
    }
}
```

**典型场景**：
```
用户单独Run Case2(只有In: projectId={projectId})
→ 级联查找: projectId的Out提供方是Case1
→ 自动拉入Case1一起预处理
→ Case1先处理Out(projectId=12345)
→ Case2再处理In({projectId}→12345)
→ 但Case1的Out如果没被引用，不会级联到依赖Case1的其他Case
```

**与现有代码的关系**：
- 现有 `DependencyResolverService.BuildVariableToTestCasesMap` 已实现 Out变量→TestCaseId 映射
- 现有 `ParameterDependencyService.CheckParameterDependencies` 已实现依赖检查
- `ResolvePreprocessScopeAsync` 是上述能力的组合，新增级联扩展逻辑

### 10.4 B2: 循环依赖检测 → DebugInfo

**现有代码已实现**：
- `DependencyResolverService.PerformTopologicalSort` 中已有循环依赖检测
- 检测到循环时已写入 `DebugInfoCollector.CircularDependency`
- 写入到 `DebugInfoEntity`，Category=Dependency

**两阶段架构下的增强**：
- 预处理阶段调用 `DependencyResolverService.ResolveDependencies` 时，如果检测到循环依赖：
  1. 写入 `DebugInfoCollector.CircularDependency`（已有）
  2. **预处理终止**，不继续执行
  3. 返回错误信息给前端，展示循环路径

```csharp
// PreprocessService 中
var depResult = await _depResolver.ResolveDependencies(suiteId);
if (depResult.HasCircularDependency)
{
    await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
    {
        DebugInfoCollector.CircularDependency(
            cyclePath: depResult.CyclePath,
            testCaseId: null,
            testCaseName: null,
            suggestion: "Remove one of the variable dependencies in the cycle to break the circular reference."
        )
    }, runGuid);

    return new TData<Dictionary<string, string>>
    {
        Tag = 0,
        Message = $"循环依赖: {depResult.CyclePath}"
    };
}
```

### 10.5 B5: BatchRun预处理失败 → DebugInfo红色标注

**场景**：BatchRun中某Case预处理失败（如变量未定义、内置函数计算错误等）。

**处理方案**：
1. 整批失败，不部分执行
2. 写入DebugInfo，**Category=Execution，红色标注**
3. 记录失败的具体原因（哪个Case、哪个变量、什么错误）

```csharp
// BatchPreprocessAsync 中
catch (Exception ex)
{
    await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
    {
        DebugInfoCollector.ExecutionFailed(
            reason: $"Batch预处理失败: Case {failedTestCaseName} - {ex.Message}",
            testCaseId: failedTestCaseId,
            testCaseName: failedTestCaseName,
            suggestion: "检查变量契约是否完整，确保所有In变量都有对应的Out提供方。"
        )
    }, runGuid);

    return new TData<Dictionary<long, Dictionary<string, string>>>
    {
        Tag = 0,
        Message = $"Batch预处理失败: {ex.Message}"
    };
}
```

**前端展示**：DebugInfo中Category=Execution的条目，前端以红色标注显示。

### 10.6 SaveStepLevelOutVariables 处理方案

现有 `UpdateTestCaseRunResultToBatchDetailJob.SaveStepLevelOutVariables` 方法会在AI Agent执行完步骤后，从执行结果中提取Out变量值并保存到变量表。

**v3.0 决策**：
- Out变量的ResolvedValue在预处理阶段已确定
- AI Agent执行过程中不会产生新的Out变量值
- `SaveStepLevelOutVariables` 的逻辑应改为：**仅记录执行结果到RunResult，不更新TestCaseVariableEntity.ResolvedValue**
- 如果AI Agent确实返回了某个变量的实际值，仅作为执行验证（对比预处理值），不覆盖预处理值

---

## 十一、风险与待确认项

| # | 风险/待确认项 | 严重程度 | 建议 |
|---|-------------|---------|------|
| 1 | 移除Global Variable编辑功能后，用户无法在Run前调试变量值 | 中 | 可在Run结果页面展示ResolvedValue供调试 |
| 2 | 移除UserTemp后，DebugMode功能受影响 | 低 | DebugMode可改为控制Trace详细程度 |
| 3 | BatchRun依赖排序依赖隐式规则（Out先于In），未显式声明 | 中 | DependencyResolverService显式排序 |
| 4 | 循环依赖检测可能误报（同变量名不同Case） | 低 | 依赖图按(TestCaseId+UserVarName)去重 |
| 5 | TestCaseEnqueueService中回写TestCaseEntity的代码需移除 | 高 | 加固TestStepComplete隔离 |
| 6 | 前端Global Variable页面需改为只读 | 中 | 前端移除编辑/添加/Reset按钮 |

---

## 十二、PreprocessService 伪代码

```csharp
public class PreprocessService
{
    public async Task<Dictionary<string, string>> PreprocessAsync(
        long testCaseId, long suiteId, string runGuid)
    {
        // Step 1: 收集变量契约（从变量表读取，Save已落库）
        var contracts = await _variableService.GetByTestCaseId(testCaseId, suiteId);
        if (contracts == null || !contracts.Any())
            return new Dictionary<string, string>();

        // Step 2: 建立依赖关系
        var depResolver = new DependencyResolverService();
        var depGraph = depResolver.BuildDependencyGraph(contracts);
        if (depResolver.HasCircularDependency(depGraph))
            throw new InvalidOperationException("循环依赖");

        // Step 3: 排序 - 先Out后In
        var sorted = contracts
            .OrderBy(c => c.step_no ?? 0)
            .ThenBy(c => c.ContractType == VariableContractTypeEnum.Out ? 0 : 1)
            .ToList();

        var resolvedValueMap = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

        // Step 4: 先处理Out变量
        foreach (var contract in sorted.Where(c => c.ContractType == VariableContractTypeEnum.Out))
        {
            string resolvedValue;
            if (contract.ContainsBuiltin)
            {
                resolvedValue = BuiltinVariableManager.Instance
                    .ReplaceDeterministicVariablesAndRecordMapping(contract.OriginalValue);
            }
            else
            {
                resolvedValue = contract.OriginalValue;
            }

            contract.ResolvedValue = resolvedValue;
            contract.LastRunGuid = runGuid;
            resolvedValueMap[contract.UserVarName] = resolvedValue;

            await _variableService.UpdateResolvedValue(
                contract.TestCaseId, contract.UserVarName, resolvedValue, runGuid);
        }

        // Step 5: 再处理In变量
        foreach (var contract in sorted.Where(c => c.ContractType == VariableContractTypeEnum.In))
        {
            string resolvedValue = ResolveInVariable(contract, resolvedValueMap, runGuid);
            contract.ResolvedValue = resolvedValue;
            contract.LastRunGuid = runGuid;
            resolvedValueMap[contract.UserVarName] = resolvedValue;

            await _variableService.UpdateResolvedValue(
                contract.TestCaseId, contract.UserVarName, resolvedValue, runGuid);
        }

        // Step 6: Trace
        await _traceBLL.WriteTraceAsync(new ExecutionTraceEntity
        {
            RunGuid = runGuid,
            Phase = "preprocess_complete",
            Status = "success",
            InputSnapshot = JsonConvert.SerializeObject(contracts.Select(c => c.OriginalValue)),
            OutputSnapshot = JsonConvert.SerializeObject(resolvedValueMap)
        });

        return resolvedValueMap;
    }

    private string ResolveInVariable(
        TestCaseVariableEntity contract,
        Dictionary<string, string> resolvedValueMap,
        string runGuid)
    {
        string originalValue = contract.OriginalValue ?? string.Empty;
        string result = originalValue;

        var matches = Regex.Matches(originalValue, @"\{([^}]+)\}");
        foreach (Match match in matches)
        {
            string varName = match.Groups[1].Value;

            if (resolvedValueMap.TryGetValue(varName, out string resolvedValue))
            {
                result = result.Replace(match.Value, resolvedValue);
            }
            else if (BuiltinVariableManager.Instance.IsBuiltinVariable(varName))
            {
                string builtinValue = BuiltinVariableManager.Instance
                    .ReplaceDeterministicVariablesAndRecordMapping(match.Value);
                result = result.Replace(match.Value, builtinValue);
            }
            else
            {
                throw new PreprocessException(
                    $"Variable '{{varName}}' depends on an Out variable that has not been preprocessed. " +
                    $"Please check the execution order. TestCaseId={contract.TestCaseId}, " +
                    $"InVariable={contract.UserVarName}, RunGuid={runGuid}");
            }
        }

        return result;
    }
}
```

---

## 十三、VariablePoolService 简化方案

### 13.1 简化前后对比

| 功能 | 简化前 | 简化后 |
|------|--------|--------|
| UserTemp变量 | SetVariable/GetVariable/RemoveVariable | **移除** |
| 全局变量缓存 | GetGlobalVariables(30s内存缓存) | **移除**（预处理直接从变量表读） |
| ResetGlobalVariables | 清除UserTemp+恢复状态 | **移除** |
| SaveGlobalVariable | 保存到DB+更新缓存 | **移除** |
| DeleteGlobalVariable | 删除UserTemp | **移除** |
| GetGlobalVariableValue | UserTemp>DB Out | **移除**（预处理直接从变量表读ResolvedValue） |

### 13.2 简化后的职责

VariablePoolService 在两阶段架构下的职责大幅缩减：
- 预处理阶段直接从 `TestCaseVariableEntity` 读取契约和 ResolvedValue
- 不再需要内存变量池（UserTemp 已移除）
- 不再需要缓存（预处理每次都从DB读最新契约，不使用Redis）

**建议**：保留 VariablePoolService 接口但标记为 `[Obsolete]`，逐步迁移到 PreprocessService 直接读取变量表。

---

## 十四、实施任务清单（Tasks）

### Phase 1: 数据库 & Entity 改造

| # | 任务 | 涉及文件 | 优先级 | 依赖 |
|---|------|---------|--------|------|
| T1.1 | TestCaseVariableEntity 新增 ContainsBuiltin、BuiltinExpression、LastRunGuid 字段 | `TestCaseVariableEntity.cs` | P0 | - |
| T1.2 | 生成并执行数据库迁移脚本（ALTER TABLE） | SQL migration | P0 | T1.1 |
| T1.3 | TestCaseVariableListParam 新增 LastRunGuid 筛选参数 | `TestCaseVariableListParam.cs` | P1 | T1.1 |
| T1.4 | TestCaseRunHistoryEntity 确认 RunGuid 字段已有 | `TestCaseRunHistoryEntity.cs` | P0 | - |

### Phase 2: 核心服务开发

| # | 任务 | 涉及文件 | 优先级 | 依赖 |
|---|------|---------|--------|------|
| T2.1 | 新建 PreprocessService：PreprocessAsync / BatchPreprocessAsync | `PreprocessService.cs`（新建） | P0 | T1.2 |
| T2.2 | 新建 PreprocessScopeResolver：ResolvePreprocessScopeAsync | `PreprocessScopeResolver.cs`（新建） | P0 | T1.2 |
| T2.3 | 修改 DependencyResolverService：增加 HasCircularDependency 属性、CyclePath 返回 | `DependencyResolverService.cs` | P0 | - |
| T2.4 | 修改 BuiltinVariableManager：增加 IsBuiltinVariable 判断方法 | `BuiltinVariableManager.cs` | P1 | - |
| T2.5 | 修改 SyncVariablesFromSteps：同时设置 ContainsBuiltin 和 BuiltinExpression | `SyncVariablesFromSteps` 相关代码 | P1 | T1.1 |

### Phase 3: 运行入口改造

| # | 任务 | 涉及文件 | 优先级 | 依赖 |
|---|------|---------|--------|------|
| T3.1 | Run Single Case 入口：生成RunGuid → Save契约 → PreprocessAsync → 执行 | `TestCaseController.cs` / `TestCaseEnqueueService.cs` | P0 | T2.1, T2.2 |
| T3.2 | Run From Standard 入口：同上流程 | `TestCaseController.cs` | P0 | T2.1, T2.2 |
| T3.3 | BatchRun 入口：生成RunGuid → BatchPreprocessAsync → 按依赖顺序执行 | `BatchRunController.cs` / `ExecutionPlanService.cs` | P0 | T2.1, T2.2 |
| T3.4 | TestStepComplete 隔离：确保变量替换不修改DB中的TestStepComplete字段（非Lock→写PreExecContext内存→发Dify→回调写RunResult，Lock→写TestScript字段） | `TestCaseEnqueueService.cs` / `PostTestCaseToAIAgentJob.cs` | P0 | T1.4 |
| T3.5 | 移除 TestCaseEnqueueService 中回写 TestCaseEntity.TestStepComplete 的代码 | `TestCaseEnqueueService.cs` | P0 | T3.4 |

### Phase 4: 移除旧逻辑

| # | 任务 | 涉及文件 | 优先级 | 依赖 |
|---|------|---------|--------|------|
| T4.1 | 移除 VariablePoolService 的 UserTemp 相关方法 | `VariablePoolService.cs` | P1 | T3.1 |
| T4.2 | 移除 ResetGlobalVariables 功能 | `VariablePoolService.cs` + 前端 | P1 | T3.1 |
| T4.3 | 移除 SaveGlobalVariable / UpdateGlobalVariable 功能 | `VariablePoolService.cs` + 前端 | P1 | T3.1 |
| T4.4 | Global Variable 页面改为只读 | 前端组件 | P1 | T4.2, T4.3 |
| T4.5 | SaveStepLevelOutVariables 改为仅记录执行结果 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | P1 | T3.3 |

### Phase 5: Trace & DebugInfo

| # | 任务 | 涉及文件 | 优先级 | 依赖 |
|---|------|---------|--------|------|
| T5.1 | 预处理阶段 Trace 埋点（preprocess_start/dependency/out_resolve/in_resolve/complete） | `PreprocessService.cs` | P1 | T2.1 |
| T5.2 | 循环依赖检测 → DebugInfoCollector.CircularDependency 写入 | `PreprocessService.cs` | P0 | T2.3 |
| T5.3 | BatchRun 预处理失败 → DebugInfoCollector.ExecutionFailed 红色标注 | `PreprocessService.cs` | P1 | T2.1 |
| T5.4 | 前端 DebugInfo 展示：Category=Execution 红色标注 | 前端组件 | P2 | T5.3 |

### Phase 6: 测试 & 验证

| # | 任务 | 涉及文件 | 优先级 | 依赖 |
|---|------|---------|--------|------|
| T6.1 | 单Case Run：Out→In变量替换验证 | 测试用例 | P0 | T3.1 |
| T6.2 | 单Case Run（只有In）：级联查找Out提供方验证 | 测试用例 | P0 | T2.2 |
| T6.3 | BatchRun：多Case依赖顺序验证 | 测试用例 | P0 | T3.3 |
| T6.4 | 循环依赖：检测+DebugInfo验证 | 测试用例 | P0 | T5.2 |
| T6.5 | 内置变量：ContainsBuiltin+BuiltinExpression验证 | 测试用例 | P1 | T2.4 |
| T6.6 | TestStepComplete隔离：模板不被修改验证 | 测试用例 | P0 | T3.4 |
| T6.7 | Global Variable只读验证 | 测试用例 | P1 | T4.4 |

---

## 十五、验收检查清单（Checklist）

### 15.1 预处理核心逻辑

- [ ] **CL-01** RunGuid在点击Run时生成（Run Single / Run From Standard / BatchRun）
- [ ] **CL-02** Save契约先于预处理执行（Save → Preprocess → Execute）
- [ ] **CL-03** 预处理阶段建立Out→In依赖关系
- [ ] **CL-04** 预处理阶段先处理Out变量，再处理In变量
- [ ] **CL-05** In变量从变量表取同名Out变量的ResolvedValue替换 `{xxx}`
- [ ] **CL-06** 所有 `{xxx}` 统一走ResolvedValue，不涉及OriginalValue更新In变量
- [ ] **CL-07** ContainsBuiltin=true时，BuiltinExpression被计算为确定值
- [ ] **CL-08** 预处理完成后，ResolvedValueMap写入变量表（含LastRunGuid）

### 15.2 级联查找

- [ ] **CL-09** 单独Run只有In的Case时，自动级联找到Out提供方Case
- [ ] **CL-10** 级联查找支持多级（CaseA.In→CaseB.Out, CaseB.In→CaseC.Out）
- [ ] **CL-11** Out变量没被引用的Case不会被级联拉入

### 15.3 TestStepComplete / GenPhase_TestScript 隔离

- [ ] **CL-12** TestCaseEntity.TestStepComplete永远含 `{UserVarName}` 占位符，不被修改
- [ ] **CL-13** 非Lock模式：变量替换结果写入`PreExecContext.TestStepComplete`（内存）→ 作为Dify输入参数发送 → AI Agent回调写入`TestCaseRunResultEntity`（间接持久化），但**不写回`TestCaseRunHistoryEntity.TestStepComplete`字段**
- [ ] **CL-13a** Lock模式：变量替换结果写入`LockTestCaseQueryEntity.TestScript`（DB），不修改`LockTestCaseQueryEntity.GenPhase_TestScript`
- [ ] **CL-14** 不存在回写 TestCaseEntity.TestStepComplete 的代码路径

### 15.4 移除旧逻辑

- [ ] **CL-15** UserTemp变量功能已移除（SetVariable/GetVariable/RemoveVariable）
- [ ] **CL-16** ResetGlobalVariables 功能已移除
- [ ] **CL-17** SaveGlobalVariable / UpdateGlobalVariable 功能已移除
- [ ] **CL-18** Global Variable 页面改为只读（无编辑/添加/Reset按钮）
- [ ] **CL-19** SaveStepLevelOutVariables 仅记录执行结果，不覆盖预处理值

### 15.5 DebugInfo & Trace

- [ ] **CL-20** 循环依赖检测写入 DebugInfoCollector.CircularDependency
- [ ] **CL-21** BatchRun预处理失败写入 DebugInfoCollector.ExecutionFailed
- [ ] **CL-22** 前端 DebugInfo Category=Execution 条目红色标注
- [ ] **CL-23** 预处理阶段 Trace 埋点完整（start/dependency/out_resolve/in_resolve/complete）

### 15.6 边界场景

- [ ] **CL-24** 循环依赖：预处理终止，返回循环路径
- [ ] **CL-25** BatchRun预处理失败：整批失败，不部分执行
- [ ] **CL-26** 同一Case既是Out又是In：Out先处理，In后处理
- [ ] **CL-27** RunHistory中TestStepComplete为null：使用TestCaseEntity作为fallback
- [ ] **CL-28** ContainsBuiltin=true但BuiltinExpression为空：SyncVariablesFromSteps同时设置
- [ ] **CL-33** 禁止跨Suite变量引用，级联查找限定在Suite内

### 15.7 预处理与Run绑定

- [ ] **CL-29** 预处理只在Run时触发，Save不触发预处理
- [ ] **CL-30** 没有Run时修改变量值无意义（Global Variable只读）
- [ ] **CL-31** 每次Run生成新的RunGuid，ResolvedValue与RunGuid绑定
- [ ] **CL-32** WriteBack后步骤变化 → 用户手动调整变量 → 走RunFromStart

---

## 十六、跨Suite变量引用：禁止

**决策**：不允许CaseA（Suite1）的In引用CaseB（Suite2）的Out。

**理由**：
1. Suite是变量隔离边界，不同Suite的Case可能在不同环境运行
2. 跨Suite依赖会导致级联查找范围不可控
3. DependencyResolverService 当前按SuiteId查询变量，天然不支持跨Suite
4. 如果需要跨Suite数据传递，应在Suite设计层面合并Case

**实现**：
- `PreprocessScopeResolver.ResolvePreprocessScopeAsync` 限定 `suiteId` 参数
- `TestCaseVariableService.GetBySuiteId` 已按SuiteId筛选
- 前端变量契约编辑时，In变量的候选Out变量仅限同Suite

---

## 十七、架构师Review反馈（10位）

> 以下为10位虚拟架构师基于当前代码库的Review反馈，聚焦重构风险。

### 架构师1：数据一致性风险 🔴

**关注点**：`TestCaseVariableEntity.ResolvedValue` 字段的多写入者问题

**当前代码**：
- `TestCaseVariableService.SaveVariableContractsFromStepsAsync` 写入 ResolvedValue
- `VariablePoolService.GetGlobalVariables` 读取 ResolvedValue（30s缓存）
- `ExecutionPlanService` 执行后更新 ResolvedValue（第453行）
- `UpdateTestCaseRunResultToBatchDetailJob.SaveStepLevelOutVariables` 回调更新 ResolvedValue

**风险**：4个写入者同时操作同一字段，无锁无版本控制，两阶段架构下如果预处理写入的值被Job回调覆盖，则变量值不一致。

**建议**：ResolvedValue 在预处理阶段写入后，标记为"已锁定"，其他写入者只能追加不能覆盖。或引入 `ResolvedValueSource` 字段区分来源。

### 架构师2：TestStepComplete 回写风险 🔴

**关注点**：`TestCaseEnqueueService.UpdateExistingRunHistoryAsync` 第329行

**当前代码**：
```csharp
if (request.UpdateTestCaseEntitySteps)
{
    testCaseEntity.Data.TestStepComplete = testStepCompleteEncoded;
    await _testCaseBLL.SaveForm(testCaseEntity.Data);
}
```

**风险**：虽然已有 `ShouldPreserveTemplate` 保护，但条件判断不够严格。如果 `UpdateTestCaseEntitySteps=true` 且 `ShouldPreserveTemplate=false`，模板仍会被覆盖。两阶段架构要求模板永远不被修改。

**建议**：硬性移除 `UpdateTestCaseEntitySteps` 参数，任何情况下不回写 TestCaseEntity.TestStepComplete。

### 架构师3：VariablePoolService 内存状态风险 🟡

**关注点**：`VariablePoolService` 使用 `ConcurrentDictionary` 存储UserTemp变量

**当前代码**：
- `_variablePool` 和 `_variableSuiteMap` 是静态内存字典
- 多Suite共享同一进程，变量隔离依赖 `SuiteIsolatedKey`
- 服务器重启后所有UserTemp变量丢失

**风险**：两阶段架构移除UserTemp后，需要确保所有引用 `SetVariable/GetVariable/RemoveVariable` 的代码路径都已清理。当前有8+个调用点，遗漏任何一个都会导致运行时异常。

**建议**：分两步——先标记 `[Obsolete]` + 空实现，确认无调用后再删除。

### 架构师4：DependencyResolverService 缓存一致性风险 🟡

**关注点**：`DependencyResolverService` 使用内存 `ConcurrentDictionary` 缓存依赖解析结果（非Redis）

**当前代码**：
- 30分钟缓存过期（进程内ConcurrentDictionary，非Redis）
- 变量契约变更后缓存不会主动失效
- `EnqueueTestCaseBatchAsync` 中使用缓存结果排序

**风险**：用户修改变量契约后（Save），缓存的依赖关系可能过时。预处理阶段如果使用过时的依赖关系，可能导致Out→In传递链路断裂。

**建议**：预处理阶段不使用任何缓存（不使用Redis，也不使用ConcurrentDictionary），每次都从DB重新计算依赖关系。或 Save契约时主动清除缓存。

### 架构师5：RunFromStandardProcessor 替换顺序风险 🟡

**关注点**：`RunFromStandardProcessor` 的替换顺序动态判断

**当前代码**：
- `DetermineOrder` 根据 In参数值是否包含内置变量来决定替换顺序
- `StandardResolutionStrategy.DetermineOrder` 检查每个变量值

**风险**：两阶段架构下，预处理阶段已经确定了所有 ResolvedValue，执行阶段不应该再动态判断替换顺序。如果执行阶段仍然调用 `RunFromStandardProcessor`，可能出现重复替换或顺序错误。

**建议**：两阶段架构下，执行阶段仅做简单字符串替换（`{UserVarName}` → `ResolvedValue`），不再需要 `StandardResolutionStrategy` 的复杂逻辑。`RunFromStandardProcessor` 应简化为纯替换。

### 架构师6：BatchRun 原子性风险 🟡

**关注点**：`EnqueueTestCaseBatchAsync` 逐个入队，非原子操作

**当前代码**：
```csharp
foreach (var request in orderedRequests)
{
    var result = await EnqueueTestCaseAsync(request);
    results.Add(result);
    await Task.Delay(10);
}
```

**风险**：两阶段架构下，BatchRun应先批量预处理所有Case，再逐个入队。如果第3个Case预处理失败，前2个已入队的Case需要回滚。当前代码无回滚机制。

**建议**：BatchRun流程改为：1) 批量预处理（原子性，全成功或全失败）→ 2) 预处理成功后逐个入队。入队阶段失败不影响预处理结果。

### 架构师7：WriteBackProcessor 逆向替换风险 🟠

**关注点**：`WriteBackProcessor` 的两阶段逆向替换

**当前代码**：
- Phase1: OriginalValue → `{UserVarName}`
- Phase2: ResolvedValue → `{UserVarName}`
- 使用 `CompositeReverseResolutionStrategy` 处理复合变量

**风险**：两阶段架构下，TestStepComplete模板永远含 `{UserVarName}`，WriteBack不应该再执行逆向替换。如果WriteBack仍然运行，可能破坏模板中的占位符。

**建议**：两阶段架构下，WriteBack仅更新 RunHistory 副本中的执行结果，不修改 TestCaseEntity 模板。WriteBackProcessor 的逆向替换逻辑可以保留但仅在 RunHistory 副本上操作。

### 架构师8：前端Global Variable页面改造风险 🟠

**关注点**：Global Variable页面从可编辑改为只读

**当前代码**：
- 前端组件支持添加/编辑/删除/Reset临时变量
- 后端API: `SaveGlobalVariable`, `ResetGlobalVariables`, `DeleteGlobalVariable`

**风险**：
1. 前端组件需要移除所有编辑功能，但可能其他页面也引用了这些API
2. 用户习惯了在Global Variable页面调试变量，改为只读后可能影响调试体验
3. DebugMode功能与UserTemp关联，移除后DebugMode行为需重新定义

**建议**：
1. 前端先隐藏编辑按钮，API保留但返回403
2. 在Run结果页面增加ResolvedValue展示，补偿调试体验
3. DebugMode改为控制Trace详细程度

### 架构师9：PreprocessService 与现有 VariableReplacement 体系的关系风险 🟡

**关注点**：新建 PreprocessService 与现有 `RunFromStandardProcessor`/`LockModeProcessor` 的职责重叠

**当前代码**：
- `RunFromStandardProcessor` 负责变量解析+替换
- `LockModeProcessor` 负责Lock模式变量解析+替换
- `ForwardProcessorBase` 定义了完整的处理流程

**风险**：PreprocessService 接管了变量解析职责后，现有 Processor 的 `ResolveInputVariablesAsync` 变得冗余。如果不清理，可能出现：
1. 预处理解析一次，执行阶段又解析一次（双重解析）
2. 两次解析结果不一致

**建议**：明确两阶段职责边界：
- 预处理阶段：PreprocessService 负责解析变量值，写入 ResolvedValue
- 执行阶段：Processor 仅读取 ResolvedValue 做字符串替换，不再调用 `ResolveInputVariablesAsync`

### 架构师10：数据库迁移与现有数据兼容性风险 🟠

**关注点**：TestCaseVariableEntity 新增3个字段的迁移

**当前代码**：
- `TestCaseVariableEntity` 现有12个字段
- 新增 `ContainsBuiltin`、`BuiltinExpression`、`LastRunGuid`

**风险**：
1. 现有数据 `ContainsBuiltin` 默认为 false，但部分 OriginalValue 实际包含 `{datetime}` 等内置变量
2. 现有数据 `LastRunGuid` 为 null，需要一次性回填
3. `BuiltinExpression` 为 null，需要从 OriginalValue 中提取

**建议**：
1. 迁移脚本中增加数据回填逻辑：扫描所有 OriginalValue 含 `{datetime}` 等模式的记录，设置 `ContainsBuiltin=true` 和 `BuiltinExpression`
2. LastRunGuid 不回填，null 表示未运行过
3. 迁移脚本需在测试环境验证后再上生产

---

### 架构师Review风险汇总

| 风险等级 | 数量 | 关键风险 |
|---------|------|---------|
| 🔴 高 | 2 | ResolvedValue多写入者、TestStepComplete回写 |
| 🟡 中 | 4 | 内存状态清理、缓存一致性、替换顺序、双重解析 |
| 🟠 低 | 3 | BatchRun原子性、WriteBack逆向、数据库迁移 |
| 🟢 建议 | 1 | 前端改造补偿调试体验 |

**必须先解决的高风险项**：
1. **R1**: ResolvedValue 写入者收敛——预处理写入后，其他路径只读
2. **R2**: 硬性移除 `UpdateTestCaseEntitySteps`，确保模板不被修改

---

## 十八、Detail页面Run Standard预处理提示信息

### 18.1 设计原则

- 点击 Run Standard 时，如果该Case有变量契约，在预处理阶段展示提示信息
- 如果没有变量契约，不显示预处理信息
- 提示信息按预处理顺序输出，展示变量名和ResolvedValue

### 18.2 交互流程

```
用户点击 Run Standard
    ↓
前端调用 API: CreateTestCaseStandardRun
    ↓
后端执行:
    1. 生成 RunGuid
    2. Save契约（如有变更）
    3. 预处理（级联查找 → 依赖排序 → Out解析 → In解析）
    4. 返回 PreprocessInfo（变量处理顺序和值）
    5. 入队执行
    ↓
前端展示预处理提示:
    ┌─────────────────────────────────────────┐
    │  🔄 预处理完成                           │
    │                                         │
    │  Out变量:                                │
    │  1. projectId = "PROJ-001"              │
    │  2. siteUrl = "https://example.com"     │
    │                                         │
    │  In变量:                                 │
    │  1. {projectId} → "PROJ-001"            │
    │  2. {siteUrl} → "https://example.com"   │
    │                                         │
    │  级联Case: CaseA (提供Out: projectId)    │
    └─────────────────────────────────────────┘
```

### 18.3 API设计

**修改 `CreateTestCaseStandardRun` 返回值**：

```csharp
public class CreateTestCaseStandardRunResult
{
    public int Tag { get; set; }
    public string Message { get; set; }
    public string RunHistoryId { get; set; }
    public PreprocessInfo PreprocessInfo { get; set; }
}

public class PreprocessInfo
{
    public bool HasVariables { get; set; }
    public List<PreprocessVariableItem> OutVariables { get; set; }
    public List<PreprocessVariableItem> InVariables { get; set; }
    public List<PreprocessCascadeItem> CascadeCases { get; set; }
}

public class PreprocessVariableItem
{
    public string UserVarName { get; set; }
    public string OriginalValue { get; set; }
    public string ResolvedValue { get; set; }
    public int Order { get; set; }
}

public class PreprocessCascadeItem
{
    public long TestCaseId { get; set; }
    public string TestCaseName { get; set; }
    public List<string> ProvidedVariables { get; set; }
}
```

### 18.4 前端展示逻辑

```typescript
// 伪代码
if (result.PreprocessInfo?.HasVariables) {
    showPreprocessNotification(result.PreprocessInfo);
} else {
    // 无变量，不显示预处理信息
}
```

**展示规则**：
1. `HasVariables=false` → 不显示任何预处理信息
2. `HasVariables=true` → 按顺序展示Out和In变量
3. 级联Case信息单独展示（如果有）
4. 提示信息3秒后自动消失，或用户可手动关闭
5. 提示信息使用 Info 级别（蓝色/灰色），非Error级别

### 18.5 无变量场景

当Case没有变量契约时：
- `PreprocessInfo.HasVariables = false`
- 前端不显示预处理提示
- 直接进入执行阶段，无额外UI变化

---

## 十九、补充Checklist

- [ ] **CL-34** 跨Suite变量引用：级联查找限定在Suite内，不跨Suite
- [ ] **CL-35** Detail页面Run Standard：有变量时展示预处理提示
- [ ] **CL-36** Detail页面Run Standard：无变量时不显示预处理提示
- [ ] **CL-37** 预处理提示按Out→In顺序输出变量名和ResolvedValue
- [ ] **CL-38** 级联Case信息在预处理提示中展示
- [ ] **CL-39** ResolvedValue写入者收敛：预处理写入后其他路径只读（R1）
- [ ] **CL-40** 硬性移除UpdateTestCaseEntitySteps，模板不被修改（R2）
- [ ] **CL-41** 执行阶段Processor仅读取ResolvedValue做替换，不再调用ResolveInputVariablesAsync
- [ ] **CL-42** 数据库迁移脚本含数据回填逻辑（ContainsBuiltin/BuiltinExpression）

---

## 二十、架构师Review处理方案（R3~R10）

> 以下为架构师3~10 Review反馈的具体处理方案，含代码定位和改造步骤。

### R3: VariablePoolService 内存状态清理 🟡

**问题**：移除UserTemp后，需清理所有 `SetVariable/GetVariable/RemoveVariable` 调用点。

**调用点全量清单**：

| # | 文件 | 行号 | 调用方法 | 改造方案 |
|---|------|------|---------|---------|
| 1 | `ForwardProcessorBase.cs` | L197 | `new VariablePoolService()` | 改为从PreprocessService读取ResolvedValue |
| 2 | `TestCaseVariableService.cs` | L214 | `SetVariable` | 移除，预处理阶段统一写入DB |
| 3 | `TestCaseVariableService.cs` | L260 | `GetVariable` | 移除，从TestCaseVariableEntity.ResolvedValue读取 |
| 4 | `TestCaseVariableService.cs` | L306 | `GetVariable` | 移除，同上 |
| 5 | `ExecutionPlanService.cs` | L440 | `SetVariable` | 移除，预处理阶段已确定Out值 |
| 6 | `ExecutionPlanService.cs` | L516-518 | `SetVariable` (SetVariableOverride) | 移除，Global Variable只读 |
| 7 | `ExecutionPlanService.cs` | L585-587 | `ResetGlobalVariables` | 移除 |
| 8 | `ExecutionPlanService.cs` | L569-571 | `SaveGlobalVariables` | 移除 |
| 9 | `ExecutionPlanService.cs` | L603-605 | `DeleteGlobalVariable` | 移除 |
| 10 | `ExecutionPlanService.cs` | L698 | `SetVariable` | 移除，预处理阶段已确定Out值 |
| 11 | `TestCaseVariableManager.cs` | L905 | `new VariablePoolService()` | 改为从DB读取 |
| 12 | `TestCaseVariableManager.cs` | L909 | `GetGlobalVariableValue` | 改为从DB读取 |
| 13 | `TestCaseVariableManager.cs` | L257 | `SaveGlobalVariable` | 移除 |
| 14 | `TestCaseVariableManager.cs` | L340 | `SaveGlobalVariables` | 移除 |
| 15 | `TestCaseExecutionService.cs` | L178 | `new VariablePoolService()` | 改为从DB读取 |
| 16 | `TestCaseExecutionService.cs` | L349 | `GetGlobalVariableValue` | 改为从DB读取 |
| 17 | `LockVariableReplacementService.cs` | L18, L48 | `new VariablePoolService()` / `GetGlobalVariableValue` | 改为从DB读取 |
| 18 | `PostTestCaseToAIAgentJob.cs` | L708, L716 | `new VariablePoolService()` / `GetGlobalVariableValue` | 改为从DB读取 |
| 19 | `SuiteController.cs` (WebApi) | L575-586 | `SetVariableOverride` | 移除API |
| 20 | `SuiteController.cs` (WebApi) | L616 | `ResetGlobalVariables` | 移除API |
| 21 | `SuiteController.cs` (WebApi) | L1091 | `SaveGlobalVariable` | 移除API |
| 22 | `SuiteController.cs` (WebApi) | L1182 | `DeleteGlobalVariable` | 移除API |
| 23 | `SuiteController.cs` (Web) | L102-105 | `SetVariableOverride` | 移除 |
| 24 | `VariablePassingTests.cs` | L83-231 | `SetVariable/GetVariable` | 重写测试用例 |

**改造步骤**：
1. **Phase A**：`VariablePoolService` 中 `SetVariable/GetVariable/RemoveVariable` 标记 `[Obsolete]`，空实现（不抛异常，仅LogHelper.Warn）
2. **Phase B**：逐个替换调用点，从 `VariablePoolService` → `TestCaseVariableService`（直接读DB）
3. **Phase C**：确认无调用后，删除 `VariablePoolService` 的 UserTemp 相关代码

### R4: DependencyResolverService 缓存一致性 🟡

**问题**：Save契约后缓存不失效，预处理可能用过时依赖关系。

**当前代码**：`DependencyResolverService` 使用内存 `ConcurrentDictionary` 缓存（非Redis），30分钟过期。

**处理方案**：预处理阶段**不使用任何缓存**（不使用Redis，也不使用内存ConcurrentDictionary），每次从DB重新读取。

```csharp
// PreprocessService 中调用
var depResult = await _depResolver.ResolveDependencies(suiteId, useCache: false);
```

**改造步骤**：
1. `DependencyResolverService.ResolveDependencies` 增加 `bool useCache = true` 参数
2. 预处理阶段传 `useCache: false`，直接从DB读取最新变量契约
3. BatchRun排序等非关键场景可继续用内存缓存（ConcurrentDictionary），**不引入Redis**
4. `TestCaseVariableService.SaveVariableContractsFromStepsAsync` 完成后主动调用 `_depResolver.InvalidateCache(suiteId)`
5. **不引入Redis**：所有缓存均为进程内 `ConcurrentDictionary`，服务器重启自然清空

### R5: RunFromStandardProcessor 替换顺序简化 🟡

**问题**：预处理已确定ResolvedValue，执行阶段不应再动态判断替换顺序。

**处理方案**：执行阶段简化为**纯字符串替换**。

```csharp
// 改造后的执行阶段逻辑
public class SimplifiedExecutionProcessor
{
    public string ReplaceVariablesFromResolvedMap(
        string content, Dictionary<string, string> resolvedValueMap)
    {
        foreach (var kvp in resolvedValueMap)
        {
            content = content.Replace($"{{{kvp.Key}}}", kvp.Value);
        }
        return content;
    }
}
```

**改造步骤**：
1. 新建 `SimplifiedExecutionProcessor`，仅做 `{UserVarName}` → `ResolvedValue` 替换
2. `RunFromStandardProcessor` / `LockModeProcessor` 标记 `[Obsolete]`
3. 执行阶段调用 `SimplifiedExecutionProcessor`
4. `ForwardProcessorBase.ResolveInputVariablesAsync` 不再被调用
5. `StandardResolutionStrategy.DetermineOrder` 不再被调用
6. 保留 `WriteBackProcessor` 和 `GenPhaseProcessor`（逆向替换仍需要）

### R6: BatchRun 原子性 🟡

**问题**：逐个入队非原子，预处理失败无回滚。

**处理方案**：**先批量预处理，再逐个入队**。

```csharp
// 改造后的 BatchRun 流程
public async Task<BatchEnqueueResult> EnqueueTestCaseBatchAsync(
    List<EnqueueTestCaseRequest> requests, long suiteId)
{
    var runGuid = Guid.NewGuid().ToString();

    // Phase 1: 批量预处理（原子性）
    var testCaseIds = requests.Select(r => r.TestCaseId).ToList();
    var preprocessResult = await _preprocessService.BatchPreprocessAsync(
        testCaseIds, suiteId, runGuid);

    if (!preprocessResult.Success)
    {
        // 整批失败，写入DebugInfo
        return new BatchEnqueueResult { TotalFailed = requests.Count };
    }

    // Phase 2: 逐个入队（预处理已成功，入队失败不影响变量值）
    var results = new List<EnqueueTestCaseResult>();
    foreach (var request in orderedRequests)
    {
        var result = await EnqueueTestCaseAsync(request);
        results.Add(result);
    }

    return new BatchEnqueueResult { Results = results };
}
```

**改造步骤**：
1. `TestCaseEnqueueService.EnqueueTestCaseBatchAsync` 前置 `BatchPreprocessAsync`
2. 预处理失败 → 整批返回错误 + DebugInfo
3. 预处理成功 → 逐个入队（入队失败仅影响单个Case，不影响变量值）
4. 入队阶段失败不需要回滚预处理结果（ResolvedValue已写入DB，下次Run可复用）

### R7: WriteBackProcessor 逆向替换 🟠

**问题**：WriteBack可能破坏模板中的 `{UserVarName}` 占位符。

**处理方案**：WriteBack仅在 **RunHistory副本** 上操作，不修改 TestCaseEntity。

**当前代码**：WriteBackProcessor 已在 RunHistory 副本上操作（通过 `TestCaseExecutionService`），但需确认无回写 TestCaseEntity 的路径。

**改造步骤**：
1. 审计 `WriteBackProcessor` 的所有输出路径，确认无回写 TestCaseEntity
2. 移除 `TestCaseEnqueueService` 中 `UpdateTestCaseEntitySteps=true` 的所有赋值
3. 硬性移除 `EnqueueTestCaseRequest.UpdateTestCaseEntitySteps` 属性
4. 移除 `CreateNewRunHistoryAsync` 和 `UpdateExistingRunHistoryAsync` 中回写 TestCaseEntity 的代码块

**涉及代码**：
- `TestCaseController.cs` L2202: `UpdateTestCaseEntitySteps = true` → 删除此行
- `TestCaseController.cs` L2256: `UpdateTestCaseEntitySteps = true` → 删除此行
- `TestCaseController.cs` L2313: `UpdateTestCaseEntitySteps = false` → 删除此行
- `TestCaseEnqueueService.cs` L264-275: `if (request.UpdateTestCaseEntitySteps ...)` → 删除整个代码块
- `TestCaseEnqueueService.cs` L328-335: `if (request.UpdateTestCaseEntitySteps)` → 删除整个代码块

### R8: 前端Global Variable页面改造 🟠

**问题**：改为只读后影响调试体验。

**处理方案**：分3步渐进改造。

**Step 1: 后端API降级**
- `SuiteController.SaveGlobalVariable` → 返回403 + "Global Variable is read-only in two-phase architecture"
- `SuiteController.ResetGlobalVariables` → 返回403
- `SuiteController.DeleteGlobalVariable` → 返回403
- `SuiteController.SetVariableOverride` → 返回403
- API不删除，仅降级，避免前端调用报500

**Step 2: 前端隐藏编辑功能**
- Global Variable弹窗移除"添加"、"编辑"、"Reset"按钮
- 保留"查看"功能，展示变量名+OriginalValue+ResolvedValue
- 如果Case有变量，展示预处理后的ResolvedValue

**Step 3: 补偿调试体验**
- Run结果页面增加"变量解析"Tab，展示本次Run的ResolvedValueMap
- DebugMode改为控制Trace详细程度（Level 1-5，已有 `SuiteEntity.DebugInfoLevel`）

### R9: PreprocessService 与现有 VariableReplacement 体系 🟡

**问题**：PreprocessService接管变量解析后，Processor的 `ResolveInputVariablesAsync` 冗余，可能导致双重解析。

**处理方案**：明确两阶段职责边界，消除双重解析。

| 阶段 | 职责 | 调用链 |
|------|------|--------|
| 预处理 | PreprocessService: 解析变量值，写入ResolvedValue | `PreprocessService.PreprocessAsync` → `TestCaseVariableService.UpdateResolvedValue` |
| 执行 | SimplifiedExecutionProcessor: 读取ResolvedValue做字符串替换 | `SimplifiedExecutionProcessor.ReplaceVariablesFromResolvedMap` → `VariableReplacementHelper.ReplaceVariablesInJson` |

**改造步骤**：
1. `ForwardProcessorBase.ResolveInputVariablesAsync` 不再被调用
2. `ForwardProcessorBase.ProcessAsync` 中的 `ResolveInputVariablesAsync` 调用替换为从DB读取ResolvedValue
3. `RunFromStandardProcessor` / `LockModeProcessor` / `RunFromStartProcessor` 的 `ResolveInputVariablesAsync` 实现标记 `[Obsolete]`
4. `VariablePoolService.GetGlobalVariableValue` 不再被调用（已在R3中处理）
5. 执行阶段不再需要 `StandardResolutionStrategy.DetermineOrder`（已在R5中处理）

**关键代码路径变更**：
```
改造前:
  RunFromStandard → RunFromStandardProcessor.ProcessAsync
    → ResolveInputVariablesAsync (从VariablePoolService读取)
    → DetermineOrder (动态判断替换顺序)
    → ApplyReplacement (替换变量)

改造后:
  RunFromStandard → PreprocessService.PreprocessAsync (预处理)
  RunFromStandard → SimplifiedExecutionProcessor (执行)
    → 从DB读取ResolvedValue
    → ReplaceVariablesFromResolvedMap (纯替换)
```

### R10: 数据库迁移与数据回填 🟠

**问题**：新增3个字段，现有数据需回填。

**迁移脚本**：

```sql
-- Step 1: 新增字段
ALTER TABLE TestCaseVariableEntity ADD ContainsBuiltin BIT DEFAULT 0;
ALTER TABLE TestCaseVariableEntity ADD BuiltinExpression VARCHAR(500) NULL;
ALTER TABLE TestCaseVariableEntity ADD LastRunGuid VARCHAR(50) NULL;

-- Step 2: 数据回填 - ContainsBuiltin 和 BuiltinExpression
-- 识别 OriginalValue 中包含内置变量模式的记录
UPDATE TestCaseVariableEntity
SET ContainsBuiltin = 1,
    BuiltinExpression = '{datetime}'
WHERE OriginalValue LIKE '%{datetime}%'
  AND ContainsBuiltin = 0;

UPDATE TestCaseVariableEntity
SET ContainsBuiltin = 1,
    BuiltinExpression = '{date}'
WHERE OriginalValue LIKE '%{date}%'
  AND OriginalValue NOT LIKE '%{datetime}%'
  AND ContainsBuiltin = 0;

UPDATE TestCaseVariableEntity
SET ContainsBuiltin = 1,
    BuiltinExpression = '{timestamp}'
WHERE OriginalValue LIKE '%{timestamp}%'
  AND ContainsBuiltin = 0;

UPDATE TestCaseVariableEntity
SET ContainsBuiltin = 1,
    BuiltinExpression = '{random}'
WHERE OriginalValue LIKE '%{random}%'
  AND ContainsBuiltin = 0;

-- Step 3: LastRunGuid 不回填，NULL表示未运行过

-- Step 4: 验证回填结果
SELECT 
    ContainsBuiltin,
    COUNT(*) AS Count,
    STRING_AGG(DISTINCT BuiltinExpression, ', ') AS BuiltinExpressions
FROM TestCaseVariableEntity
GROUP BY ContainsBuiltin
ORDER BY ContainsBuiltin;
```

**回填验证**：
1. 在测试环境执行迁移脚本
2. 验证 `ContainsBuiltin=1` 的记录数是否与预期一致
3. 验证 `BuiltinExpression` 值是否正确
4. 确认 `LastRunGuid` 全部为 NULL
5. 运行一次Case，验证 `LastRunGuid` 被正确写入

---

## 二十一、处理方案优先级排序

| 优先级 | 风险项 | 改造范围 | 建议顺序 |
|--------|-------|---------|---------|
| P0 | R1: ResolvedValue多写入者收敛 | 4个写入点 | 第1步 |
| P0 | R2: TestStepComplete回写移除 | 5个代码点 | 第2步 |
| P0 | R10: 数据库迁移+回填 | SQL脚本 | 第3步 |
| P1 | R3: VariablePoolService清理 | 24个调用点 | 第4步 |
| P1 | R9: 双重解析消除 | Processor体系 | 第5步 |
| P1 | R5: 执行阶段简化 | 新建SimplifiedExecutionProcessor | 第6步 |
| P1 | R4: 缓存一致性 | DependencyResolverService | 第7步 |
| P1 | R6: BatchRun原子性 | EnqueueTestCaseBatchAsync | 第8步 |
| P2 | R7: WriteBack隔离确认 | 审计+移除回写 | 第9步 |
| P2 | R8: 前端Global Variable改造 | 3步渐进 | 第10步 |

---

## 二十二、In变量依赖Out未预处理报错规则

### 22.1 规则定义

预处理In变量时，如果 `{xxx}` 对应的Out变量在当前RunGuid下的ResolvedValueMap中不存在，**立即报错终止预处理**。

**报错信息（英文）**：
```
Variable '{varName}' depends on an Out variable that has not been preprocessed. 
Please check the execution order. TestCaseId={testCaseId}, InVariable={userVarName}, RunGuid={runGuid}
```

### 22.2 触发条件

| 条件 | 结果 |
|------|------|
| `{xxx}` 在 resolvedValueMap 中找到 | 正常替换 |
| `{xxx}` 是内置变量（datetime等） | 计算内置值替换 |
| `{xxx}` 既不在 resolvedValueMap 也不是内置变量 | **报错终止** |

### 22.3 报错后的处理

1. **单Case Run**：返回错误给前端，展示报错信息
2. **BatchRun**：整批失败，DebugInfo红色标注报错信息
3. **级联查找**：正常情况下级联查找已补全Out提供方Case，此报错仅在级联查找失败（如Out变量确实不存在于Suite内）时触发

### 22.4 与级联查找的关系

级联查找（`PreprocessScopeResolver`）在预处理**之前**执行，负责补全Case范围。如果级联查找成功补全了所有Out提供方，则预处理时不会触发此报错。

此报错是**安全网**，覆盖以下边界情况：
- 级联查找因数据不一致未找到Out提供方
- Out变量在同一Suite内不存在（用户定义错误）
- 级联查找的Case范围不完整（理论上不应发生）

---

## 二十三、全场景预处理/执行分流审查

### 23.1 分流总览

| # | 场景 | 预处理阶段 | 执行阶段 | 分流状态 |
|---|------|-----------|---------|---------|
| S1 | Detail页面Save按钮 | ❌不触发 | ❌不触发 | ✅已分流 |
| S2 | SyncVariablesFromSteps | ❌不触发 | ❌不触发 | ✅已分流 |
| S3 | RunFromStart | ✅触发（级联→依赖→Out→In） | SimplifiedExecutionProcessor纯替换 | ✅已分流 |
| S4 | RunFromStandard | ✅触发（级联→依赖→Out→In） | SimplifiedExecutionProcessor纯替换 | ✅已分流 |
| S5 | BatchRun(Standard) | ✅触发（级联补全→批量预处理） | 逐个入队，SimplifiedExecutionProcessor纯替换 | ✅已分流 |
| S6 | BatchRun(Lock) | ✅触发（级联补全→批量预处理） | 逐个入队，SimplifiedExecutionProcessor纯替换 | ✅已分流 |
| S7 | Global Variable页面 | ❌不触发（只读） | ❌不触发 | ✅已分流 |
| S8 | Case间Out→In传递 | ✅预处理阶段建立依赖，先Out后In | 执行阶段从ResolvedValueMap替换 | ✅已分流 |
| S9 | WriteBack逆向替换 | ❌不触发 | 仅在RunHistory副本操作，不回写模板 | ✅已分流 |
| S10 | AI Agent回调更新Out | ❌不触发 | SaveStepLevelOutVariables仅记录执行结果 | ✅已分流 |
| S11 | 内置变量{datetime} | ✅预处理阶段计算确定值 | 执行阶段直接替换 | ✅已分流 |
| S12 | TestStepComplete/GenPhase_TestScript隔离 | ❌模板不被修改 | 非Lock→写`PreExecContext.TestStepComplete`(内存)→发Dify→回调写`TestCaseRunResultEntity`(间接持久化)；Lock→写`LockTestCaseQueryEntity.TestScript`(DB) | ✅已分流 |
| S13 | Trace埋点 | ✅预处理阶段埋点(preprocess_start/complete) | ✅执行阶段埋点(execution_start/complete) | ✅已分流 |
| S14 | 循环依赖检测 | ✅预处理阶段检测 | ❌不涉及 | ✅已分流 |
| S15 | In变量依赖Out未预处理 | ✅预处理阶段报错终止 | ❌不涉及 | ✅已分流 |
| S16 | 级联查找Case范围 | ✅预处理前执行ResolvePreprocessScope | ❌不涉及 | ✅已分流 |
| S17 | BatchRun预处理失败 | ✅整批失败+DebugInfo | ❌不涉及 | ✅已分流 |
| S18 | DebugMode | ❌不触发 | 控制Trace详细程度(Level 1-5) | ✅已分流 |

### 23.2 分流验证结论

**所有场景均已通过预处理/执行两阶段分流，无遗漏。**

关键分流规则：
1. **只有Run操作触发预处理**（RunFromStart/RunFromStandard/BatchRun）
2. **Save操作只写契约，不触发预处理**
3. **预处理阶段完成所有变量解析**（级联查找→依赖排序→Out解析→In解析→报错检测）
4. **执行阶段仅做字符串替换**（从ResolvedValueMap读取，`{xxx}`→值）
5. **模板永远不被修改**（`TestCaseEntity.TestStepComplete`和`LockTestCaseQueryEntity.GenPhase_TestScript`是模板；替换结果写入`PreExecContext.TestStepComplete`(非Lock,内存→发Dify→回调写RunResult间接持久化)或`LockTestCaseQueryEntity.TestScript`(Lock,DB)）
6. **Global Variable只读**（不允许Run前修改变量值）

---

## 二十四、R6 BatchRun级联补全逻辑（详细设计）

### 24.1 核心问题

BatchRun时，用户选择的Case列表可能不完整——某些Case的In变量依赖了列表外Case的Out变量。需要级联补全，确保所有依赖的Out提供方Case都被纳入预处理范围。

### 24.2 级联补全规则

| 规则 | 说明 |
|------|------|
| R1 | 初始Case列表中所有In变量 → 查找Out提供方Case → 纳入范围 |
| R2 | 被纳入的Case如果也有In变量 → 继续级联查找 |
| R3 | 被纳入的Case如果有Out变量但没被引用 → 不级联到依赖它的Case |
| R4 | 级联查找限定在Suite内，不跨Suite |
| R5 | 如果级联查找后仍有In变量找不到Out提供方 → 预处理报错（见22节） |
| R6 | BatchRun和单Case Run使用同一个级联函数，只是初始输入不同 |

### 24.3 统一级联函数设计

```csharp
public class PreprocessScopeResolver
{
    public async Task<PreprocessScopeResult> ResolvePreprocessScopeAsync(
        List<long> initialTestCaseIds, long suiteId)
    {
        var scope = new HashSet<long>(initialTestCaseIds);
        var cascadeChain = new List<CascadeStep>();
        var unresolvedInVars = new List<UnresolvedInVariable>();

        var allVariables = await _variableService.GetBySuiteId(suiteId);

        var outVarToCase = allVariables
            .Where(v => v.ContractType == VariableContractTypeEnum.Out)
            .GroupBy(v => v.UserVarName)
            .ToDictionary(g => g.Key, g => g.Select(v => v.TestCaseId).ToList());

        bool expanded;
        int iteration = 0;
        do
        {
            expanded = false;
            iteration++;

            var inVars = allVariables
                .Where(v => scope.Contains(v.TestCaseId)
                         && v.ContractType == VariableContractTypeEnum.In)
                .ToList();

            foreach (var inVar in inVars)
            {
                var matches = Regex.Matches(inVar.OriginalValue ?? "", @"\{([^}]+)\}");
                foreach (Match match in matches)
                {
                    string varName = match.Groups[1].Value;
                    if (BuiltinVariableManager.Instance.IsBuiltinVariable(varName))
                        continue;

                    if (outVarToCase.TryGetValue(varName, out var providerCaseIds))
                    {
                        foreach (var providerCaseId in providerCaseIds)
                        {
                            if (!scope.Contains(providerCaseId))
                            {
                                scope.Add(providerCaseId);
                                expanded = true;
                                cascadeChain.Add(new CascadeStep
                                {
                                    Iteration = iteration,
                                    TriggerCaseId = inVar.TestCaseId,
                                    TriggerVarName = inVar.UserVarName,
                                    RequiredVarName = varName,
                                    AddedCaseId = providerCaseId,
                                    Reason = $"In variable '{{{varName}}}' requires Out from Case {providerCaseId}"
                                });
                            }
                        }
                    }
                    else
                    {
                        if (!scope.Any(c => allVariables.Any(v =>
                            v.TestCaseId == c
                            && v.ContractType == VariableContractTypeEnum.Out
                            && v.UserVarName == varName)))
                        {
                            unresolvedInVars.Add(new UnresolvedInVariable
                            {
                                TestCaseId = inVar.TestCaseId,
                                UserVarName = inVar.UserVarName,
                                RequiredVarName = varName,
                                Reason = $"No Out variable '{{{varName}}}' found in Suite {suiteId}"
                            });
                        }
                    }
                }
            }
        } while (expanded);

        return new PreprocessScopeResult
        {
            ResolvedScope = scope.ToList(),
            InitialCaseIds = initialTestCaseIds.ToList(),
            CascadeChain = cascadeChain,
            UnresolvedInVariables = unresolvedInVars,
            HasUnresolved = unresolvedInVars.Any(),
            TotalCasesInScope = scope.Count,
            AddedByCascade = scope.Count - initialTestCaseIds.Count
        };
    }
}

public class PreprocessScopeResult
{
    public List<long> ResolvedScope { get; set; }
    public List<long> InitialCaseIds { get; set; }
    public List<CascadeStep> CascadeChain { get; set; }
    public List<UnresolvedInVariable> UnresolvedInVariables { get; set; }
    public bool HasUnresolved { get; set; }
    public int TotalCasesInScope { get; set; }
    public int AddedByCascade { get; set; }
}

public class CascadeStep
{
    public int Iteration { get; set; }
    public long TriggerCaseId { get; set; }
    public string TriggerVarName { get; set; }
    public string RequiredVarName { get; set; }
    public long AddedCaseId { get; set; }
    public string Reason { get; set; }
}

public class UnresolvedInVariable
{
    public long TestCaseId { get; set; }
    public string UserVarName { get; set; }
    public string RequiredVarName { get; set; }
    public string Reason { get; set; }
}
```

### 24.4 单Case Run级联场景

```
用户单独Run Case2（只有In: projectId={projectId}, siteUrl={siteUrl}）

ResolvePreprocessScopeAsync([Case2], Suite1):
  Iteration 1:
    Case2.In[projectId] → Out提供方: Case1 → 纳入Case1
    Case2.In[siteUrl]   → Out提供方: Case1 → Case1已在scope中，跳过
  Iteration 2:
    Case1.In[token]     → Out提供方: Case3 → 纳入Case3
  Iteration 3:
    Case3 无In变量 → 结束

结果: ResolvedScope = [Case2, Case1, Case3]
      CascadeChain = [
        {Iter=1, Trigger=Case2, Required=projectId, Added=Case1},
        {Iter=2, Trigger=Case1, Required=token, Added=Case3}
      ]
      AddedByCascade = 2

预处理顺序（按依赖拓扑排序）: Case3 → Case1 → Case2
```

### 24.5 BatchRun级联场景

```
用户BatchRun [Case4, Case5]（Suite1）

Case4: Out=orderId, In=productId
Case5: In=orderId, In=siteUrl

ResolvePreprocessScopeAsync([Case4, Case5], Suite1):
  Iteration 1:
    Case4.In[productId] → Out提供方: Case1 → 纳入Case1
    Case5.In[orderId]   → Out提供方: Case4 → Case4已在scope中，跳过
    Case5.In[siteUrl]   → Out提供方: Case1 → Case1已在scope中，跳过
  Iteration 2:
    Case1.In[token]     → Out提供方: Case3 → 纳入Case3
  Iteration 3:
    Case3 无In变量 → 结束

结果: ResolvedScope = [Case4, Case5, Case1, Case3]
      CascadeChain = [
        {Iter=1, Trigger=Case4, Required=productId, Added=Case1},
        {Iter=2, Trigger=Case1, Required=token, Added=Case3}
      ]
      AddedByCascade = 2

预处理顺序: Case3 → Case1 → Case4 → Case5
```

### 24.6 BatchRun完整流程（含级联补全）

```csharp
public async Task<BatchEnqueueResult> EnqueueTestCaseBatchAsync(
    List<EnqueueTestCaseRequest> requests, long suiteId)
{
    var runGuid = Guid.NewGuid().ToString();
    var initialTestCaseIds = requests.Select(r => r.TestCaseId).ToList();

    // Phase 0: 级联补全Case范围
    var scopeResult = await _scopeResolver.ResolvePreprocessScopeAsync(
        initialTestCaseIds, suiteId);

    if (scopeResult.HasUnresolved)
    {
        var unresolvedMsg = string.Join("; ",
            scopeResult.UnresolvedInVariables.Select(u =>
                $"Case {u.TestCaseId}.{u.UserVarName}: {u.Reason}"));

        await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
        {
            DebugInfoCollector.ExecutionFailed(
                reason: $"BatchRun cascade resolution failed: {unresolvedMsg}",
                testCaseId: null,
                testCaseName: null,
                suggestion: "Ensure all In variables have corresponding Out variables within the same Suite."
            )
        }, runGuid);

        return new BatchEnqueueResult
        {
            Tag = 0,
            Message = $"BatchRun cascade resolution failed: {unresolvedMsg}"
        };
    }

    // Phase 1: 批量预处理（含级联补全的Case）
    var preprocessResult = await _preprocessService.BatchPreprocessAsync(
        scopeResult.ResolvedScope, suiteId, runGuid);

    if (!preprocessResult.Success)
    {
        await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
        {
            DebugInfoCollector.ExecutionFailed(
                reason: $"Batch preprocess failed: {preprocessResult.Message}",
                testCaseId: null,
                testCaseName: null,
                suggestion: "Check variable contracts and dependency order."
            )
        }, runGuid);

        return new BatchEnqueueResult
        {
            Tag = 0,
            Message = $"Batch preprocess failed: {preprocessResult.Message}"
        };
    }

    // Phase 2: 按依赖顺序入队（仅入队用户选择的Case，级联补全的Case也会入队）
    var depResult = await _depResolver.ResolveDependencies(suiteId, useCache: false);
    var orderedScopeIds = depResult.ExecutionOrder
        .Where(id => scopeResult.ResolvedScope.Contains(id))
        .ToList();

    var results = new List<EnqueueTestCaseResult>();
    foreach (var testCaseId in orderedScopeIds)
    {
        var request = requests.FirstOrDefault(r => r.TestCaseId == testCaseId);
        if (request != null)
        {
            var result = await EnqueueTestCaseAsync(request);
            results.Add(result);
        }
        else
        {
            var cascadeRequest = new EnqueueTestCaseRequest
            {
                TestCaseId = testCaseId,
                SuiteId = suiteId,
                RunGuid = runGuid
            };
            var result = await EnqueueTestCaseAsync(cascadeRequest);
            results.Add(result);
        }
    }

    return new BatchEnqueueResult
    {
        Tag = 1,
        Message = $"Batch enqueued {results.Count} cases " +
                  $"(initial: {initialTestCaseIds.Count}, " +
                  $"cascade added: {scopeResult.AddedByCascade})",
        Results = results,
        CascadeInfo = new CascadeInfo
        {
            InitialCaseIds = initialTestCaseIds,
            CascadeAddedCaseIds = scopeResult.ResolvedScope
                .Except(initialTestCaseIds).ToList(),
            CascadeChain = scopeResult.CascadeChain
        }
    };
}
```

### 24.7 BatchRun返回结构

```csharp
public class BatchEnqueueResult
{
    public int Tag { get; set; }
    public string Message { get; set; }
    public List<EnqueueTestCaseResult> Results { get; set; }
    public CascadeInfo CascadeInfo { get; set; }
}

public class CascadeInfo
{
    public List<long> InitialCaseIds { get; set; }
    public List<long> CascadeAddedCaseIds { get; set; }
    public List<CascadeStep> CascadeChain { get; set; }
}
```

### 24.8 级联补全与预处理报错的关系

```
级联补全(Phase 0) → 成功 → 批量预处理(Phase 1) → 成功 → 入队(Phase 2)
                   → 失败(有未解析In) → 整批失败 + DebugInfo
                                        → 成功但In变量替换时Out未预处理 → 报错终止 + DebugInfo
```

- **Phase 0 失败**：级联查找后仍有In变量找不到Out提供方 → 整批失败
- **Phase 1 失败**：级联查找成功但预处理时Out变量解析失败 → 整批失败
- **Phase 1 中In变量报错**：`{xxx}` 不在 resolvedValueMap → 触发第22节的报错规则

---

## 二十五、补充Checklist（v5.0）

- [ ] **CL-43** In变量依赖Out未预处理时报错（英文提示）
- [ ] **CL-44** 报错信息包含varName、testCaseId、userVarName、runGuid
- [ ] **CL-45** BatchRun级联补全：初始Case列表+级联添加Case=完整预处理范围
- [ ] **CL-46** 单Case Run级联补全：只有In的Case自动拉入Out提供方
- [ ] **CL-47** 级联补全支持多级（CaseA.In→CaseB.Out, CaseB.In→CaseC.Out）
- [ ] **CL-48** 级联补全结果返回CascadeChain（迭代轮次、触发Case、添加Case）
- [ ] **CL-49** BatchRun返回CascadeInfo（初始CaseIds + 级联添加CaseIds）
- [ ] **CL-50** 级联补全后仍有未解析In变量 → 整批失败 + DebugInfo
- [ ] **CL-51** BatchRun入队按依赖拓扑排序，级联补全的Case也入队
- [ ] **CL-52** 全场景预处理/执行分流审查通过（见23节）
- [ ] **CL-53** 不使用Redis缓存，所有缓存均为进程内ConcurrentDictionary
- [ ] **CL-54** 预处理阶段不使用任何缓存，每次从DB读取最新数据
- [ ] **CL-55** 非关键场景（BatchRun排序等）可使用内存ConcurrentDictionary缓存

---

## 二十六、前端场景审查（v6.0 新增）

> 基于前端代码库的全面审查，聚焦Run后前端交互场景的覆盖完整性。

### 26.1 前端Run流程现状 vs Spec设计

#### Run From Standard（Detail页面）

**当前前端代码**：[useRunMonitor.ts](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/commponents/testCasePage/useRunMonitor.ts)

```
runSteps() → saveTestCaseSteps() → setRunPhase('saving')
           → 构建variableContracts → 检查Out重复
           → createTestCaseStandardRun(params)
           → setRunPhase('submitting') → Tag=1 → setRunPhase('waiting') → startPolling()
```

**Spec设计流程**：

```
runSteps() → saveTestCaseSteps() → setRunPhase('saving')
           → createTestCaseStandardRun(params)
           → setRunPhase('preprocessing') → 展示PreprocessInfo
           → setRunPhase('submitting') → Tag=1 → setRunPhase('waiting') → startPolling()
```

**Gap清单**：

| # | 遗漏项 | 严重度 | 当前代码 | Spec要求 | 改造方案 |
|---|--------|--------|---------|---------|---------|
| F1 | 前端未接收PreprocessInfo | 🔴高 | `createTestCaseStandardRun` 返回 `{Tag, Message, Data}`，前端只判断Tag | 后端返回 `PreprocessInfo`（Out/In变量解析结果、级联Case信息），前端需解析并展示 | 后端API返回结构增加 `PreprocessInfo` 字段；前端新增 `PreprocessNotification` 组件展示 |
| F2 | runPhase缺少preprocessing阶段 | 🔴高 | `runPhase: 'idle' \| 'saving' \| 'submitting' \| 'waiting'` | 需在saving和submitting之间插入 `'preprocessing'` 阶段 | 前端 `useRunMonitor.ts` 扩展runPhase类型，增加 `'preprocessing'`；`RunResultsPanel.tsx` 增加preprocessing阶段的UI展示 |
| F3 | 前端variableContracts构建逻辑 | 🟡中 | 前端在runSteps中自行构建variableContracts（L340-368），含Out重复检查 | 两阶段架构下预处理在后端完成，前端variableContracts仍需传（Save契约用），但Out重复检查可移至后端 | 保留前端variableContracts传递（Save契约需要），Out重复检查改为后端预处理阶段校验 |
| F4 | 预处理提示信息展示组件 | 🔴高 | 无 | Spec十八节要求：有变量时展示预处理提示，无变量时不显示 | 新增 `PreprocessNotification` 组件，在runPhase='preprocessing'时展示 |

#### Run From Start（Detail页面）

**当前前端代码**：

```
handleRunFromStart() → setRunPhase('submitting')
                     → createTestCaseMonitorRun({TestCaseId, environmentId})
                     → Tag=1 → setRunPhase('waiting') → startPolling()
```

**Gap清单**：

| # | 遗漏项 | 严重度 | 说明 |
|---|--------|--------|------|
| F5 | RunFromStart缺少preprocessing阶段 | 🔴高 | RunFromStart同样需要预处理（标准化→SyncVariables→预处理），但前端runPhase在fromStart模式下只有submitting和waiting。需增加preprocessing阶段。 |
| F6 | RunFromStart不传variableContracts | 🟡中 | RunFromStart调用`createTestCaseMonitorRun`只传TestCaseId和environmentId，后端需自行SyncVariablesFromSteps并预处理。前端无需改动，但spec需明确后端处理逻辑。 |

#### BatchRun（RunPass页面）

**当前前端代码**：[ExecuteTestCasesStep.tsx](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/RunPass/components/ExecuteTestCasesStep.tsx)

```
handleBatchRunAll() → createTestCaseRunBatch({modules, environmentId})
                    → Tag=1 → message.success → fetchTableData()
```

**Gap清单**：

| # | 遗漏项 | 严重度 | 说明 |
|---|--------|--------|------|
| F7 | BatchRun前端无预处理提示 | 🔴高 | BatchRun调用后只显示成功/失败消息，没有展示预处理信息（级联补全了哪些Case、变量解析结果等）。需新增BatchRun预处理结果展示。 |
| F8 | BatchRun预处理失败前端展示 | 🟡中 | BatchRun预处理失败时后端返回Tag=0+Message，前端只显示message.error。需确保DebugInfo Drawer能展示BatchRun的预处理失败信息（Category=Execution红色标注）。 |
| F9 | BatchRun参数传递 | 🟡中 | 当前只传modules和environmentId，两阶段架构下后端需自行收集变量契约并预处理。前端无需改动。 |

### 26.2 Global Variable页面改造

**当前前端代码**：[GlobalVariableModal.tsx](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/Site/components/GlobalVariableModal.tsx)

**需移除的功能**：

| # | 当前功能 | 代码位置 | 改造方案 |
|---|---------|---------|---------|
| F10a | 添加变量按钮 (`+ Add Variable`) | L295-300 | 移除按钮，移除`handleAddVariable`方法 |
| F10b | 变量名编辑 (Input组件) | L100-107 | 改为纯文本展示 `<span>` |
| F10c | 变量值编辑 (Input组件) | L119-128 | 改为纯文本展示 `<span>`，展示ResolvedValue（如有）或OriginalValue |
| F10d | 删除变量按钮 (×) | L131-139 | 移除删除按钮，移除`handleRemoveVariable`方法 |
| F10e | Save按钮 | L279-290 | 移除Save按钮，移除`handleSave`方法 |
| F10f | Reset按钮 | L265-274 | 移除Reset按钮，移除`handleReset`方法 |
| F10g | Notice提示（"You can edit to override"） | L302-304 | 修改提示文案为"Variables are read-only. Values are resolved during preprocessing at Run time." |

**需新增的功能**：

| # | 新功能 | 说明 |
|---|--------|------|
| F11 | 展示ResolvedValue列 | 新增"Resolved Value"列，展示预处理后的值（LastRunGuid不为空时显示ResolvedValue，否则显示"—") |
| F12 | 展示LastRunGuid信息 | 可选：在Tooltip中展示最后一次运行的RunGuid |

### 26.3 Run结果展示增强

**当前前端代码**：[RunResultsPanel.tsx](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/commponents/testCasePage/RunResultsPanel.tsx)

**需新增的功能**：

| # | 新功能 | 说明 |
|---|--------|------|
| F13 | "变量解析"Tab/区域 | 在Run结果页面增加变量解析展示区域，显示本次Run的ResolvedValueMap（补偿Global Variable只读后的调试体验） |
| F14 | DebugInfo Execution类别红色标注 | [DebugInfoDrawer](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/components/DebugInfoDrawer/index.tsx) 中Category=Execution的条目，增加红色边框或背景色标注 |

### 26.4 ExecutionTrace面板更新

**当前前端代码**：[ExecutionTracePanel.tsx](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/commponents/testCasePage/ExecutionTracePanel.tsx)

**需新增的Phase映射**：

| # | 当前PHASE_NAMES | 需新增 |
|---|----------------|--------|
| F15a | PreExec_ReplaceVars | `preprocess_start` → 'Preprocess Start' |
| F15b | - | `preprocess_dependency` → 'Dependency Resolution' |
| F15c | - | `preprocess_out_resolve` → 'Out Variable Resolution' |
| F15d | - | `preprocess_in_resolve` → 'In Variable Resolution' |
| F15e | - | `preprocess_complete` → 'Preprocess Complete' |

**RunGuid传递**：

| # | 说明 |
|---|------|
| F16 | 当前通过`detail.RunGuid`查询Trace。两阶段架构下RunGuid在Run时生成，需确保：1) 后端在RunHistory创建时写入RunGuid；2) 前端在Run成功后从API响应中获取最新RunGuid并更新detail |

### 26.5 前端改造任务清单

| # | 任务 | 涉及文件 | 优先级 | 依赖 |
|---|------|---------|--------|------|
| TF-1 | useRunMonitor扩展runPhase类型，增加`'preprocessing'` | `useRunMonitor.ts` | P0 | 后端API返回PreprocessInfo |
| TF-2 | RunResultsPanel增加preprocessing阶段UI展示 | `RunResultsPanel.tsx` | P0 | TF-1 |
| TF-3 | 新增PreprocessNotification组件（展示预处理变量结果） | 新建组件 | P0 | TF-1 |
| TF-4 | createTestCaseStandardRun返回值解析PreprocessInfo | `useRunMonitor.ts` | P0 | 后端API改造 |
| TF-5 | createTestCaseMonitorRun返回值解析PreprocessInfo | `useRunMonitor.ts` | P0 | 后端API改造 |
| TF-6 | GlobalVariableModal改为只读（移除编辑/添加/Reset/Save） | `GlobalVariableModal.tsx` | P1 | 后端API降级(403) |
| TF-7 | GlobalVariableModal新增ResolvedValue列 | `GlobalVariableModal.tsx` | P1 | 后端返回ResolvedValue |
| TF-8 | RunResultsPanel增加"变量解析"展示区域 | `RunResultsPanel.tsx` | P2 | 后端返回ResolvedValueMap |
| TF-9 | DebugInfoDrawer Execution类别红色标注 | `DebugInfoDrawer/index.tsx` | P1 | - |
| TF-10 | ExecutionTracePanel新增预处理Phase映射 | `ExecutionTracePanel.tsx` | P1 | 后端Trace埋点 |
| TF-11 | BatchRun预处理结果展示（级联信息+变量解析） | `ExecuteTestCasesStep.tsx` | P1 | 后端API返回CascadeInfo |
| TF-12 | RunGuid前端更新逻辑（Run后刷新detail.RunGuid） | `testCasePage.tsx` | P1 | 后端API返回RunGuid |

### 26.6 前端场景交叉验证矩阵

| 前端场景 | 预处理提示 | 结果展示 | DebugInfo | Trace | Global Variable |
|---------|-----------|---------|-----------|-------|----------------|
| Run From Standard | ✅需新增(F1/F2/F4) | ✅已有 | ✅已有 | ✅需更新(F15) | - |
| Run From Start | ✅需新增(F5) | ✅已有 | ✅已有 | ✅需更新(F15) | - |
| BatchRun | ✅需新增(F7) | ✅已有 | ✅需增强(F8/F14) | ✅需更新(F15) | - |
| Global Variable弹窗 | - | - | - | - | 🔴需改造(F10-F12) |
| Run结果页面 | - | ✅需增强(F13) | ✅需增强(F14) | - | - |
| Save按钮 | ❌不涉及 | - | - | - | - |

---

## 二十七、补充Checklist（v6.0 前端审查）

- [ ] **CL-56** 前端runPhase扩展：增加`'preprocessing'`阶段（saving→preprocessing→submitting→waiting）
- [ ] **CL-57** Run From Standard：前端接收并展示PreprocessInfo（Out/In变量解析结果）
- [ ] **CL-58** Run From Standard：无变量时不显示预处理提示
- [ ] **CL-59** Run From Start：前端接收并展示PreprocessInfo
- [ ] **CL-60** BatchRun：前端展示级联补全信息（CascadeInfo）和变量解析结果
- [ ] **CL-61** BatchRun预处理失败：DebugInfo Drawer中Execution类别红色标注
- [ ] **CL-62** Global Variable页面改为只读：移除添加/编辑/删除/Save/Reset按钮
- [ ] **CL-63** Global Variable页面新增ResolvedValue列展示
- [ ] **CL-64** Global Variable页面Notice文案更新为"Variables are read-only"
- [ ] **CL-65** Run结果页面增加"变量解析"展示区域（ResolvedValueMap）
- [ ] **CL-66** DebugInfoDrawer：Category=Execution条目红色边框/背景标注
- [ ] **CL-67** ExecutionTracePanel：新增预处理阶段Phase映射（preprocess_start/dependency/out_resolve/in_resolve/complete）
- [ ] **CL-68** Run后前端更新detail.RunGuid（从API响应获取最新RunGuid）
- [ ] **CL-69** 前端variableContracts构建逻辑保留（Save契约需要），Out重复检查改为后端校验
- [ ] **CL-70** 后端API返回结构：CreateTestCaseStandardRun/CreateTestCaseMonitorRun增加PreprocessInfo字段
- [ ] **CL-71** 后端API返回结构：CreateTestCaseRunBatch增加CascadeInfo字段

---

## 二十八、Suite页面BatchRun场景审查（v6.0 新增）

> 基于Suite页面（McpTestSuite.tsx / TestSuite.tsx）的BatchRun代码审查，覆盖Lock和非Lock两种执行模式。

### 28.1 Suite页面运行入口梳理

Suite页面共有**5种运行操作**，每种操作的API调用和执行模式不同：

| # | 操作 | 前端方法 | 后端API | 执行模式 | 前端文件位置 |
|---|------|---------|---------|---------|------------|
| S1 | 单个Run | `handleRunSingle` | `createTestCaseRun` | RunFromStart | [McpTestSuite.tsx:2637](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/McpTestSuite/McpTestSuite.tsx#L2637) |
| S2 | Batch Run With Log | `handleRunBatch` | `CreateTestGroupRunHistory` | BatchRun(带日志) | [McpTestSuite.tsx:2874](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/McpTestSuite/McpTestSuite.tsx#L2874) |
| S3 | Force Run（队列中） | `handleForceRunQueue` | `createTestCaseRunBatch` | BatchRun(强制) | [McpTestSuite.tsx:1599](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/McpTestSuite/McpTestSuite.tsx#L1599) |
| S4 | Lock Script（单个） | `handleLockScript` | `lockTestCaseQuery` / `unLock` | Lock/Unlock | [McpTestSuite.tsx:2655](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/McpTestSuite/McpTestSuite.tsx#L2655) |
| S5 | Lock Script（批量） | `handleLockScripts` | `lockTestCaseQuery` | Lock | [McpTestSuite.tsx:2717](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/McpTestSuite/McpTestSuite.tsx#L2717) |

### 28.2 Lock模式 vs 非Lock模式的核心差异

#### 当前代码中的处理逻辑

**后端 `CreateTestCaseRunBatch`**（[TestCaseController.cs:1882](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L1882)）：

```
1. FetchTestCasesForBatchAsync → 获取Case列表
   - Modules模式：只取 IsLockQuery=true 的Case
   - TestCaseIds模式：取所有指定Case
   - SuiteId模式：取Suite下所有Case
2. StandardizeIfNeededAsync → 非Lock且无`TestCaseEntity.TestStepComplete`的Case先标准化
3. SaveVariableContractsBatchAsync → 保存变量契约
4. ProcessAllTestCaseVariablesAsync → 逐个处理变量替换
   - IsLockQuery=true → TemplatePreserve（保留`TestCaseRunHistoryEntity.TestStepComplete`原内容，不做替换；变量替换在执行阶段：读`GenPhase_TestScript`→替换→写`LockTestCaseQueryEntity.TestScript`）
   - IsLockQuery=false → TemplatePreserve（保留`TestCaseRunHistoryEntity.TestStepComplete`原内容，不做替换；变量替换在执行阶段：读`RunHistory.TestStepComplete`→替换→写`PreExecContext.TestStepComplete`）
5. CreateOrUpdateRunHistoryBatchAsync → 入队执行
```

**`ProcessTestCaseVariables`**（[TestCaseController.cs:2099](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L2099)）：

```
当前逻辑：统一使用 TemplatePreserve 模式（Controller层不做变量替换，仅存储模板到RunHistory）
- IsLockQuery=true → TemplatePreservingProcessor 直接返回`TestCaseRunHistoryEntity.TestStepComplete`原内容，不做任何替换
- IsLockQuery=false → TemplatePreservingProcessor 直接返回`TestCaseRunHistoryEntity.TestStepComplete`原内容，不做任何替换
（变量替换统一延迟到Job层PreExec_ReplaceVariables执行）
```

**`TemplatePreservingProcessor`**（[TemplatePreservingProcessor.cs](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Service/AIMCPPlaywright/VariableReplacement/TemplatePreservingProcessor.cs)）：

```
IsLockQuery=true → 直接返回原内容（不替换）
IsLockQuery=false → 检查是否Base64 JSON，是则返回，否则包装为TestStepEntity
```

**`LockModeProcessor`**（[LockModeProcessor.cs](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Service/AIMCPPlaywright/VariableReplacement/LockModeProcessor.cs)）：

```
在Job执行阶段处理：
1. DecodeContent → Base64解码GenPhase_TestScript为Python脚本
2. ResolveInputVariablesAsync → 从变量池获取In变量值
3. ApplyReplacement → ReplaceVariables（纯文本替换{uservarname}）
4. EncodeResult → Base64编码写入TestScript字段（不回写GenPhase_TestScript）
```

#### 两阶段架构下的Lock模式设计

| 阶段 | Lock模式 | 非Lock模式 |
|------|---------|-----------|
| **预处理阶段** | ✅ 仍需执行：解析Out变量值→写入ResolvedValueMap；解析In变量依赖→从ResolvedValueMap获取值 | ✅ 执行：解析Out变量值→写入ResolvedValueMap；解析In变量依赖→从ResolvedValueMap获取值 |
| **执行阶段-读** | 从`LockTestCaseQueryEntity.GenPhase_TestScript`读取模板 | 从`TestCaseRunHistoryEntity.TestStepComplete`读取快照 |
| **执行阶段-写** | 替换结果写入`LockTestCaseQueryEntity.TestScript`（DB持久化），**不修改GenPhase_TestScript** | 替换结果写入`PreExecContext.TestStepComplete`（内存）→ 发Dify → AI Agent回调写入`TestCaseRunResultEntity`（间接持久化），**不修改TestStepComplete字段** |
| **替换方式** | `ReplaceVariables`（纯文本替换，Python脚本） | `ReplaceVariablesInJson`（JSON结构替换） |

### 28.3 Suite页面BatchRun场景Gap清单

| # | 遗漏项 | 严重度 | 当前代码 | Spec要求 | 改造方案 |
|---|--------|--------|---------|---------|---------|
| S-G1 | `handleRunSingle`无预处理提示 | 🔴高 | 调用`createTestCaseRun`后只显示成功/失败消息 | 两阶段架构下需展示PreprocessInfo | 后端`createTestCaseRun`返回PreprocessInfo；前端增加preprocessing阶段展示 |
| S-G2 | `handleRunBatch`(With Log)无预处理提示 | 🔴高 | 调用`CreateTestGroupRunHistory`后只显示成功消息 | BatchRun需展示级联补全信息和变量解析结果 | 后端`CreateTestGroupRunHistory`返回CascadeInfo+PreprocessInfo；前端展示 |
| S-G3 | `handleForceRunQueue`无预处理提示 | 🟡中 | 调用`createTestCaseRunBatch`后只显示成功消息 | 需展示预处理信息 | 后端`createTestCaseRunBatch`返回PreprocessInfo；前端展示 |
| S-G4 | Lock模式预处理阶段：Out变量解析 | 🔴高 | 当前`TemplatePreservingProcessor`对Lock模式直接跳过，不做任何变量处理 | 两阶段架构下Lock模式的Out变量也需在预处理阶段解析并写入ResolvedValueMap | 预处理阶段不区分Lock/非Lock，统一解析所有Out/In变量 |
| S-G5 | Lock模式执行阶段：变量替换来源 | 🔴高 | 当前`LockModeProcessor`从`ResolveFromVariablePoolAsync`（变量池/DB）获取变量值 | 两阶段架构下应从预处理阶段的ResolvedValueMap获取 | `LockModeProcessor`改为从ResolvedValueMap读取，不再调用`ResolveFromVariablePoolAsync` |
| S-G6 | Lock模式BatchRun：Modules模式只取Lock Case | 🟡中 | `FetchTestCasesForBatchAsync`在Modules模式下只取`IsLockQuery=true`的Case | 两阶段架构下级联补全可能需要加入非Lock的Case（提供Out变量） | 级联补全逻辑需考虑：如果Lock Case的In变量依赖非Lock Case的Out变量，需将非Lock Case也纳入预处理范围 |
| S-G7 | `handleLockScript`/`handleLockScripts`：Lock操作后无预处理 | 🟠低 | Lock操作只是标记状态，不涉及Run | 两阶段架构下Lock操作不触发预处理，预处理只在Run时触发 | 无需改动，Lock操作仅标记IsLockQuery状态 |
| S-G8 | `handleRunBatch`使用`CreateTestGroupRunHistory`而非`createTestCaseRunBatch` | 🟡中 | 两个API的入参和逻辑不同 | 需确认`CreateTestGroupRunHistory`是否也走两阶段预处理 | 统一为走`createTestCaseRunBatch`，或在`CreateTestGroupRunHistory`中也加入预处理逻辑 |

### 28.4 Lock模式预处理/执行分流审查

| 场景 | 预处理阶段 | 执行阶段 | 状态 |
|------|-----------|---------|------|
| Lock Case单独Run | 解析Out变量→ResolvedValueMap；解析In变量依赖→从ResolvedValueMap获取 | 读`GenPhase_TestScript`→替换→写`LockTestCaseQueryEntity.TestScript` | ✅ 已路由 |
| Lock Case在BatchRun中 | 同上，级联补全依赖的Out提供方Case | 同上 | ✅ 已路由 |
| Lock Case的Out变量被非Lock Case引用 | Out变量正常解析→ResolvedValueMap；非Lock Case从ResolvedValueMap获取In值 | 非Lock Case读`RunHistory.TestStepComplete`→替换→写`PreExecContext.TestStepComplete` | ✅ 已路由 |
| 非Lock Case的Out变量被Lock Case引用 | Out变量正常解析→ResolvedValueMap；Lock Case从ResolvedValueMap获取In值 | Lock Case读`GenPhase_TestScript`→替换→写`LockTestCaseQueryEntity.TestScript` | ✅ 已路由 |
| Lock Case无变量 | 预处理阶段跳过（无VariableContract） | 直接执行`LockTestCaseQueryEntity.GenPhase_TestScript` | ✅ 已路由 |
| Lock Case的GenPhase_TestScript为空 | 预处理阶段正常；执行阶段报错 | 执行阶段：`LockTestCaseQueryEntity.GenPhase_TestScript`为空→错误 | ❌ 需补充错误处理 |
| Modules模式BatchRun（只含Lock Case） | 级联补全可能需加入非Lock Case | 非Lock Case也需入队执行 | ❌ 需补充级联逻辑 |

### 28.5 Lock模式关键代码改造点

#### 1. 预处理阶段：统一处理Lock和非Lock

```csharp
public async Task<Dictionary<string, string>> PreprocessAsync(
    long testCaseId, long suiteId, string runGuid)
{
    var contracts = await CollectVariableContracts(testCaseId, suiteId);
    if (!contracts.Any()) return new Dictionary<string, string>();

    var sortedContracts = SortByDependency(contracts);
    var resolvedValueMap = new Dictionary<string, string>();

    foreach (var contract in sortedContracts)
    {
        if (contract.Type == VariableContractType.Out)
        {
            string resolvedValue = ResolveOutVariable(contract, runGuid);
            resolvedValueMap[contract.UserVarName] = resolvedValue;
            await SaveResolvedValue(contract, resolvedValue, runGuid);
        }
        else if (contract.Type == VariableContractType.In)
        {
            string resolvedValue = ResolveInVariable(contract, resolvedValueMap, runGuid);
            resolvedValueMap[contract.UserVarName] = resolvedValue;
            await SaveResolvedValue(contract, resolvedValue, runGuid);
        }
    }

    return resolvedValueMap;
}
```

> 预处理阶段**不区分Lock/非Lock**，统一解析所有变量契约。Lock模式仅在执行阶段区分替换方式。

#### 2. 执行阶段：Lock模式从ResolvedValueMap替换

```csharp
private async Task<string> ProcessLockModeExecution(
    TestCaseRunHistoryEntity historyEntity, 
    Dictionary<string, string> resolvedValueMap)
{
    var lockRecords = await _lockTestCaseQueryService.GetList(
        new LockTestCaseQueryListParam 
        { 
            TestCaseId = historyEntity.TestCaseId, 
            SuiteId = historyEntity.SuiteId 
        });

    foreach (var step in lockRecords.Where(r => r.IsStepLock))
    {
        if (string.IsNullOrEmpty(step.GenPhase_TestScript)) continue;

        string script = Base64Decode(step.GenPhase_TestScript);
        script = VariableReplacementHelper.ReplaceVariables(script, resolvedValueMap);
        step.TestScript = Base64Encode(script);
    }

    return Base64Encode(/* processed steps */);
}
```

> **表归属说明（代码验证）**：
> - **非Lock模式**：读`TestCaseRunHistoryEntity.TestStepComplete`（模板快照）→替换→写`PreExecContext.TestStepComplete`（内存）→ 作为`inputDIC["testStepComplete"]`发送给Dify → AI Agent执行后回调写入`TestCaseRunResultEntity`（间接持久化），**不修改`TestCaseRunHistoryEntity.TestStepComplete`字段**
>   - 代码证据：[PostTestCaseToAIAgentJob.cs:847](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L847) `context.TestStepComplete = processedSteps;`
>   - 代码证据：[PostTestCaseToAIAgentJob.cs:930](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L930) `{ "testStepComplete", context.TestStepComplete }` → 发送给Dify
>   - 注释：`// 不保存处理后的步骤回 TestStepComplete，以保持原始模板不变`
> - **Lock模式**：读`LockTestCaseQueryEntity.GenPhase_TestScript`（脚本模板）→替换→写`LockTestCaseQueryEntity.TestScript`（DB），**不修改GenPhase_TestScript**
>   - 代码证据：[LockVariableReplacementService.cs:82-84](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs#L82) `lockEntity.TestScript = SecurityHelper.Base64Encoded(genPhaseScript);`
> - **关键区别**：非Lock替换结果通过Dify→RunResult间接持久化到DB（但不修改TestStepComplete字段）；Lock替换结果直接持久化到DB的TestScript字段

#### 3. 前端：Suite页面BatchRun预处理提示

```
handleRunBatch() → CreateTestGroupRunHistory(params)
                 → setBatchRunPhase('preprocessing') → 展示PreprocessInfo
                 → setBatchRunPhase('executing') → 展示运行队列
```

### 28.6 Suite页面运行操作前端改造任务

| # | 任务 | 涉及文件 | 优先级 | 说明 |
|---|------|---------|--------|------|
| TS-1 | `handleRunSingle`增加预处理提示 | `McpTestSuite.tsx` / `TestSuite.tsx` | P0 | 后端`createTestCaseRun`返回PreprocessInfo |
| TS-2 | `handleRunBatch`增加预处理提示 | `McpTestSuite.tsx` / `TestSuite.tsx` | P0 | 后端`CreateTestGroupRunHistory`返回CascadeInfo+PreprocessInfo |
| TS-3 | `handleForceRunQueue`增加预处理提示 | `McpTestSuite.tsx` / `TestSuite.tsx` | P1 | 后端`createTestCaseRunBatch`返回PreprocessInfo |
| TS-4 | 后端`ProcessTestCaseVariables`改造：Lock模式走预处理 | `TestCaseController.cs` | P0 | 移除`TemplatePreservingProcessor`对Lock模式的跳过逻辑，统一走预处理 |
| TS-5 | `LockModeProcessor`改造：从ResolvedValueMap替换 | `LockModeProcessor.cs` | P0 | 不再调用`ResolveFromVariablePoolAsync`，改为从预处理阶段的ResolvedValueMap读取 |
| TS-6 | `FetchTestCasesForBatchAsync`级联补全 | `TestCaseController.cs` | P1 | Modules模式下级联补全非Lock Case（提供Out变量的Case） |
| TS-7 | `CreateTestGroupRunHistory`增加预处理逻辑 | `TestGroupController.cs` | P1 | 统一走两阶段预处理 |

### 28.7 Suite页面场景交叉验证矩阵

| Suite页面操作 | 预处理提示 | Lock模式处理 | 级联补全 | 结果展示 |
|-------------|-----------|------------|---------|---------|
| 单个Run (S1) | ❌需新增(S-G1) | ✅已路由 | ✅已路由 | ✅已有 |
| Batch Run With Log (S2) | ❌需新增(S-G2) | ✅已路由 | ✅已路由 | ✅已有 |
| Force Run (S3) | ❌需新增(S-G3) | ✅已路由 | ✅已路由 | ✅已有 |
| Lock Script (S4) | ❌不涉及 | ✅仅标记状态 | ❌不涉及 | ✅已有 |
| Batch Lock Script (S5) | ❌不涉及 | ✅仅标记状态 | ❌不涉及 | ✅已有 |
| Lock Case Run (预处理) | - | ❌当前跳过(S-G4) | ❌需补充(S-G6) | - |
| Lock Case Run (执行) | - | ❌当前从DB读(S-G5) | - | - |

---

## 二十九、补充Checklist（v6.0 Suite页面BatchRun审查）

- [ ] **CL-72** Suite页面`handleRunSingle`：前端接收并展示PreprocessInfo
- [ ] **CL-73** Suite页面`handleRunBatch`：前端接收并展示CascadeInfo+PreprocessInfo
- [ ] **CL-74** Suite页面`handleForceRunQueue`：前端接收并展示PreprocessInfo
- [ ] **CL-75** 预处理阶段统一处理Lock和非Lock Case的变量（不区分IsLockQuery）
- [ ] **CL-76** Lock模式执行阶段：`LockModeProcessor`从ResolvedValueMap替换，不再调用`ResolveFromVariablePoolAsync`
- [ ] **CL-77** Lock模式执行阶段：使用`ReplaceVariables`（纯文本替换，Python脚本）
- [ ] **CL-78** 非Lock模式执行阶段：使用`ReplaceVariablesInJson`（JSON结构替换）
- [ ] **CL-79** Modules模式BatchRun级联补全：Lock Case的In变量依赖非Lock Case的Out变量时，自动纳入非Lock Case
- [ ] **CL-80** Lock Case的GenPhase_TestScript为空时，执行阶段报错提示"GenPhase_TestScript is empty for locked step"
- [ ] **CL-81** `CreateTestGroupRunHistory` API增加两阶段预处理逻辑
- [ ] **CL-82** `ProcessTestCaseVariables`改造：移除`TemplatePreservingProcessor`对Lock模式的跳过逻辑
- [ ] **CL-83** Suite页面运行队列展示预处理阶段状态（preprocessing→executing）

---

## 三十、GenPhase_TestScript 完整生命周期与 EditView/RunView 数据源分离 (v7.0)

### 30.1 GenPhase_TestScript 完整生命周期

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    GenPhase_TestScript 完整生命周期                          │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  1. 生成阶段（PostExec，非Lock Case首次运行后）                               │
│     UpdateTestCaseRunResultToBatchDetailJob.GenerateGenPhaseTestScript()    │
│     ├─ 读取 TestCaseRunResultEntity.TestScript（AI执行后的实际脚本）          │
│     ├─ 逆向替换：将ActualValue替换为{UserVarName}占位符                      │
│     │   ├─ GenPhaseProcessor.GenerateGenPhaseTestScript()                   │
│     │   └─ VariableReplacementHelper.SmartReplaceWithCache()                │
│     └─ 写入 TestCaseRunResultEntity.GenPhase_TestScript ← 保存到RunResult表 │
│                                                                             │
│  2. 复制阶段（AutoLock，步骤PASS后自动锁定）                                  │
│     BatchLockProcessor.AutoLockPassedStepsAsync()                           │
│     ├─ 读取 TestCaseRunResultEntity.GenPhase_TestScript                     │
│     ├─ PreserveVariablePlaceholdersInGenPhaseTestScript()                   │
│     │   ├─ Base64解码GenPhase_TestScript                                    │
│     │   ├─ ReplaceActualValuesWithVariableNames：用正则\b匹配实际值，         │
│     │   │   反向替换为{UserVarName}占位符（按变量值长度降序，避免短值误替换）  │
│     │   ├─ Base64重新编码 + ReplaceHost                                     │
│     │   └─ 失败时返回原始GenPhase_TestScript（保护机制）                     │
│     └─ 写入 LockTestCaseQueryEntity.GenPhase_TestScript ← 复制到Lock表      │
│                                                                             │
│  3. 使用阶段（Lock Case运行时，执行阶段）                                     │
│     LockVariableReplacementService.ReplaceVariablesInLockScriptsAsync()      │
│     ├─ 读取 LockTestCaseQueryEntity.GenPhase_TestScript（模板，不修改）       │
│     ├─ Base64解码 → ReplaceVariablesInScript（替换{UserVarName}为实际值）     │
│     └─ 写入 LockTestCaseQueryEntity.TestScript ← 替换结果，不回写GenPhase    │
│                                                                             │
│  4. 保护机制                                                                │
│     ├─ Lock状态下不重新生成GenPhase_TestScript（IsLockQuery=true时跳过）      │
│     ├─ AutoLock时PreserveVariablePlaceholders确保占位符完整                  │
│     └─ 替换只写TestScript字段，永远不回写GenPhase_TestScript字段             │
│                                                                             │
│  ⚠️ 关键：GenPhase_TestScript存在于两张表                                    │
│     ├─ TestCaseRunResultEntity.GenPhase_TestScript = 生成源头（每次运行可更新）│
│     └─ LockTestCaseQueryEntity.GenPhase_TestScript = 锁定副本（锁定后不变）  │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 30.2 EditView vs RunView 数据源分离

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                  Detail页面 EditView / RunView 数据源                        │
├──────────────────────┬──────────────────────────────────────────────────────┤
│                      │                                                      │
│  EditView（编辑视图） │  数据源：TestCaseRunHistoryEntity.TestStepComplete   │
│  ├─ 标准化步骤展示    │  ├─ 来源：RunHistoryFactory.CreateFromTestCaseEntity │
│  ├─ 步骤编辑/删除     │  │         从TestCaseEntity.TestStepComplete复制     │
│  ├─ 变量契约标注      │  ├─ 特性：含{UserVarName}占位符，是模板快照          │
│  └─ 人工修改才变化    │  └─ 保护：运行时不被变量替换修改                      │
│                      │                                                      │
│  RunView（运行视图）  │  数据源：TestCaseRunResultEntity（RunResult表）      │
│  ├─ 运行结果展示      │  ├─ 来源：AI Agent回调写入                           │
│  ├─ 每步Pass/Fail    │  │         TestCaseRunResultController.Create()      │
│  ├─ 截图/视频         │  ├─ 特性：变量已被替换为实际值，是执行结果            │
│  └─ 每次运行都变化    │  └─ API：getTestCaseRunResult → StepsDetail         │
│                      │                                                      │
│  切换逻辑            │  useRunMonitor.ts: currentView = 'edit' | 'run'      │
│  ├─ idle/finished    │  → currentView = 'edit'（显示EditView）              │
│  ├─ running/queued   │  → currentView = 'run'（显示RunView）               │
│  └─ justCompleted    │  → currentView = 'run'（运行完成先看结果）           │
└──────────────────────┴──────────────────────────────────────────────────────┘
```

### 30.3 EditView数据流详解

**API**: `GetSuiteTestCasePageListWithTestStep` → `TestCaseService` → `TestCaseModel.TestStepComplete`

```csharp
// TestCaseService.cs:339
testCaseModel.TestStepComplete = ConvertTestStepComplete(latestRunHistory.TestStepComplete);
```

**关键发现**：EditView的标准化步骤**来自`TestCaseRunHistoryEntity.TestStepComplete`**，而非`TestCaseEntity.TestStepComplete`。

| 字段 | 来源 | 说明 |
|------|------|------|
| `TestCaseEntity.TestStepComplete` | 主表模板 | 原始标准化结果，含`{UserVarName}`占位符 |
| `TestCaseRunHistoryEntity.TestStepComplete` | 运行时快照 | 从主表复制，含`{UserVarName}`占位符 |
| `TestCaseModel.TestStepComplete`（前端展示） | 从RunHistory读取 | 经`ConvertTestStepComplete`转为步骤摘要字符串 |

**铁律2的精确含义**：
- `TestCaseRunHistoryEntity.TestStepComplete`是**EditView的数据源**
- 它**不应该被运行时变量替换修改**（人工编辑除外）
- 变量替换的结果走另一条路径（Dify→RunResult），不影响EditView
- 所以EditView始终展示的是**模板快照**（含占位符），不是替换后的值

### 30.4 RunView数据流详解

**API**: `getTestCaseRunResult` → `TestCaseRunResultController.GetTestCaseRunResult`

```csharp
// TestCaseRunResultController.cs
// 遍历 TestCaseRunResultEntity 列表，构建 StepsDetail
output.StepsDetail.Add(new TestCaseRunResultOutPutEntity
{
    TestSteps = testCase.TestSteps,
    ExpectResult = testCase.ExpectResult,
    ActualResult = SecurityHelper.Base64Decoded(testCase.ActualResult),
    IsSuccess = ActualResult.Contains("{\"status\": \"passed\"}")
});
```

**关键发现**：RunView的步骤结果**来自`TestCaseRunResultEntity`**，这是AI Agent执行后回调写入的。

| 字段 | 来源 | 说明 |
|------|------|------|
| `TestCaseRunResultEntity.TestSteps` | AI Agent回调 | 步骤描述（已替换变量值） |
| `TestCaseRunResultEntity.ActualResult` | AI Agent回调 | 实际执行结果（pass/fail） |
| `TestCaseRunResultEntity.GenPhase_TestScript` | PostExec生成 | 逆向替换后的脚本模板 |
| `TestCaseRunResultOutPutEntity.IsSuccess` | 前端计算 | `ActualResult.Contains("{\"status\": \"passed\"}")` |

### 30.5 GenPhase_TestScript在两张表中的角色差异

| 维度 | `TestCaseRunResultEntity.GenPhase_TestScript` | `LockTestCaseQueryEntity.GenPhase_TestScript` |
|------|-----------------------------------------------|-----------------------------------------------|
| **生成时机** | PostExec阶段（每次运行后） | AutoLock阶段（步骤PASS后从RunResult复制） |
| **是否可更新** | ✅ 每次非Lock运行后可重新生成 | ❌ 锁定后不变 |
| **内容** | 逆向替换后的脚本模板（含`{UserVarName}`） | 从RunResult复制+PreserveVariablePlaceholders |
| **被谁读取** | AutoLock时被BatchLockProcessor读取 | 运行时被LockVariableReplacementService读取 |
| **替换目标** | 不直接被替换 | 替换结果写入同表的`TestScript`字段 |
| **保护机制** | Lock状态下跳过生成 | 替换不回写此字段 |

### 30.6 补充Checklist（v7.0）

- [ ] **CL-84** EditView数据源：`TestCaseRunHistoryEntity.TestStepComplete`不被运行时变量替换修改
- [ ] **CL-85** RunView数据源：`TestCaseRunResultEntity`中的步骤结果可被运行时变化更新
- [ ] **CL-86** `TestCaseRunResultEntity.GenPhase_TestScript`：非Lock每次运行后可重新生成，Lock状态下跳过
- [ ] **CL-87** `LockTestCaseQueryEntity.GenPhase_TestScript`：从RunResult复制，锁定后不变
- [ ] **CL-88** `PreserveVariablePlaceholdersInGenPhaseTestScript`：AutoLock时确保占位符完整

---

## 三十一、5人小分队审查报告 (v7.1)

> 角色：产品经理(PM)、业务分析师(BA)、用户代表(User)、架构师(Arch)、测试工程师(QA)
> 审查方法：逐节通读spec，交叉验证代码，识别错误与遗漏
> v7.1更新：根据用户反馈修正，移除已确认非问题的项目，补充Save操作详细调查结果

### 31.1 🔴 错误（Error）— 与代码事实不符

| # | 角色 | 位置 | 错误描述 | 代码证据 | 修正建议 |
|---|------|------|---------|---------|---------|
| E1 | Arch | 第三节3.1 | Spec说"变量替换不修改RunHistory.TestStepComplete"，但**用户Save操作和Run From Standard都会修改RunHistory.TestStepComplete** | [TestCaseController.cs:2714](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L2714) 人工Save同步更新所有非Lock的RunHistory；[TestCaseController.cs:2385](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L2385) Run From Standard更新当前RunHistory | 铁律2已修正为"运行时变量替换不修改"，补充"人工Save编辑和Run From Start/Standard是TestStepComplete的合法写入路径" |
| E2 | Arch | 第三节3.1 | Spec说"永远不回写模板字段TestCaseEntity"，但**人工Save和Run From Start都会回写TestCaseEntity.TestStepComplete** | [TestCaseController.cs:2697](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L2697) 人工Save回写；[TestCaseEnqueueService.cs:272](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs#L272) Run From Start时`UpdateTestCaseEntitySteps=true`回写 | 需区分：**人工Save**和**Run From Start**回写TestCaseEntity.TestStepComplete是正确的；**Run From Standard**不回写（`UpdateTestCaseEntitySteps=false`）；**运行时变量替换**不回写才是铁律2核心含义 |
| E3 | BA | 第十节10.2 B6 | "RunHistory中TestStepComplete为null：使用TestCaseEntity作为fallback" — 但代码中`TestCaseService.cs:339`读取的是`latestRunHistory.TestStepComplete`，如果为null则`ConvertTestStepComplete`返回null，调用处用`?? new List<TestStepEntity>()`兜底为空列表 | [TestCaseService.cs:339](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Service/AIMCPPlaywright/TestCaseService.cs#L339) — 空列表兜底，非TestCaseEntity fallback | ⚠️部分实现：空列表兜底防止null异常，但B6要求的"从TestCaseEntity.TestStepComplete读取作为fallback"未实现。需确认：空列表是否可接受？如果用户期望看到原始步骤则需实现TestCaseEntity fallback |
| E4 | QA | 第十二节PreprocessService伪代码 | `ResolveInVariable`方法签名有3个参数（contract, resolvedValueMap, runGuid），但调用处只传2个参数——spec伪代码自身不一致 | L932 `ResolveInVariable(contract, resolvedValueMap)` vs L954 `private string ResolveInVariable(TestCaseVariableEntity contract, Dictionary<string, string> resolvedValueMap, string runGuid)` | 🔴Spec错误：伪代码调用处应补充`runGuid`参数。§28.5修正版已修正为3参数调用，但§12原版未修正，需同步 |

### 31.2 🟡 遗漏（Omission）— Spec未覆盖的场景或逻辑

| # | 角色 | 位置 | 遗漏描述 | 影响范围 | 补充建议 | 状态 |
|---|------|------|---------|---------|---------|------|
| ~~O1~~ | ~~PM~~ | ~~第五节S9~~ | ~~WriteBack后变量契约自动同步~~ | ~~WriteBack场景~~ | ~~已确认：WriteBack后用户需Run From Start，此时会同步更新RunHistory.TestStepComplete和变量契约~~ | ✅非问题 |
| ~~O2~~ | ~~BA~~ | ~~第八节8.2~~ | ~~ResolvedValue过期策略~~ | ~~跨Run场景~~ | ~~已确认：每次Run产生新RunGuid，预处理覆盖ResolvedValue，无需额外处理~~ | ✅非问题 |
| O3 | User | 第十八节 | **预处理提示信息的国际化**未考虑。Spec中PreprocessInfo的展示文案为中文，但项目错误信息要求英文 | 国际化 | PreprocessInfo的展示文案应支持i18n，后端返回key而非硬编码文案 | 待修正 |
| O4 | Arch | 第二十八节 | **Lock Case的GenPhase_TestScript为空时的处理**未明确定义 | Lock模式异常处理 | 有用户变量且Lock时GenPhase不会为空；如果为空则报错，该Case失败但不阻止BatchRun其他Case，不需要自动修复 | 待修正 |
| ~~O5~~ | ~~QA~~ | ~~第十五节~~ | ~~并发Run的ResolvedValue覆盖~~ | ~~并发安全~~ | ~~已确认：不可能同时Run同一Case，每次Run有独立RunGuid~~ | ✅非问题 |
| ~~O6~~ | ~~PM~~ | ~~全文~~ | ~~variableContracts与DB已有契约的冲突~~ | ~~数据一致性~~ | ~~已确认：不存在冲突，Run时variableContracts覆盖DB，确保使用最新契约~~ | ✅非问题 |
| O7 | Arch | 第三节3.1 | **Save操作对TestCaseEntity和RunHistory的完整影响**未充分说明 | 数据流理解 | 补充说明（见31.3节详细调查） | 待修正 |
| O8 | User | 第二十六节 | **BatchRun级联补全的用户感知**不足。级联补全会自动加入用户未选择的Case，但用户可能不知道为什么多执行了Case | 用户体验 | BatchRun返回的CascadeInfo应在前端明确展示，告知用户"以下Case因变量依赖被自动纳入" | 待修正 |
| O9 | QA | 全文 | **GenPhase_TestScript的Base64编码/解码一致性**未验证 | 编码安全 | 补充单元测试验证，覆盖含中文、特殊字符的脚本 | 待验证 |

### 31.3 🟠 建议改进（Improvement）

| # | 角色 | 位置 | 改进建议 | 优先级 | 状态 |
|---|------|------|---------|--------|------|
| I1 | PM | 第五节S7 | Global Variable改为只读后，建议在Detail页面的VariablePanel和ExecutionPlan中也展示当前ResolvedValue（只读），方便调试 | P1 | 待实现 |
| I2 | BA | 第八节8.3 | 废弃代码清单中未包含`TemplatePreservingProcessor`。两阶段架构下预处理在Controller层完成，TemplatePreservingProcessor的"保留模板"逻辑变得冗余 | P2 | 待确认 |
| ~~I3~~ | ~~Arch~~ | ~~第十二节~~ | ~~正则匹配JSON花括号~~ | ~~P1~~ | ✅非问题：单个自然语言步骤不可能是JSON |
| I4 | QA | 第十五节 | Checklist缺少**回归测试**项：两阶段架构改造后，现有非变量场景（无变量的Case运行）应完全不受影响 | P0 | 待实现 |
| I5 | User | 第十八节 | 预处理提示信息3秒自动消失太快，建议改为7秒 | P2 | 待实现 |
| I6 | Arch | 第二十四节 | `PreprocessScopeResolver`的级联查找可能产生N+1查询问题（每次迭代都查DB）。建议一次性加载Suite内所有变量，在内存中迭代 | P1 | 待实现 |

### 31.4 审查结论汇总（v7.1修正）

| 类别 | 数量 | 关键项 |
|------|------|--------|
| 🔴 错误 | 4 | E1: Save/RunFromStart回写RunHistory未说明; E2: RunFromStart回写TestCaseEntity未说明; E3: B6 fallback部分实现（空列表≠TestCaseEntity fallback）; E4: spec伪代码调用与签名不一致 |
| 🟡 遗漏 | 6（4非问题） | O3: 国际化; O4: GenPhase空值处理; O7: Save操作影响; O9: Base64编码验证 |
| 🟠 改进 | 6（1非问题） | I1: VariablePanel+ExecutionPlan展示ResolvedValue; I4: 回归测试; I5: 提示7秒; I6: N+1查询 |

**最高优先级修正**：
1. **E1/E2**：铁律2已修正，删除"唯一合法写入路径"，改为列出3条合法写入路径
2. **E3**：B6场景fallback部分实现——空列表兜底防止null异常，但"从TestCaseEntity读取"未实现，需确认预期行为
3. **E4**：spec伪代码自身不一致——§12调用处缺runGuid参数，§28.5已修正，需同步§12原版
4. **O4**：GenPhase_TestScript为空时：该Case失败，不阻止BatchRun其他Case
5. **I4**：补充回归测试Checklist
6. **O7**：补充Save操作完整影响说明（31.5节已详细调查）

### 31.5 🔍 Save操作详细调查结果

> 调查背景：用户质疑"Save操作是否同时更新TestCaseEntity和RunHistory"

#### 31.5.1 人工Save编辑（Detail页面Save按钮）

**触发路径**：前端 `saveTestCaseSteps()` → `createOrUpdateTest()` → `POST /TestCase/CreateOrUpdateTestcase`

**更新范围**：

| 目标表 | 更新字段 | 条件 | 代码位置 |
|--------|---------|------|---------|
| **TestCaseEntity** | TestName, Module, Priority, Status, ExpectedResult, TestCaseDetail, Tag, TestPhase, Preconditions, RoleId, IsAutomation, Requestresolution, NewCreate, **TestStepComplete** | `!IsLockQuery` | TestCaseController.cs:2682-2698 |
| **所有RunHistory记录** | TestName, Module, Priority, RoleId, Preconditions, ExpectedResult, TestCaseDetail, AgentAccountId, **TestStepComplete** | `!IsLockQuery` | TestCaseController.cs:2700-2715 |

**结论**：✅ 人工Save**确实同时更新**TestCaseEntity和所有非Lock的RunHistory的TestStepComplete。这是正确行为——用户修改了步骤，主表和所有历史副本都应同步。

#### 31.5.2 Run From Standard（Detail页面Run Standard按钮）

**触发路径**：前端 → `POST /TestCase/CreateTestCaseStandardRun` → `EnqueueTestCaseAsync(UpdateTestCaseEntitySteps=false)`

| 目标表 | 更新字段 | 条件 | 代码位置 |
|--------|---------|------|---------|
| **当前RunHistory** | RunStatus, RunResult, Priority, RunGuid, **TestStepComplete** | `!IsLockQuery && TestStepComplete!=null` | TestCaseController.cs:2385 |
| **TestCaseEntity** | ❌ 不更新 | `UpdateTestCaseEntitySteps=false` | TestCaseController.cs:2313 |

**结论**：✅ Run From Standard**只更新当前RunHistory**，不回写TestCaseEntity。这符合铁律2——模板不被运行时修改。

#### 31.5.3 Run From Start（Detail页面Run From Start按钮 / Monitor页面Run）

**触发路径**：前端 → `POST /TestCase/CreateTestCaseRun` → `EnqueueTestCaseAsync(UpdateTestCaseEntitySteps=true)`

| 目标表 | 更新字段 | 条件 | 代码位置 |
|--------|---------|------|---------|
| **新建RunHistory** | 从TestCaseEntity复制，TestStepComplete=标准化后步骤 | 总是 | TestCaseEnqueueService.cs:250 |
| **TestCaseEntity** | **TestStepComplete**（标准化后步骤） | `UpdateTestCaseEntitySteps=true && !ShouldPreserveTemplate` | TestCaseEnqueueService.cs:272 |

**结论**：✅ Run From Start**会回写TestCaseEntity.TestStepComplete**（标准化后的步骤含`{UserVarName}`占位符）。这是正确行为——标准化步骤就是模板，应更新主表。`ShouldPreserveTemplate`保护机制确保不会覆盖含内置变量占位符的模板。

#### 31.5.4 TestCaseEntity.TestStepComplete的后续使用

| 使用场景 | 读取方式 | 代码位置 |
|---------|---------|---------|
| 创建新RunHistory时复制 | `RunHistoryFactory.CreateFromTestCaseEntity(testCaseEntity, ..., testStepComplete: null)` → **不会**自动fallback到entity.TestStepComplete | TestCaseExecutionService.cs:227 |
| 创建新RunHistory时复制（带参数） | `RunHistoryFactory.CreateFromTestCaseEntity(testCaseEntity, ..., testStepComplete: encoded)` → 使用传入的encoded | TestCaseEnqueueService.cs:250 |
| 变量提取 | `TestCaseVariableBLL.DecodeStepsFromDbAsyncWithEntity(testCaseEntity)` → 读取testCaseEntity.TestStepComplete | TestCaseVariableBLL.cs:299 |
| 步骤数统计 | `SuiteController: GetStepCount(testCase.Data.TestStepComplete)` | SuiteController.cs:356 |
| Lock状态检测 | `LockStatusProvider: Base64Decoded(testCaseEntity.Data.TestStepComplete)` | LockStatusProvider.cs:41 |
| MCP工具步骤号解析 | `MCPToolBLL: ParseStepNosByMcpToolName(testCaseEntity.Data.TestStepComplete, ...)` | MCPToolBLL.cs:116 |
| WriteBack | `WriteBackService: DecodeTestStepComplete(testCase.TestStepComplete)` | WriteBackService.cs:44 |
| AI Agent回调时fallback | `TestCaseRunResultController: testCaseEntity.Data.TestStepComplete`（当output.Steps为null时） | TestCaseRunResultController.cs:424 |

#### 31.5.5 重新标准化的写入顺序

> 调查背景：用户问"每次重新标准化是不是先写入TestCaseEntity，然后再写入RunHistory？"

**Run From Start 完整写入顺序**（两条路径，取决于是否已有RunHistory）：

**路径A：首次运行（无已有RunHistory）** — `CreateNewRunHistoryAsync`

| 步骤 | 操作 | 写入目标 | 代码位置 |
|------|------|---------|---------|
| 1 | 保存变量契约 | **TestCaseVariableEntity**（变量表） | TestCaseEnqueueService.cs:158 → SaveVariableContractsAsync |
| 2 | 创建RunHistory | **TestCaseRunHistoryEntity**（含TestStepComplete） | TestCaseEnqueueService.cs:257 → _runHistoryBLL.SaveForm |
| 3 | 回写TestCaseEntity | **TestCaseEntity.TestStepComplete** | TestCaseEnqueueService.cs:272 → _testCaseBLL.SaveForm |

**路径B：再次运行（已有RunHistory）** — `UpdateExistingRunHistoryAsync`

| 步骤 | 操作 | 写入目标 | 代码位置 |
|------|------|---------|---------|
| 1 | 保存变量契约 | **TestCaseVariableEntity**（变量表） | TestCaseEnqueueService.cs:158 → SaveVariableContractsAsync |
| 2 | 更新RunHistory | **TestCaseRunHistoryEntity.TestStepComplete** | TestCaseEnqueueService.cs:326 → item.TestStepComplete = testStepCompleteEncoded |
| 3 | 回写TestCaseEntity（如果UpdateTestCaseEntitySteps=true） | **TestCaseEntity.TestStepComplete** | TestCaseEnqueueService.cs:339 → _testCaseBLL.SaveForm |

**结论**：✅ **先写RunHistory，再写TestCaseEntity**。变量契约在两者之前先写入。

**PostTestCaseToAIAgentJob中的二次标准化**（Run From Start信号触发）：

| 步骤 | 操作 | 写入目标 | 代码位置 |
|------|------|---------|---------|
| 1 | 备份RunHistory.TestStepComplete | 内存（backupTestStepComplete） | PostTestCaseToAIAgentJob.cs:512 |
| 2 | 清空RunHistory.TestStepComplete | **RunHistory.TestStepComplete = string.Empty** | PostTestCaseToAIAgentJob.cs:513 |
| 3 | 调用AI标准化 | 内存（rawOutput） | PostTestCaseToAIAgentJob.cs:555 |
| 4 | 写入标准化结果 | **RunHistory.TestStepComplete** | PostTestCaseToAIAgentJob.cs:569/573 |
| 5 | 反向替换变量占位符 | **RunHistory.TestStepComplete** | PostTestCaseToAIAgentJob.cs:599 |
| 6 | 保存RunHistory | **TestCaseRunHistoryEntity** | PostTestCaseToAIAgentJob.cs:619 |
| ❌ | **不回写TestCaseEntity** | — | PostTestCaseToAIAgentJob中无testCaseBLL.SaveForm调用 |

**关键发现**：PostTestCaseToAIAgentJob中的二次标准化**只写RunHistory，不回写TestCaseEntity**。这意味着：
- 如果Run From Start通过Controller路径（TestCaseController.CreateTestCaseRun），标准化步骤在Controller层生成，通过EnqueueTestCaseAsync回写TestCaseEntity
- 如果Run From Start通过PostTestCaseToAIAgentJob的二次标准化，**不会**回写TestCaseEntity

#### 31.5.6 用户变量（{UserVarName}）的存储位置

> 调查背景：用户问"用户加了变量是存在哪里"

**变量存储表：TestCaseVariableEntity**

| 字段 | 说明 | 示例 |
|------|------|------|
| TestCaseId | 变量所属的Case ID | 123 |
| SuiteId | 变量所属的Suite ID | 456 |
| ContractType | 契约类型：In或Out | Out |
| UserVarName | 用户定义的变量名 | "login_token" |
| McpParamName | MCP工具的参数名 | "token" |
| OriginalValue | 运行时的真实值（In变量为输入值，Out变量为占位符） | "{login_token}" |
| ResolvedValue | 解析后的运行时值（仅Out变量，由AI Agent回调更新） | "eyJhbGciOi..." |
| Source | 变量来源：TestCaseOut(1) / UserTemp(2) | 1 |
| VariableState | 变量状态 | UserOverridden |
| step_no | 标准步骤序号 | 3 |

**变量写入时机**：

| 操作 | 写入时机 | 写入方式 | 代码位置 |
|------|---------|---------|---------|
| Run From Start | EnqueueTestCaseAsync之前 | SaveVariableContractsFromStepsAsync | TestCaseEnqueueService.cs:158 |
| Run From Standard | EnqueueTestCaseAsync之前 | SaveVariableContractsFromStepsAsync | TestCaseEnqueueService.cs:158 |
| BatchRun | CreateOrUpdateRunHistoryBatchAsync之前 | SaveVariableContractsBatchAsync | TestCaseController.cs:1915 |
| 人工Save | 前端调用SyncVariablesFromSteps API | SaveVariableContracts | TestCaseController.cs:1397 |
| WriteBack | WriteBack完成后 | SaveVariableContracts | WriteBackBLL.cs:493 |
| AI Agent回调 | Agent返回变量值时 | SaveForm(新建变量) | TestCaseRunResultController.cs:120-144 |

**变量与TestStepComplete的关系**：

```
TestCaseEntity.TestStepComplete（标准化步骤模板）
    ↓ 包含 {UserVarName} 占位符
    ↓ 变量提取
TestCaseVariableEntity（变量契约表）
    ↓ 存储 UserVarName + ContractType + OriginalValue
    ↓ 预处理阶段解析
ResolvedValue（写入TestCaseVariableEntity.ResolvedValue字段）
    ↓ 执行阶段替换
PreExecContext.TestStepComplete（非Lock，内存）或 LockTestCaseQueryEntity.TestScript（Lock，DB）
```

**关键点**：用户变量**不存储在TestStepComplete中**，而是存储在**TestCaseVariableEntity表**中。TestStepComplete只包含`{UserVarName}`占位符，变量契约表存储变量的元数据（名称、类型、来源），运行时ResolvedValue也存储在变量契约表中。

#### 31.5.7 TestCaseEntity.TestStepComplete被清空的Bug分析

> 调查背景：用户反馈"之前很多bug标准步骤空白了"，怀疑TestCaseEntity.TestStepComplete被清空

**所有写入路径完整清单**：

| # | 操作路径 | 代码位置 | 写入内容 | 空值保护 | 可能清空？ |
|---|---------|---------|---------|---------|-----------|
| 1 | 人工Save（Detail页面Save） | TestCaseController.cs:2697 | `entity.Steps` | ❌ **无保护** | ⚠️ **可能！** 前端传空Steps |
| 2 | Run From Start（Detail页面/Monitor页面） | TestCaseEnqueueService.cs:272 | 标准化后步骤 | ✅ `!string.IsNullOrEmpty(testStepCompleteEncoded)` | ❌ 不会清空 |
| 3 | Run From Standard（Detail页面） | TestCaseController.cs:2313 | `UpdateTestCaseEntitySteps=false` | N/A | ❌ 不写入TestCaseEntity |
| 4 | WriteBack | WriteBackBLL.cs:95 | `targetSteps` | ❌ **无保护** | ⚠️ **可能！** 如果WriteBack结果为空 |
| 5 | 批量标准化 | TestCaseController.cs:1805 | `outputToken?.ToString()` | ⚠️ 仅跳过空值Case | ⚠️ **可能！** AI返回null时 |
| 6 | 单个标准化 | TestCaseController.cs:1868 | `outputToken.ToString()` | ❌ **无保护** | ⚠️ **可能！** AI返回null时抛异常 |
| 7 | BatchRun | TestCaseController.cs:2043 | `UpdateTestCaseEntitySteps`默认false | N/A | ❌ 不写入TestCaseEntity |
| 8 | CLI Run | CliRunBLL.cs:72 | `UpdateTestCaseEntitySteps`默认false | N/A | ❌ 不写入TestCaseEntity |
| 9 | PostTestCaseToAIAgentJob（Run From Start内部） | PostTestCaseToAIAgentJob.cs:513 | `string.Empty`（临时清空） | ⚠️ 有backup恢复 | ⚠️ 标准化失败时可能残留空值 |

**结论**：

1. **Run From Start有保护**：`!string.IsNullOrEmpty(testStepCompleteEncoded)`确保不会用空值覆盖TestCaseEntity.TestStepComplete
2. **人工Save是最大风险点**：`exist.Data.TestStepComplete = entity.Steps`直接赋值，如果前端传空Steps就会清空
3. **WriteBack也有风险**：`testCase.TestStepComplete = targetSteps`直接赋值，如果targetSteps为空就会清空
4. **PostTestCaseToAIAgentJob的临时清空**：Run From Start时先`runHistory.TestStepComplete = string.Empty`，标准化失败时有backup恢复机制，但只恢复RunHistory，不影响TestCaseEntity

**修复建议**：

- **CL-103** 人工Save时增加空值保护：`if (!string.IsNullOrEmpty(entity.Steps)) exist.Data.TestStepComplete = entity.Steps;`
- **CL-104** WriteBack时增加空值保护：`if (!string.IsNullOrEmpty(targetSteps)) testCase.TestStepComplete = targetSteps;`
- **CL-105** 标准化时增加空值保护：AI返回null时不覆盖，保留原值

### 31.6 补充Checklist（v7.1 审查修正）

- [ ] **CL-89** 铁律2补充：运行时变量替换不修改TestStepComplete；人工Save编辑和Run From Start/Standard是合法写入路径
- [ ] **CL-90** `CreateOrUpdateTestcase`（人工Save）同时更新TestCaseEntity和所有非Lock的RunHistory的TestStepComplete
- [ ] **CL-91** Run From Standard（`UpdateTestCaseEntitySteps=false`）只更新当前RunHistory，不回写TestCaseEntity
- [ ] **CL-92** Run From Start（`UpdateTestCaseEntitySteps=true`）回写TestCaseEntity.TestStepComplete（标准化后步骤），`ShouldPreserveTemplate`保护内置变量占位符
- [ ] **CL-93** B6场景：RunHistory.TestStepComplete为null时，从TestCaseEntity.TestStepComplete读取作为fallback（需实现）
- [ ] **CL-94** PreprocessService.ResolveInVariable方法签名与调用处参数一致
- [ ] **CL-95** PreprocessInfo展示文案支持i18n，后端返回key而非硬编码中文
- [ ] **CL-96** Lock Case的GenPhase_TestScript为空时：该Case失败+报错，不阻止BatchRun其他Case，不需要自动修复
- [ ] **CL-97** BatchRun级联补全信息在前端明确展示
- [ ] **CL-98** GenPhase_TestScript的Base64编码/解码单元测试（覆盖中文/特殊字符）
- [ ] **CL-99** 回归测试：无变量的Case运行完全不受两阶段架构影响
- [ ] **CL-100** Detail页面VariablePanel和ExecutionPlan展示当前ResolvedValue（只读）
- [ ] **CL-101** 预处理提示信息7秒自动消失
- [ ] **CL-102** PreprocessScopeResolver一次性加载Suite内所有变量，避免N+1查询
- [ ] **CL-103** 人工Save时增加空值保护：`if (!string.IsNullOrEmpty(entity.Steps))`才更新TestStepComplete，防止清空
- [ ] **CL-104** WriteBack时增加空值保护：`if (!string.IsNullOrEmpty(targetSteps))`才更新TestStepComplete，防止清空
- [ ] **CL-105** 标准化时增加空值保护：AI返回null时不覆盖TestCaseEntity.TestStepComplete，保留原值

### 31.7 补充Checklist（v8.0 V3.0 Unified Three-Phase Architecture）

> 以下Checklist对应 §〇-A 中定义的Phase Boundary Enforcement Checklist (PB-01 ~ PB-12)。

- [ ] **CL-106** 铁律7：PostExec禁止写入ResolvedValue、禁止回写变量池、禁止更新LastRunGuid
- [ ] **CL-107** PB-01: Phase 0 (Edit) 不做任何值计算，只存声明式契约
- [ ] **CL-108** PB-02: 只有PreprocessService写入ResolvedValue和LastRunGuid
- [ ] **CL-109** PB-03: Phase 2 (Exec) 和 Phase 3 (PostExec) 不调用BuiltinVariableManager
- [ ] **CL-110** PB-04: Phase 2 (Exec) 不调用ResolveInputVariablesAsync，使用PreExec产出的ResolvedValueMap
- [ ] **CL-111** PB-05: 所有Phase不使用VariablePoolService.SetVariable/GetVariable/RemoveVariable（已废弃）
- [ ] **CL-112** PB-06: PostExec不调用WriteOutVariablesToVariablePoolAsync
- [ ] **CL-113** PB-07: PostExec不更新TestCaseVariableEntity.ResolvedValue
- [ ] **CL-114** PB-08: PostExec不更新TestCaseVariableEntity.LastRunGuid
- [ ] **CL-115** PB-09: Exec不写入TestCaseRunHistoryEntity.TestStepComplete
- [ ] **CL-116** PB-10: PreExec不修改TestCaseEntity.TestStepComplete（模板隔离）
- [ ] **CL-117** PB-11: PostExec唯一允许的变量变异是用户主动WriteBack（固化步骤），且只在RunHistory副本上操作
- [ ] **CL-118** PB-12: SaveStepLevelOutVariables仅记录执行结果，不覆盖PreExec的ResolvedValue
- [ ] **CL-119** 数据流单向性验证：Edit→PreExec→Exec→PostExec，后阶段数据不回流到前阶段存储
