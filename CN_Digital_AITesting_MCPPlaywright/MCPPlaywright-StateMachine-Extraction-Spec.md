# TestCaseRunStatus StateMachine Extraction Spec

> Version: 2.0 | Date: 2026-06-13 | Status: Draft

---

## 0. Review Board

| Role | Name | Responsibility |
|------|------|----------------|
| PM | — | Business value, priority, user impact |
| BA | — | Requirements completeness, edge cases, acceptance criteria |
| Architect-1 (Domain) | — | State machine model, transition rules, domain correctness |
| Architect-2 (Infra) | — | DI, persistence, logging, performance |
| Architect-3 (Migration) | — | Phased plan, rollback, deployment safety |

---

## 1. PM Perspective — Why & What

### 1.1 Business Value

| Dimension | Before | After |
|-----------|--------|-------|
| Bug定位 | 状态异常时无法追溯谁改的、为什么改 | 每次转换有审计日志：who/when/why |
| 非法状态 | `NoRun → Deferred` 静默成功，用户看到"卡住" | 编译期+运行期双重防护，非法转换直接报错 |
| 维护成本 | 改一个状态要翻5个文件20个点 | 改一个状态只改1个类 |
| 死代码 | `CheckBatchDependenciesAsync` 残留 | 清理干净 |

### 1.2 User Impact

- **前端无感**：API 返回的 RunStatus 值不变，前端不需要改
- **Batch Run 更可靠**：消除双写，减少 DB 不一致窗口
- **Debug 体验提升**：状态卡住时看日志即可定位

### 1.3 Priority Decision

| Phase | Priority | Rationale |
|-------|----------|-----------|
| P1 Create StateMachine | P0 | 基础设施，其他阶段依赖 |
| P2 DownstreamTrigger | P1 | Batch Run 核心路径 |
| P3 EnqueueService | P1 | Batch Run 核心路径 + 消除双写 |
| P4 AutoJob | P1 | 执行核心路径 + 清理死代码 |
| P5 Controller | P2 | 手动操作路径，频率低 |
| P6 BatchDetailJob | P2 | 辅助Job，频率低 |
| P7 Private Setter | P3 | 编译期锁门，收尾 |

---

## 2. BA Perspective — Requirements & Edge Cases

### 2.1 Functional Requirements

| ID | Requirement | Acceptance Criteria |
|----|-------------|---------------------|
| FR-01 | 状态转换必须经过 StateMachine | 任何 `RunStatus =` 赋值都通过 StateMachine 方法 |
| FR-02 | 非法转换必须拒绝 | `NoRun → Deferred` 等非法转换抛 BusinessException |
| FR-03 | 每次转换必须记录审计日志 | 日志格式：`[StateMachine] TestCaseId=X: {From} → {To} (trigger=Y)` |
| FR-04 | Deferred → NoStart 必须由 DownstreamTrigger 触发 | AutoJob 不消费 Deferred 状态的用例 |
| FR-05 | 超时 Deferred 必须可强制释放 | ForceRelease 跳过上游检查，直接 Deferred → NoStart |
| FR-06 | 消除双写 | 依赖用例入队只写一次 DB（直接 Deferred） |

### 2.2 Edge Cases

| ID | Scenario | Current Behavior | Expected Behavior |
|----|----------|-----------------|-------------------|
| EC-01 | 两个上游同时完成，触发同一下游 | 两次 `Deferred → NoStart`，第二次 NoStart→NoStart | 第二次幂等，不报错 |
| EC-02 | 上游完成时下游已被手动重跑 | 下游是 Running，DownstreamTrigger 尝试改 NoStart | StateMachine 拒绝 Running→NoStart，跳过 |
| EC-03 | AutoJob 消费时 case 已被 Controller 停止 | RunStatus=Finished，AutoJob 尝试改 Running | StateMachine 拒绝 Finished→Running，跳过 |
| EC-04 | Batch Run 入队时 SuiteId=0（非批量） | 不走依赖逻辑，直接 NoStart | 不变，StateMachine 不介入 |
| EC-05 | ForceRelease 超时 Deferred | 直接改 NoStart，不检查上游 | StateMachine.ForceRelease 跳过验证 |
| EC-06 | Controller 重跑 Finished 的 case | Finished → NoStart | ReRun 允许，StateMachine 验证通过 |

