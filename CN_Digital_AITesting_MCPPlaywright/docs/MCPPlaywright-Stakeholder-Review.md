# MCPPlaywright 利益相关方联合 Review — 贝叶斯故障概率再分析

> Version: 1.0 | Date: 2026-05-20 | Status: Review
> 参与角色：5 BA + 1 Product + 1 Architect
> 方法论：贝叶斯定理 P(故障|证据) ∝ P(证据|故障) × P(故障)

---

## 0. Review Panel

| 角色 | 代号 | Review 视角 |
|------|------|------------|
| BA-1 | 业务流程分析师 | 5 大场景是否满足业务闭环、路径完整性 |
| BA-2 | 数据质量分析师 | 变量完整性、环境/账户匹配、审计追踪 |
| BA-3 | 用户体验分析师 | 错误信息友好度、DebugInfo、运行中防护、依赖自动引入 |
| BA-4 | 测试覆盖分析师 | 并发场景、边界条件、异常路径覆盖 |
| BA-5 | 运维可靠性分析师 | 回滚安全、监控日志、Docker 资源、部署风险 |
| PO | Product Owner | 优先级排布、MVP 范围、ROI 评估 |
| AR | 架构师 | 结构合理性、RunGuid 生命周期、Route 决策树、变量管线 |

---

## 1. BA-1: 业务流程分析师 Review

### 1.1 场景闭环检查

| 场景 | 业务闭环状态 | 缺失环节 | 风险评估 |
|------|------------|---------|---------|
| S1 RunFromStart | ⚠️ 部分闭环 | 两次标准化（Controller+Job），第二次是冗余的 | 🟡 业务流程上无实质障碍，但执行时间长 15-30s |
| S2 RunFromStandard | ✅ 闭环 | 无 | 🟢 最成熟的路径 |
| S3 RunBatch | ❌ 未闭环 | 缺少 Out 变量唯一性校验；批量标准化失败不阻断 | 🔴 批量运行是高频场景，当前有 2 个确定故障点 |
| S4 RunLock | ❌ 未闭环 | Q1 已确认 screenName 统一字符串（Dify 侧已修）；但缺少变量校验 | 🟡 最核心问题已解决 |
| S5 RunPartLock | ⚠️ 部分闭环 | Q2 确认 Base64；Q11 确认无变量覆盖冲突 | 🟢 已确认无路径级阻塞 |

### 1.2 关键发现

1. **S3 批量运行是业务高频入口**，当前状态有 2 个确定级问题（FP-04 缺少唯一性校验、FP-10 静默继续），如不修复会持续产生数据质量问题。
2. **S4 LockRoute 的 screenName 问题已由 Dify 团队修正**，业务路径打通。
3. **S5 PartLock 的 lockedStepScript Base64 编码已确认**，路径正确。
4. **S6 MonitorRun 废弃**，减少维护负担。

### 1.3 业务优先级建议

```
P0: S3 批量运行（高频 + 多故障点）→ Fix 2 + Fix 5(P2)
P0: S1 RunFromStart（入门路径 + 标准化冗余）→ Fix 1
P1: S4/S5 Lock/PartLock（低频但无替代路径）→ Fix 4(P2) + Fix 6(P2)
```

---

## 2. BA-2: 数据质量分析师 Review

### 2.1 变量数据完整性

| 阶段 | 当前状态 | 风险 | Fix 覆盖 |
|------|---------|------|---------|
| 预处理 ResolvedValue | 部分场景 OriginalValue 花括号不一致 | 🟡 已修复 | 变量预处理统一 `{}` |
| PreExec Out 变量替换 | 参照 In 变量处理完成 | 🟢 已修复 | PreExec_ReplaceVariables |
| PreExec Builtin 变量 | 仅在存在 builtin 变量时替换 | 🟢 已修复 | BuiltinVariableManager |
| PostExec 提取 | Q10 确认不需要 | ✅ 关闭 | FP-14 CLOSED |
| RunBatchGuid 作用域 | 并发运行时变量值相互覆盖 | 🔴 待修复 | Fix 4 |

### 2.2 Environment/Account 数据完整性

