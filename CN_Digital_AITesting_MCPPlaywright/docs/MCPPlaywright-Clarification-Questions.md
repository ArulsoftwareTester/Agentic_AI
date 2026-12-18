# MCPPlaywright — 修复方案需团队确认的决策点

> Version: 1.0 | Date: 2026-05-20
> 目的：在开始 Phase 1 修复前，与团队对齐 11 个需要澄清的模糊点

---

## 分类 1：Dify 工作流接口约定（需 Dify 团队确认）

### Q1. screenName 参数格式是否在所有 Dify 工作流中统一？ **[已确认]**

**背景**：当前代码统一传递字符串 `"Single"` / `"Batch"`。但 `RunLockedTestCase` 工作流返回 `"screenName must be a valid number"` 错误。代码中 `ScreenNameEnum` 是 `int` 枚举（Single=0, Batch=4）。

**确认结果**：所有 Dify 工作流统一使用**字符串**格式。`RunLockedTestCase` 之前返回的数字格式错误是 Dify 侧的定义问题，已由 Dify 团队修正。

**影响**：Fix 3（screenName 格式转换）不再需要区分 RouteType，全场景统一传字符串。此前为 LockRoute 做的数字转换逻辑应**移除**。

---

### Q2. `PopulateLockedStepScriptsAsync` 注入的 `lockedStepScript` 在 Dify 中期望什么格式？ **[已确认]**

**背景**：[PostTestCaseToAIAgentJob.cs L1178](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L1178) 将 `lockEntity.TestScript` 直接注入 `step["lockedStepScript"]`。`TestScript` 在数据库中有的存 base64、有的存明文。

**确认结果**：必须使用 **Base64** 编码。Dify 工作流收到 `lockedStepScript` 后会进行 Base64 解码后执行。传明文会导致解码失败。

**影响**：Phase 2 Fix 6 确认正确方向——注入前统一检测并转为 Base64。**无需调整方案。**

---

### Q3. Dify 的 `parameterComments` 字段在各工作流中的作用是什么？是否所有工作流都需要？

**背景**：`PreExec_BuildPayload` 中 `parameterComments = runHistory.TestStepCompleteParameter` 被传递给所有工作流（包括 LockRoute）。但 `RunLockedTestCase` 工作流的 Dify 定义中是否真的有 `parameterComments` 输入？

**需确认**：
- [ ] `RunLockedTestCase` 工作流是否接受 `parameterComments`？
- [ ] `isMonitor` 字段是否只用于特定工作流？

**决策影响**：如果在工作流中不存在对应输入字段，Dify 会静默丢弃，不报错但可能造成困惑。

---

## 分类 2：业务逻辑差异是否 by-design（需产品/业务确认）

### Q4. `S2` 独有 `Priority=1000` —— S1/S3 是否需要？

**背景**：
| 场景 | Priority | 说明 |
|------|:---:|------|
| S1 CreateTestCaseRun | 1000 | L2385 |
| S2 CreateTestCaseStandardRun | 1000 | L2491 |
| S3 CreateTestCaseRunBatch | 默认(0) | 未设置 |
| S6 CreateTestCaseMonitorRun | 1000 | L2385 |

Job 中 Priority=1000 被用于"首次提交 Dify 成功后重置为 1"的逻辑（[L1042-1047](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L1042-L1047)）。

**需确认**：

1. Priority=1000 的语义是什么？是否代表"用户手动触发的运行应优先执行"？
2. S3 批量运行是否也需要 Priority=1000？
3. 如果 S1/S2/S6 的 Priority=1000 是巧合而非 by-design，是否应该统一移除？

**决策影响**：影响 Job 调度顺序。如果 S3 排在其他运行之后但依赖的变量已被前面的运行覆盖，可能出错。

---

### Q5. S1（Run From Start）为什么在 Controller 和 Job 层做了**两次标准化**？

**背景**：

```
Controller 层 (CreateTestCaseRun L2261-2268):
  ProcessTestCaseVariables → standardizedSteps → TestStepCompleteEncoded
  
Enqueue:
  RunGuid = "-1", CleanCurrentRunning = true, Priority = 1000
  
Job 层 (PostTestCaseToAIAgentJob L229):
  NeedsReStandardization = (RunGuid == "-1") → true
  重新调用 PreExec_StandardizeSteps → 再次调用 Dify 标准化
```