### 2.3 Transition Matrix (Complete)

| From \ To | NoRun(0) | NoStart(1) | Running(2) | Finished(3) | Deferred(4) |
|-----------|----------|------------|------------|-------------|-------------|
| **NoRun(0)** | - | Enqueue | BLOCKED | BLOCKED | BLOCKED |
| **NoStart(1)** | BLOCKED | - | Start | BLOCKED | Defer |
| **Running(2)** | BLOCKED | BLOCKED | - | Complete/Fail/Cancel | BLOCKED |
| **Finished(3)** | Reset | ReRun | BLOCKED | - | BLOCKED |
| **Deferred(4)** | BLOCKED | Release/ForceRelease | BLOCKED | BLOCKED | - |

---

## 3. Architect-1 (Domain) — State Machine Design

### 3.1 Transition Graph

```
                    Enqueue              Start              Complete/Fail/Cancel
  NoRun(0) ───────────────→ NoStart(1) ──────────→ Running(2) ──────────────────→ Finished(3)
                               ↑    ↑                                              │    │
                               │    │  Defer                                       │    │
                               │    └──────────────────────────────────────────┐  │    │
                               │                                               ↓  │    │
                            Release                                        Deferred(4) │
                               │                                               ↑     │
                               │                                               │     │
                               └───────────────────────────────────────────────┘     │
                                                                                      │
                          Reset ──────────────────────────────────────────────────────┘
                          ReRun ──────────────────────────────────────────────────────┘
                              (Finished → NoStart)
                              (Finished → NoRun)
```

### 3.2 Class Design

```csharp
/// <summary>
/// Centralized state machine for TestCaseRunStatus transitions.
/// All RunStatus changes MUST go through this class.
/// </summary>
public class TestCaseRunStateMachine
{
    #region Transition Table

    private static readonly Dictionary<TestCaseRunStatus, HashSet<TestCaseRunStatus>> LegalTransitions = new()
    {
        [TestCaseRunStatus.NoRun]    = new() { TestCaseRunStatus.NoStart },
        [TestCaseRunStatus.NoStart]  = new() { TestCaseRunStatus.Running, TestCaseRunStatus.Deferred },
        [TestCaseRunStatus.Running]  = new() { TestCaseRunStatus.Finished },
        [TestCaseRunStatus.Finished] = new() { TestCaseRunStatus.NoStart, TestCaseRunStatus.NoRun },
        [TestCaseRunStatus.Deferred] = new() { TestCaseRunStatus.NoStart },
    };

    #endregion

    #region Public API — Semantic Transition Methods

    /// <summary>NoRun → NoStart (case enqueued for execution)</summary>
    public void Enqueue(TestCaseRunHistoryEntity entity);

    /// <summary>NoStart → Deferred (dependent case waiting for upstream)</summary>
    public void Defer(TestCaseRunHistoryEntity entity);

    /// <summary>Deferred → NoStart (upstream finished, downstream ready)</summary>
    public void Release(TestCaseRunHistoryEntity entity);

    /// <summary>Deferred → NoStart (force-release, skips upstream check)</summary>
    public void ForceRelease(TestCaseRunHistoryEntity entity);

    /// <summary>NoStart → Running (execution started)</summary>
    public void Start(TestCaseRunHistoryEntity entity);

    /// <summary>Running → Finished (execution succeeded)</summary>
    public void Complete(TestCaseRunHistoryEntity entity);

    /// <summary>Running → Finished (execution failed)</summary>
    public void Fail(TestCaseRunHistoryEntity entity);

    /// <summary>Running → Finished (execution cancelled by user)</summary>
    public void Cancel(TestCaseRunHistoryEntity entity);

    /// <summary>Finished → NoStart (manual re-run)</summary>
    public void ReRun(TestCaseRunHistoryEntity entity);

    /// <summary>Finished → NoRun (reset to initial state)</summary>
    public void Reset(TestCaseRunHistoryEntity entity);

    #endregion

    #region Validation

    public bool CanTransition(TestCaseRunStatus from, TestCaseRunStatus to);
    public void EnsureCanTransition(TestCaseRunStatus from, TestCaseRunStatus to);

    #endregion

    #region Audit

    private void LogTransition(TestCaseRunHistoryEntity entity,
        TestCaseRunStatus from, TestCaseRunStatus to, string trigger);

    #endregion
}
```