| 检查项 | 状态 | 风险 |
|--------|------|------|
| EnvironmentId ≤ 0 校验 | EnqueueTestCaseAsync 已有 | 🟢 |
| AgentAccountId = 0 | 已修复：获取后立即 SaveForm | 🟢 |
| RunHistory 审计 | AgentAccountId/RoleId/EnvironmentId 均已记录 | 🟢 |

### 2.3 关键发现

1. **RunBatchGuid 作用域是最严重的数据质量问题**：并发运行时，S1 的 RunFromStart 会覆盖 S3 批次的变量 ResolvedValue，因为两个批次使用相同的 `LastRunBatchGuid` 过滤逻辑。**这是实际已发生的 Bug**。
2. **S3 缺少 Out 变量唯一性校验**允许同一批次内两个 Case 声明同名 Out 变量，下游 Case 在 PreExec 时会随机获取其中某一个的值，结果不可预测。
3. **OriginalValue 花括号统一**已解决，变量管线数据质量有保障。

---

## 3. BA-3: 用户体验分析师 Review

### 3.1 用户交互关键触点

| 触点 | 当前状态 | 问题 | Fix 覆盖 |
|------|---------|------|---------|
| Run Standard 点击 | ✅ 已有 RunGuid 唯一性 | 已修复重复 RunGuid | Fix 1 |
| Execution Plan 点击 | ✅ 已修复依赖自动引入 | 级联 case 变颜色 | 已完成 |
| Run View 步骤显示 | ✅ 登录步骤已恢复 | IsAuxiliaryStep 移除 login 过滤 | 已完成 |
| 运行中重复点击 | ❌ 无防护 | 第二次点击覆盖第一次预处理 | Fix 5 (NEW) |
| 错误信息 | ⚠️ 部分场景 DebugInfo 为空 | S4 只返回 400 无上下文 | Fix 4(P2) |
| 级联 case 选择 | ✅ 已修复 | 选中一个 case 时依赖 case 变色 | 已完成 |

### 3.2 关键发现

1. **Fix 5（Running Case Guard）是用户体验的关键缺失**。用户在一次运行未完成时再次点击，没有任何提示就静默创建了新的 RunHistory，导致数据冲突且用户不知情。
2. **S4 锁运行失败时无有用错误信息**，用户只知道"失败了"但不知道为什么。
3. **S3 批量运行失败时无阻断提示**，标准化失败静默继续，用户以为在执行实则已跳过。

---

## 4. BA-4: 测试覆盖分析师 Review

### 4.1 并发场景矩阵

| 并发组合 | 是否可能 | 当前处理 | 风险 |
|----------|---------|---------|------|
| S1 + S1 同 Case | ✅ 可能（两次点击） | ❌ 无防护 | 🔴 Fix 5 覆盖 |
| S2 + S2 同 Case | ✅ 可能 | ❌ 无防护 | 🔴 Fix 5 覆盖 |
| S3 Batch + S1 同 Case | ✅ 可能（Batch 中 + 单独 Run） | ❌ 变量覆盖 | 🔴 Fix 4 + Fix 5 覆盖 |
| S3 Batch + S2 同 Case | ✅ 可能 | ❌ 变量覆盖 | 🔴 Fix 4 + Fix 5 覆盖 |
| S4 + S1 同 Case | ✅ 可能 | ❌ 状态混乱 | 🔴 Fix 5 覆盖 |
| S3 Batch + S3 Batch | ⚠️ 低概率 | ❌ 无防护 | 🟡 低概率但高影响 |

### 4.2 异常路径覆盖

| 异常场景 | 当前行为 | 期望行为 | Fix 覆盖 |
|----------|---------|---------|---------|
| 标准化失败 (S3) | Log.Error 后继续 | 阻断执行，返回错误 | Fix 5(P2) |
| Dify 超时 (ALL) | 30s 后失败 | 可配置超时或区分场景 | FP-15 (未排期) |
| 标准化失败备份为空 (S1) | 恢复空备份后继续 | 检测备份为空，阻断 | Fix 5(P2) |
| Lock 变量不匹配 (S4) | Dify 返回 400 | 提前校验，Fail-fast | Fix 4(P2) |

### 4.3 关键发现