S1 做了两次标准化：Controller 层生成 `standardizedSteps` 并存入 `TestStepCompleteEncoded`，然后 Job 层检测到 `IsRunFromStart` 后又重新清空 `TestStepComplete` 并再次调用 Dify。

**需确认**：

1. 这是 intentional design（"Run From Start = 标准化 + Run From Standard"本身就是两阶段）？还是历史遗留？
2. 如果 intentional，两次标准化使用的 module/testCase/precondition 等参数是否一致？
3. 如果 Controller 层的标准化已经足够，是否可以移除 Job 层的重复标准化？

**决策影响**：影响 S1 的执行时长和 Dify API 调用次数。如果只保留一次，S1 能快 ~15-30 秒。

---

### Q6. S6（MonitorRun）为什么完全没有预处理和变量合约？ **[已确认 — Obsolete]**

**确认结果**：S6 MonitorRun 场景已确定 **Obsolete（废弃）**。该场景在命中变量时直接报错失败且缺乏预处理能力，团队决定不再维护。

**影响**：
- S6 从故障分析矩阵中移除（后验概率评估不再适用）
- `CreateTestCaseMonitorRun` API 保留但标记 Deprecated
- Master Fix Spec 中 S6 相关条目移除

---

### Q7. `CleanCurrentRunning` 的语义和适用场景？

**背景**：

| 场景 | CleanCurrentRunning |
|------|:---:|
| S1 CreateTestCaseRun | ✅ |
| S2 CreateTestCaseStandardRun | ✅ |
| S3 CreateTestCaseRunBatch | ❌ |
| S6 CreateTestCaseMonitorRun | ✅ |

**需确认**：

1. `CleanCurrentRunning` 的语义是"运行前清理该 Case 的当前运行记录"还是"清理该 Suite 下所有 Case 的当前运行记录"？
2. 为什么 S3 批量运行时不需要清理？会不会导致同一 Case 在短时间内被多次入队？

**决策影响**：如果 S3 缺少 `CleanCurrentRunning` 是 Bug，需在 Phase 1 加上。

---

## 分类 3：架构设计意图（需架构/技术负责人确认）

### Q8. RunGuid 和 RunBatchGuid 的关系是什么？ **[已确认]**

**确认结果**：

- **RunGuid**：每一次 case run 时都会新生成一个。每个 case 的每次运行对应一个唯一的 RunGuid，存入 `TestCaseRunHistoryEntity.RunGuid`。
- **RunBatchGuid**：专门用来做整个预处理变量与后续执行变量替换保障一致性的 GUID。一次新的 run 可能包含几个 case，也可能只包含一个 case。但这一批里面做一次预处理变量后，后面的替换都必须根据这个批次来（即 `LastRunBatchGuid == 当前批次的 RunBatchGuid`）。

**语义总结**：
| 标识 | 粒度 | 作用 | 存放位置 |
|------|------|------|----------|
| RunGuid | 单个 Case 单次运行 | 运行跟踪、调试追踪 | `TestCaseRunHistoryEntity.RunGuid` |
| RunBatchGuid | 一次预处理批次（1..N 个 Case） | 变量解析 → 变量替换作用域一致性 | `TestCaseRunHistoryEntity.RunBatchGuid` + `TestCaseVariableEntity.LastRunBatchGuid` |

**影响**：
- P1 Fix 4 方案正确——在 Entity 中新增 `RunBatchGuid` 字段并在 PreExec 阶段按此过滤
- S1/S2 各自独立预处理时生成独立的 RunBatchGuid，互不干扰

---

### Q9. `EnqueueTestCaseRequest.IsRunFromStart` 新增字段需要 DB 迁移吗？

**背景**：Phase 1 Fix 1 在 `TestCaseRunHistoryEntity` 中新增 `IsRunFromStart` 字段（bool，默认 false）。

**需确认**：

1. 是否使用 EF Core Migration？还是手动 ALTER TABLE？
2. 现有表中的历史记录，`IsRunFromStart` 默认为 `false` 是否可接受？（历史记录中可能有 RunFromStart 的记录，但现在无法区分）
3. 是否需要回填历史数据？（通过检查原始 RunGuid == "-1" 来标记）

**决策影响**：纯技术决策，影响部署步骤。

---