### 3.3 Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| StateMachine 是否持有 DB 读写？ | 否，只改 entity 内存状态 | 职责单一，调用方负责 SaveForm |
| ForceRelease 是否跳过验证？ | 是，但记录 Warn 日志 | 超时强释是运维手段，不应被状态规则阻挡 |
| 幂等性：NoStart→NoStart？ | 静默成功，不报错 | EC-01 场景，两个上游同时释放同一下游 |
| 异常类型 | BusinessException | 符合项目全局异常规范 |
| DI 生命周期 | Singleton（无状态） | 转换表是 static，无实例状态 |

---

## 4. Architect-2 (Infra) — DI, Persistence, Logging

### 4.1 DI Registration

```csharp
// Startup.cs — Singleton, no state
services.AddSingleton<TestCaseRunStateMachine>();
```

### 4.2 Persistence Strategy

| Concern | Decision |
|---------|----------|
| StateMachine 是否直接写 DB？ | 否。只改 entity.RunStatus，调用方负责 SaveForm |
| 双写消除方案 | EnqueueService 中 Defer() 在 EnqueueTestCaseAsync 之后调用，只 SaveForm 一次 |
| 事务一致性 | 不变——StateMachine 不引入新事务边界 |

### 4.3 Logging Format

```
[StateMachine] TestCaseId=123 RunHistoryId=456: NoStart → Deferred (trigger=Defer)
[StateMachine] TestCaseId=123 RunHistoryId=456: Deferred → NoStart (trigger=Release)
[StateMachine] TestCaseId=123 RunHistoryId=456: NoStart → Running (trigger=Start)
[StateMachine] TestCaseId=123 RunHistoryId=456: Running → Finished (trigger=Fail)
[StateMachine] WARN: TestCaseId=123 ForceRelease bypassed validation: Deferred → NoStart
```

### 4.4 Performance

| Concern | Impact |
|---------|--------|
| Dictionary lookup per transition | O(1), negligible |
| Extra log per transition | 1 line per transition, acceptable |
| No extra DB query | StateMachine 不查 DB |

---

## 5. Architect-3 (Migration) — Phased Plan

### 5.1 Phase Dependency Graph

```
P1 (Create) ──┬──→ P2 (DownstreamTrigger) ──┐
              ├──→ P3 (EnqueueService) ──────┤
              ├──→ P4 (AutoJob) ─────────────┤──→ P7 (Private Setter)
              ├──→ P5 (Controller) ──────────┤
              └──→ P6 (BatchDetailJob) ──────┘

P2-P6: independent, any order after P1
P7:    requires P2-P6 all complete
```

### 5.2 Call Site Inventory

| # | File | Line | Current | → StateMachine Method | Phase |
|---|------|------|---------|----------------------|-------|
| 1 | TestCaseEnqueueService.cs | 118 | `= NoStart` | `Enqueue()` | P3 |
| 2 | TestCaseEnqueueService.cs | 133 | `= Deferred` | `Defer()` | P3 |
| 3 | TestCaseEnqueueService.cs | 492 | `= NoStart` | `Enqueue()` | P3 |
| 4 | PostTestCaseToAIAgentJob.cs | 181 | `= Running` | `Start()` (guard) | P4 |
| 5 | PostTestCaseToAIAgentJob.cs | 209 | `= Finished` | `Fail()` | P4 |
| 6 | PostTestCaseToAIAgentJob.cs | 271 | `= Finished` | `Fail()` | P4 |
| 7 | PostTestCaseToAIAgentJob.cs | 313 | `= Finished` | `Fail()` | P4 |
| 8 | PostTestCaseToAIAgentJob.cs | 363 | `= Finished` | `Fail()` | P4 |
| 9 | PostTestCaseToAIAgentJob.cs | 589 | `= Finished` | `Fail()` | P4 |
| 10 | PostTestCaseToAIAgentJob.cs | 629 | `= Finished` | `Fail()` | P4 |
| 11 | PostTestCaseToAIAgentJob.cs | 1102 | `= Running` | `Start()` | P4 |
| 12 | PostTestCaseToAIAgentJob.cs | 1147 | `= Finished` | `Fail()` | P4 |
| 13 | DownstreamTriggerService.cs | 75 | `Deferred→NoStart` | `Release()` | P2 |
| 14 | DownstreamTriggerService.cs | 103 | `Deferred→NoStart` | `ForceRelease()` | P2 |
| 15 | TestCaseController.cs | 1820 | `= Finished` | `Fail()` | P5 |
| 16 | TestCaseController.cs | 2973 | `= NoStart` | `ReRun()` | P5 |
| 17 | TestCaseController.cs | 3275 | `= NoRun` | `Reset()` | P5 |
| 18 | TestCaseController.cs | 3419 | `= Finished` | `Cancel()` | P5 |
| 19 | TestCaseController.cs | 4382 | `= Running` | `Start()` | P5 |
| 20 | UpdateTestCaseRunResultToBatchDetailJob.cs | 91 | `= Finished` | `Fail()` | P6 |