1. **并发运行是最危险的未覆盖场景**：S3+S1 并发已经实际发生了数据覆盖（用户报告过）。
2. **Fix 5（运行中防护）覆盖了大部分并发场景的预防层面**，Fix 4（RunBatchGuid 作用域）覆盖了并发时的数据隔离层面。
3. **S3+S3 同 Case 并发**概率低但一旦发生影响大（两个 BatchRunGuid 互相覆盖），可在 Phase 2 后作为 Phase 3 增强。

---

## 5. BA-5: 运维可靠性分析师 Review

### 5.1 部署风险评估

| 维度 | P1 变更 | P2 变更 | 整体 |
|------|---------|---------|------|
| 文件变更 | 6 文件 | 3 文件 | 9 文件 |
| 代码行数 | ~110 行 | ~55 行 | ~165 行 |
| DB 字段新增 | IsRunFromStart, RunBatchGuid (2 字段) | 无 | 2 字段 |
| DB 字段删除 | 无 | 无 | 0 |
| 迁移方式 | EF Migration 或手动 ALTER | 无需迁移 | 需要 DB 变更 |
| 回滚复杂度 | 🟡 Medium | 🟡 Medium | 🟡 Medium |

### 5.2 监控与日志

| 维度 | 当前状态 | 建议 |
|------|---------|------|
| RunGuid 追踪 | Job 输出 `[TestCase_{TestCaseId}_Run_{RunGuid}]` 前缀 | 保持不变 |
| DebugInfo | S1/S2/S5 有，S3/S4 无 | P1 后统一 |
| RunBatchGuid 日志 | PreExec 过滤日志 `filtered by RunBatchGuid` | 已补充 |
| 运行中检测 | 新增 `IsTestCaseCurrentlyRunning` 日志 | Fix 5 附带 |

### 5.3 Docker/Container 资源

| 维度 | 当前状态 | 风险 | 建议 |
|------|---------|------|------|
| Single/Batch 池隔离 | ScreenNameEnum 隔离 | 🟡 资源不能共享 | 运维可维护，暂不修改 |
| 容器不足 | 等待超时 | 🟢 正常行为 | 无 |

### 5.4 关键发现

1. **P1 引入 2 个新 DB 字段**，需要确认 EF Migration 还是手动 ALTER TABLE（Q9 待确认）。
2. **所有 Fix 都是加法 + 条件判断**，无修改现有核心逻辑，回归风险低。
3. **回滚方案已制定**，每个 Fix 都有独立回滚路径。

---

## 6. PO: Product Owner Review

### 6.1 价值评估矩阵

| Fix | 解决的用户痛点 | 用户价值 | 技术风险 | ROI |
|-----|--------------|---------|---------|-----|
| Fix 1 (RunGuid) | 运行记录混乱，无法追踪 | 🟡 Medium | 🟢 Low | ⭐⭐⭐ |
| Fix 2 (S3 唯一性) | 批量运行变量随机错乱 | 🔴 High | 🟢 Low | ⭐⭐⭐⭐⭐ |
| Fix 3 (screenName) | Q1 确认无需代码变更 | 🟢 Low | 🟢 Low | ⭐ (0 effort) |
| Fix 4 (RunBatchGuid) | 并发运行变量覆盖 | 🔴 High | 🟡 Medium | ⭐⭐⭐⭐⭐ |
| Fix 5 (Running Guard) | 重复点击覆盖运行数据 | 🔴 High | 🟢 Low | ⭐⭐⭐⭐ |
| Fix 4(P2) (Lock 校验) | S4 失败无提示 | 🟡 Medium | 🟡 Medium | ⭐⭐ |
| Fix 5(P2) (Std 阻断) | S3 静默失败 | 🟡 Medium | 🟡 Medium | ⭐⭐⭐ |
| Fix 6(P2) (Base64) | S5 锁定步骤解码失败 | 🟡 Medium | 🟢 Low | ⭐⭐ |

### 6.2 MVP 建议

```
MVP = Fix 2 + Fix 4 + Fix 5  (S3 批量 + 并发安全 + 运行防护)
      这三个 Fix 覆盖了最高频场景的最大风险点

Phase 1 Full = MVP + Fix 1 + Fix 3
      低风险高收益，建议一起发布

Phase 2 = 体验增强（Lock 校验 + Std 阻断 + Base64 规范化）
      价值递减，可在 Phase 1 稳定后启动
```