### Q10. `OutVarsToExtract` 的实际数据源应该是什么？ **[已确认 — 废弃]**

**确认结果**：完全不需要 `OutVarsToExtract` 字段。目前没有需要 PostExec 阶段提取变量的场景。**所有变量必须在预处理阶段完成 ResolvedValue 的确认**。

**影响**：
- Phase 2 Fix 7 整体**取消**
- `OutVarsToExtract` 相关代码保留但不再扩展
- 预处理阶段的 `ResolvedValue` 是变量替换的唯一可信数据源

---

### Q11. S5 (AIWithLockedRoute) 的 `LockVarReplaceService` 和 AIRoute 变量替换是否存在覆盖？ **[已确认]**

**背景**：[PostTestCaseToAIAgentJob.cs L724-725](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L724-L725) 中：

```csharp
// Step 1: Lock variable replacement (modifies LockTestCaseQueryEntity.TestScript)
await LockVarReplaceService.ReplaceVariablesInLockScriptsAsync(...)

// Step 2: Normal AIRoute variable replacement (modifies testStepComplete JSON)
// ... localOutVarMap, crossCaseOutVarMap, inputVariables ...
```

经过代码审查，**两个替换操作的目标不同**：
- Step 1 写入 `LockTestCaseQueryEntity.TestScript`（锁定的脚本）
- Step 2 处理 `testStepComplete` JSON（标准化的步骤描述）

它们不直接修改同一个数据结构，但 Step 2 的 `PopulateLockedStepScriptsAsync` 会从 `LockTestCaseQueryEntity.TestScript` 读取锁定脚本并注入到 Step 2 处理过的 `testStepComplete` JSON 中。

**需确认**：

1. Step 2 的变量替换是否会修改 Step 1 已经替换过的值？（如果 `testStepComplete` JSON 中也包含相同的变量名，会覆盖）
2. 是否需要明确"锁定步骤中的变量由 LockVarReplace 负责，非锁定步骤中的变量由 AIRoute 负责"，避免交叉？

**决策影响**：已确认无冲突。LockVarReplaceService 写入 `LockTestCaseQueryEntity.TestScript`，AIRoute 流程写入 `context.TestStepComplete`，它们操作不同的数据结构。`PopulateLockedStepScriptsAsync` 在两者完成后进行合并。**FP-13 关闭，无需任何修复。**

---

## 讨论建议

### 建议议程

| 时间 | 主题 | 参与方 |
|------|------|--------|
| — | ~~Q1~~ screenName 字符串 | ✅ |
| — | ~~Q2~~ lockedStepScript Base64 | ✅ |
| 10min | Q3: parameterComments 作用 | Dify 团队 + 后端 |
| 15min | Q4-Q5, Q7: 业务逻辑差异确认 | 产品 + 后端 |
| 15min | Q9: DB Migration 决策 | 架构负责人 + 后端 |
| — | ~~Q6~~ S6 Obsolete | ✅ |
| — | ~~Q8~~ RunGuid/RunBatchGuid 语义 | ✅ |
| — | ~~Q10~~ OutVarsToExtract 废弃 | ✅ |
| — | ~~Q11~~ LockVar 无冲突 | ✅ |

### 会后产出

- 更新 3 份 OpenSpec 文档中的待确认项为"已确认"
- 标记哪些 Fix 需要根据决策调整方案
- 确定 Phase 1 启动时间

### 已确认项追踪

| 日期 | 问题 | 决策 | 影响 |
|------|------|------|------|
| 2026-05-20 | Q1 | screenName 全场景统一用字符串 | Fix 3 简化：移除 LockRoute 数字转换 |
| 2026-05-20 | Q2 | lockedStepScript 必须 Base64 | Phase 2 Fix 6 方向确认正确 |
| 2026-05-20 | Q6 | S6 MonitorRun 废弃 | S6 从故障矩阵移除 |
| 2026-05-20 | Q8 | RunGuid 每个 case 独立生成；RunBatchGuid 每批次唯一 | P1 Fix 4 方案确认正确 |
| 2026-05-20 | Q10 | OutVarsToExtract 完全不需要 | Phase 2 Fix 7 取消 |
| 2026-05-20 | Q11 | LockVarReplace vs AIRoute 无变量覆盖冲突 | FP-13 关闭 |

---

*End of Document*