### 5.3 Phase Details

---

#### Phase P1: Create StateMachine (P0)

**Goal**: Introduce class, zero impact on existing code.

| File | Action |
|------|--------|
| YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseRunStateMachine.cs | **Create** |

**Verification**:
- [ ] All 7 legal transitions pass
- [ ] All 18 illegal transitions throw BusinessException
- [ ] Every transition produces structured log
- [ ] Unit test coverage ≥ 90%

**Rollback**: Delete file. **Impact**: ✅ None.

---

#### Phase P2: Migrate DownstreamTriggerService (P1)

**Goal**: Deferred → NoStart 走 StateMachine.

| File | Action |
|------|--------|
| DownstreamTriggerService.cs | `= NoStart` → `Release()` / `ForceRelease()` |

**Verification**:
- [ ] Batch run: Deferred → NoStart still works
- [ ] Force-release for stale cases still works

**Rollback**: Revert 1 file. **Impact**: ✅ None.

---

#### Phase P3: Migrate TestCaseEnqueueService (P1)

**Goal**: 入队走 StateMachine，消除双写。

| File | Action |
|------|--------|
| TestCaseEnqueueService.cs | `= NoStart` → `Enqueue()`, `= Deferred` → `Defer()` |

**Double-write elimination**:
```csharp
// BEFORE: 2 DB writes
var result = await EnqueueTestCaseAsync(req);       // INSERT with NoStart
result.RunHistoryEntity.RunStatus = Deferred;
await _runHistoryBLL.SaveForm(result.RunHistoryEntity); // UPDATE to Deferred

// AFTER: 1 DB write
var result = await EnqueueTestCaseAsync(req);
_stateMachine.Defer(result.RunHistoryEntity);       // memory: NoStart → Deferred
await _runHistoryBLL.SaveForm(result.RunHistoryEntity); // INSERT with Deferred
```

**Verification**:
- [ ] Independent case → NoStart (1 write)
- [ ] Dependent case → Deferred (1 write, not 2)
- [ ] Batch run end-to-end works

**Rollback**: Revert 1 file. **Impact**: ⚠️ Minor — verify batch run.

---

#### Phase P4: Migrate AutoJob + Remove Dead Code (P1)

**Goal**: 执行路径走 StateMachine，清理死代码。

| File | Action |
|------|--------|
| PostTestCaseToAIAgentJob.cs | `= Running` → `Start()`, `= Finished` → `Fail()` |
| PostTestCaseToAIAgentJob.cs | **Delete** `CheckBatchDependenciesAsync` (dead code) |
| PostTestCaseToAIAgentJob.cs | **Delete** `_deferCountByTestCaseId` / `MAX_DEFER_ATTEMPTS` |

**Verification**:
- [ ] AutoJob cycle: NoStart → Running → Finished
- [ ] No compilation errors after dead code removal

**Rollback**: Revert 1 file. **Impact**: ⚠️ Minor — verify AutoJob cycle.

---

#### Phase P5: Migrate TestCaseController (P2)

**Goal**: 手动操作走 StateMachine。