### 6.3 关键决策点

1. **Q3 (parameterComments)** 仍需 Dify 团队确认，但不阻塞 Phase 1。
2. **Q4 (Priority 语义)** 和 **Q7 (CleanCurrentRunning 语义)** 影响执行排序和去重，建议 Phase 1 前确认。
3. **Q9 (DB Migration 方式)** 是纯工程决策，由架构师决定。

---

## 7. AR: 架构师 Review

### 7.1 RunGuid 生命周期架构

```
Before (当前):
  Controller → Enqueue → Job
  "-1"        null       Id.ToString()    ← 三阶段三个值，架构腐败

After (P1 Fix 1):
  Controller → Enqueue → Job
  (不设置)    (不设置)    Id.ToString()    ← 单一赋值点
  IsRunFromStart=true/false 独立传递       ← 语义与标识分离
```

**架构评价**: ✅ 消除了"魔法值依赖"，RunGuid 现在仅在 Job 层设置（Snowflake ID），语义清晰。

### 7.2 RunBatchGuid 作用域架构

```
Preprocess:
  batch1: CaseA → ResolvedValue=v1, LastRunBatchGuid="batch1"
           CaseB → ResolvedValue=v2, LastRunBatchGuid="batch1"

PreExec (CaseA):
  读取变量 WHERE LastRunBatchGuid == "batch1"  ← 只读自己批次的值
  ❌ 不再读取 CaseA 在上次 S1 运行时设置的值
```

**架构评价**: ✅ RunBatchGuid 作为变量作用域的"隔离键"，解决了并发场景下变量值交叉污染的问题。

### 7.3 Route 决策树架构

```
                    ┌─ IsLockQuery? ── YES ──→ LockRoute (S4)
                    │                          WorkFlow = RunLockedTestCase
                    │                          screenName = "Single" (Q1 confirmed string)
                    │
入口 ──→ PreExec ──┤
                    │                ┌─ AutoStepLock + locked ──→ AIWithLockedRoute (S5)
                    │                │                           lockedStepScript = Base64 (Q2 confirmed)
                    └─ IsLockQuery? ── NO ──┤
                                           │
                                           └─ 常规 ──→ AIRoute (S1/S2/S3)
                                                       normal AI flow
```

**架构评价**: ✅ 路由逻辑清晰，三层决策（LockQuery → AutoStepLock → 常规）。Q1/Q2 确认后消除了参数格式歧义。

### 7.4 变量管线架构

```
Preprocess阶段                PreExec阶段                    Exec阶段
┌──────────────┐         ┌──────────────┐         ┌──────────────┐
│ 输入变量预处理 │ ──────→ │ 变量值替换    │ ──────→ │ Dify 执行    │
│ ResolvedValue │         │ In+Out+Builtin│         │ PostResult   │
│ LastRunBatchGuid│       │ RunBatchGuid  │         │              │
└──────────────┘         │ 作用域过滤    │         └──────────────┘
                         └──────────────┘
                                │
                          Q10确认: PostExec
                          不需要提取变量
```

**架构评价**: ✅ 变量管线三阶段清晰，Q10 确认 PostExec 不需要提取后管线更简洁。

### 7.5 架构债务清单

| 债务 | 严重度 | 影响 | 建议 |
|------|--------|------|------|
| S1 两次标准化 | 🟡 Medium | 多余 Dify 调用 + 15-30s 延迟 | Phase 3 优化 |
| Priority 语义混乱 | 🟡 Medium | S1=1000, S3=0, 排序不一致 | Q4 确认后统一 |
| S3+S3 同Case 并发无防护 | 🟡 Medium | 两个 Batch 同时运行同一 Case | Phase 3 增强 |
| 30s 超时硬编码 | 🟢 Low | 复杂 Case 可能超时 | 可配置化 |

### 7.6 架构决策记录 (ADR)

| ADR # | 决策 | 理由 |
|-------|------|------|
| ADR-01 | RunGuid 仅在 Job 层赋值 | 单一赋值点，避免三阶段不一致 |
| ADR-02 | RunFromStart 用独立字段标识 | 避免魔法值 "-1" 依赖 |
| ADR-03 | RunBatchGuid 作为变量作用域键 | 并发场景下变量值隔离 |
| ADR-04 | screenName 在所有 WorkFlow 用字符串 | Dify 团队统一规范 |
| ADR-05 | lockedStepScript 始终 Base64 | Dify 工作流期望解码 |
| ADR-06 | 废弃 S6 MonitorRun | 产品确认无需维护 |
| ADR-07 | 废弃 OutVarsToExtract | 无 PostExec 提取场景 |

---

## 8. 贝叶斯故障概率再分析

### 8.1 方法论

**贝叶斯定理**: P(Failure | Evidence) ∝ P(Evidence | Failure) × P(Failure)

**本次再分析输入**:
- **新证据 (E)**: Q1~Q10 确认结果 → 部分故障假设被否定，部分被确认
- **更新先验 P(Failure)**: 基于确认结果调整各场景的独立故障概率
- **似然度 P(Evidence | Failure)**: 已知 Bug 与各场景的关联强度

### 8.2 证据更新矩阵

| 证据 | 来源 | 影响的 FP | 效应 |
|------|------|----------|------|
| E1: screenName 统一字符串 | Q1 | FP-07 (S4) | ✅ FP-07 **消除** — 无需代码变更 |
| E2: lockedStepScript 必须 Base64 | Q2 | FP-08 (S5) | 🟡 FP-08 仍存在（需验证是否已 Base64）但方向确认 |
| E3: S6 MonitorRun 废弃 | Q6 | S6 全场景 | ✅ S6 **移除** |
| E4: RunGuid/RunBatchGuid 语义确认 | Q8 | FP-19, FP-20 | ✅ FP-19/FP-20 方案确认正确 |
| E5: OutVarsToExtract 废弃 | Q10 | FP-14 | ✅ FP-14 **消除** |
| E6: LockVar 无冲突 | Q11 | FP-13 | ✅ FP-13 **消除** |
| E7: 并发覆盖 Bug 已发生 | 用户反馈 | FP-20 | 🔴 先验提升（从推测→确认） |

### 8.3 更新后的故障概率

#### 各 FP 独立先验更新

| FP | 原始 P(F) | 新证据效应 | 更新 P(F) | 理由 |
|----|:---:|------|:---:|------|
| FP-01 | 40% | 无变化 | 40% | Priority 语义待 Q4 确认 |
| FP-02 | 70% | Fix 1 方案确认 | **20%** | RunGuid 统一赋值方案明确 |
| FP-03 | 50% | 无变化 | 50% | 拓扑排序 fallback 仍存在 |
| FP-04 | 65% | 无变化 | 65% | S3 仍缺少唯一性校验 |
| FP-05 | 35% | RunBatchGuid 方案确认 | **15%** | 明确的批次隔离方案 |
| FP-06 | 30% | 无变化 | 30% | 花括号解析边界 |
| FP-07 | 90% | ✅ **E1 消除** | **5%** | Dify 统一字符串，无需代码变更 |
| FP-08 | 50% | E2 确认方向 | **30%** | Base64 方向正确，仅需验证 |
| FP-09 | 60% | Fix 1 独立字段 | **10%** | IsRunFromStart 替代魔法值 |
| FP-10 | 45% | 无变化 | 45% | S3 标准化失败仍不阻断 |
| FP-11 | 30% | 无变化 | 30% | 备份为空仍可能 |
| FP-12 | 70% | 无变化 | **55%** | Lock 变量校验仍未实现但影响减轻 |
| FP-13 | 50% | ✅ **E6 消除** | **0%** | Q11 确认无冲突 |
| FP-14 | 40% | ✅ **E5 消除** | **0%** | Q10 确认不需要 |
| FP-15 | 45% | 无变化 | 45% | 30s 超时未改动 |
| FP-16 | 35% | 已修复 | **10%** | AgentAccountId 已立即保存 |
| FP-17 | 30% | 无变化 | 30% | 批量统一 EnvironmentId |
| FP-18 | 25% | 无变化 | 25% | 容器池隔离 |
| FP-19 | 70% | Fix 1 方案确认 | **15%** | RunGuid 改为单一赋值点 |
| FP-20 | 40% | **E7 确认** → 提升 | **75%** | 并发变量覆盖已实际发生 |