| File | Action |
|------|--------|
| TestCaseController.cs | 5 sites → `ReRun()` / `Reset()` / `Cancel()` / `Start()` / `Fail()` |

**Verification**:
- [ ] Manual re-run, stop, reset all work via API

**Rollback**: Revert 1 file. **Impact**: ✅ None.

---

#### Phase P6: Migrate BatchDetailJob (P2)

**Goal**: 辅助 Job 走 StateMachine。

| File | Action |
|------|--------|
| UpdateTestCaseRunResultToBatchDetailJob.cs | 1 site → `Fail()` |

**Rollback**: Revert 1 line. **Impact**: ✅ None.

---

#### Phase P7: Private Setter — Compile-time Gate (P3)

**Goal**: 编译期防止绕过 StateMachine。

| File | Action |
|------|--------|
| TestCaseRunHistoryEntity.cs | `RunStatus { get; set; }` → `RunStatus { get; private set; }` |
| TestCaseRunStateMachine.cs | Use `internal` accessor or reflection to set |

**Verification**:
- [ ] `grep "RunStatus ="` returns zero outside StateMachine
- [ ] Compilation succeeds

**Rollback**: Revert setter to public. **Impact**: ⚠️ Compilation gate.

---

### 5.4 Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | None — additive | N/A | Delete file | 🟢 |
| P2 | Validation blocks valid release | `ForceRelease` bypasses | Revert 1 file | 🟢 |
| P3 | Double-write removal | Test batch run E2E | Revert 1 file | 🟡 |
| P4 | Dead code removal | Grep confirms unused | Revert 1 file | 🟡 |
| P5 | API behavior change | Same transitions | Revert 1 file | 🟢 |
| P6 | Trivial | N/A | Revert 1 line | 🟢 |
| P7 | Compilation break | Grep before apply | Revert setter | 🟡 |

---

## 6. Verification Checklist (Aggregate)

### Per-Phase

| Phase | Key Check |
|-------|-----------|
| P1 | Unit tests: 7 legal + 18 illegal transitions |
| P2 | Batch run: Deferred → NoStart |
| P3 | Batch run: single DB write for Deferred |
| P4 | AutoJob: full cycle NoStart → Running → Finished |
| P5 | API: re-run, stop, reset |
| P6 | Batch detail sync: stale → Finished |
| P7 | Compilation: zero `RunStatus =` outside StateMachine |

### End-to-End Smoke Test

| Scenario | Steps | Expected |
|----------|-------|----------|
| Single run | Click Run → AutoJob picks up → Finished | NoRun → NoStart → Running → Finished |
| Batch run (no deps) | Batch Run → all parallel | All: NoRun → NoStart → Running → Finished |
| Batch run (A→B→C) | Batch Run → C runs first → B → A | C: NoStart→Running→Finished, B: Deferred→NoStart→Running→Finished, A: Deferred→NoStart→Running→Finished |
| Manual stop | Running → click Stop | Running → Finished (Cancelled) |
| Manual re-run | Finished → click ReRun | Finished → NoStart |
| Stale Deferred | Wait 30min → ForceRelease | Deferred → NoStart |

---

## 7. Files Changed Summary

### Created

| File | Phase |
|------|-------|
| YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseRunStateMachine.cs | P1 |

### Modified

| File | Phase | Change |
|------|-------|--------|
| DownstreamTriggerService.cs | P2 | StateMachine calls |
| TestCaseEnqueueService.cs | P3 | StateMachine calls + double-write removal |
| PostTestCaseToAIAgentJob.cs | P4 | StateMachine calls + dead code removal |
| TestCaseController.cs | P5 | StateMachine calls |
| UpdateTestCaseRunResultToBatchDetailJob.cs | P6 | StateMachine call |
| TestCaseRunHistoryEntity.cs | P7 | Private setter |

### Deleted

| Item | Phase | Location |
|------|-------|----------|
| `CheckBatchDependenciesAsync` method | P4 | PostTestCaseToAIAgentJob.cs |
| `_deferCountByTestCaseId` field | P4 | PostTestCaseToAIAgentJob.cs |
| `MAX_DEFER_ATTEMPTS` constant | P4 | PostTestCaseToAIAgentJob.cs |

---

*End of Document — Status: Draft*