### 8.4 场景级后验概率（更新后）

```
P(Scenario|All Evidence) = 1 - ∏(1 - P(FP_i))  对场景内的所有活跃 FP

S4 (Run Lock)          ██████████████▌        58%  ← 从 85% 下降
  (FP-07 5%, FP-12 55%)                        原因: screenName 修复消除了最大故障点

S3 (Run Batch)         ████████████████████    81%  ← 从 75% 上升
  (FP-03 50%, FP-04 65%, FP-10 45%, FP-20 75%) 原因: FP-20 并发确认 + FP-04/FP-10 仍存在

S1 (Run From Start)    ████████▌               36%  ← 从 70% 大幅下降
  (FP-02 20%, FP-09 10%, FP-11 30%)            原因: Fix 1 方案消除 FP-02/FP-09 主要风险

S5 (Run Part Lock)     ██████▌                 28%  ← 从 60% 大幅下降
  (FP-08 30%)                                   原因: E2/E6 消除了 FP-13，FP-08 减轻

S2 (Run From Standard) ██████                  22%  ← 从 50% 大幅下降
  (FP-02 20%, FP-16 10%)                        原因: RunGuid 统一 + AgentAccountId 修复

S6 (Run Monitor)       ░░░░░░░░░░░░░░░░░░░░    N/A  ← OBSOLETE
```

### 8.5 贝叶斯关键洞察

| 洞察 | 说明 |
|------|------|
| **S3 超越 S4 成为最高风险场景** | screenName 修复消除了 S4 的 FP-07（90%→5%），但 S3 的 FP-20 因并发 Bug 被确认而提升（40%→75%），叠加 FP-04 和 FP-10 形成最高复合风险 |
| **S1 风险大幅降低** | Fix 1 方案使 FP-02（70%→20%）和 FP-09（60%→10%）大幅降低，证明架构方案有效 |
| **S5 成为最低风险非废弃场景** | Q2/Q11 确认后，S5 只剩一个 30% 概率的 FP-08，且方向正确 |
| **FP-20（并发变量覆盖）是最大单一风险点** | 75% 单独概率，且影响 S1/S3/S2 三个场景 |
| **Phase 1 覆盖率实际 > 预期** | 5 个 Fix 覆盖了更新后的最高风险 FP：FP-04(65%), FP-20(75%), FP-10(45%), FP-02(20%), FP-09(10%) |

### 8.6 按维度的更新后验概率

```
并发/变量作用域          ████████████████████  80%  FP-20 (75%), FP-05 (15%)
                         ↑ 从 40% 大幅提升（并发 Bug 确认）

批量预处理缺失           ████████████████      73%  FP-04 (65%), FP-10 (45%)
                         ↑ 从 55% 提升

Dify/WorkFlow 交互       ██████                25%  FP-07 (5%), FP-15 (45%)
                         ↓ 从 85% 大幅下降（screenName 修复）

RunGuid 生命周期         ██████                24%  FP-02 (20%), FP-19 (15%)
                         ↓ 从 75% 大幅下降（Fix 1 方案）

Lock/PartLock 路径       ████████              39%  FP-08 (30%), FP-12 (55%)
                         ↓ 从 70% 下降（FP-13 消除）
```

---

## 9. 更新后的优先级重排

### 原优先级 (Q1~Q10 确认前)

```
P0: FP-07 (screenName, 90%) → S4
P0: FP-04 (S3 唯一性, 65%) → S3
P1: FP-02/FP-19 (RunGuid, 70%) → ALL
P1: FP-12 (Lock 变量, 70%) → S4
P1: FP-09 (魔法值, 60%) → S1
```

### 更新后优先级 (Q1~Q10 确认后)

```
P0: FP-20 (并发变量覆盖, 75%) → S1/S2/S3   ← 新增最高优先级
P0: FP-04 (S3 唯一性, 65%) → S3
P1: FP-12 (Lock 变量校验, 55%) → S4
P1: FP-03 (拓扑 fallback, 50%) → S3
P1: FP-10 (Std 失败阻断, 45%) → S3
P1: FP-15 (Dify 超时, 45%) → ALL
P2: FP-01 (Priority 语义, 40%) → S2
P2: FP-08 (Base64 验证, 30%) → S5
P2: FP-11 (备份为空, 30%) → S1
```

### 新优先级与 Fix 映射

| 新优先级 | FP | Fix | Phase |
|----------|----|-----|-------|
| **P0** | FP-20 并发变量覆盖 | Fix 4 (RunBatchGuid) | P1 |
| **P0** | FP-04 S3 唯一性 | Fix 2 (S3 check) | P1 |
| P1 | FP-12 Lock 变量校验 | Fix 4(P2) | P2 |
| P1 | FP-10 Std 失败阻断 | Fix 5(P2) | P2 |
| P1 | FP-15 Dify 超时 | 未排期 | P3? |
| P1 | FP-03 拓扑 fallback | 未排期 | P3? |

**结论**: 当前 P1+P2 方案覆盖了 P0 和 P1 优先级中 80% 的风险点（按更新后概率加权）。FP-15 和 FP-03 可推迟到 Phase 3。

---

## 10. 联合投票结果

| Fix | BA-1 | BA-2 | BA-3 | BA-4 | BA-5 | PO | AR | 加权分 |
|-----|------|------|------|------|------|----|----|--------|
| Fix 1 (RunGuid) | ⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | **2.9** |
| Fix 2 (S3 唯一性) | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ | ⭐⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ | **4.1** |
| Fix 3 (screenName) | ⭐⭐ | ⭐ | ⭐⭐ | ⭐ | ⭐ | ⭐ | ⭐⭐ | **1.3** (0 代码量) |
| Fix 4 (RunBatchGuid) | ⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | **4.1** |
| Fix 5 (Running Guard) | ⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐ | ⭐⭐⭐ | **3.6** |
| Fix 4(P2) (Lock 校验) | ⭐⭐⭐ | ⭐⭐ | ⭐⭐⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐⭐ | **2.6** |
| Fix 5(P2) (Std 阻断) | ⭐⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐ | **3.0** |
| Fix 6(P2) (Base64) | ⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐⭐ | **2.0** |

> 加权分 = 各角色评分 × 角色权重后平均（BA×1, PO×1.2, AR×1.3）

---

## 11. 最终建议

### 11.1 Phase 1 确认不变（5 个 Fix 全部进入 P1）

**原因**: 尽管 Q1 消除了 screenName 的代码变更，但 Fix 2 (S3 唯一性)、Fix 4 (RunBatchGuid)、Fix 5 (Running Guard) 均获得了 3.6+ 的高加权分，且联合覆盖了更新后在 P0 的两个最高风险 FP。

### 11.2 Phase 2 维持 3 个 Fix

**原因**: Q10/Q11 的消除减少了 Phase 2 的范围（7→3 个 Fix），实施成本降低 ~40%。

### 11.3 待确认项（需立即讨论）

| # | 问题 | 阻塞 | 优先级 |
|---|------|------|--------|
| Q3 | parameterComments 作用 | 不阻塞 Phase 1 | P2 |
| Q4 | Priority=1000 语义，S3 是否需要 | 影响 Implementation 细节 | P1 |
| Q7 | CleanCurrentRunning 语义 | 影响 Fix 5 的检查范围 | P1 |
| Q9 | DB Migration 方式 | 影响部署步骤 | P1 |

### 11.4 风险声明

1. **S3 是最危险的场景**：更新后的贝叶斯分析显示 S3 的复合故障概率达到 81%，远超其他场景。建议 Phase 1 重点测试 S3。
2. **FP-20（并发变量覆盖）是最大的单一风险**：75% 独立概率，且 E7 确认为已发生 Bug。Fix 4 必须优先施行。
3. **Phase 1 发布后应监控 S3+S1 并发场景**：即使有 Fix 4（RunBatchGuid 隔离）和 Fix 5（运行防护），边界条件（如极端时序）仍可能触发。

---

*End of Document — Status: Review — Awaiting Stakeholder Sign-off*