# MCPPlaywright Six-Scenario Failure Remediation Spec

> Version: 2.0 | Date: 2026-05-20 | Status: Approved
> Source: [docs/MCPPlaywright-Master-Fix-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Master-Fix-Spec.md)

---

## 1. Context & Problem

### 1.1 Current State

The MCPPlaywright test execution system has 5 active run scenarios (RunFromStart, RunFromStandard, RunBatch, RunLock, RunPartLock). S6 MonitorRun is obsolete. The scenarios share ~80% of the PreExec pipeline but diverge at key decision points. The divergence logic is scattered across Controller, EnqueueService, and PostTestCaseToAIAgentJob, creating **20 identified failure points** as documented in [Six-Scenarios-Failure-Analysis.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Six-Scenarios-Failure-Analysis.md).

Root causes converge to **7 core issues** (20 → 7 after root-cause clustering):

| Root Cause | Description | FPs |
|------------|-------------|-----|
| **A** | RunGuid 3-stage assignment chaos | FP-02, FP-09, FP-19 |
| **B** | S3 batch path missing Out-variable uniqueness check | FP-04 |
| **C** | Dify parameter format not route-aware (screenName) | FP-07 |
| **D** | PreExec variables not scoped by RunBatchGuid | FP-20 (NEW, confirmed concurrency bug) |
| **E** | Lock/PartLock path fragile — no validation, ambiguous encoding | FP-08, FP-12 |
| **F** | Standardization/variable pipeline tolerance gaps — silent continue, empty backup | FP-10, FP-11 |
| **G** | No running-case guard — duplicate runs silently corrupt state | NEW |

### 1.2 Why Change

| Dimension | Before | After |
|-----------|--------|-------|
| RunFromStart detection | Magic value `"-1"` in RunGuid | Explicit `IsRunFromStart` boolean |
| RunGuid assignment | 3 stages, 3 values | Single point in Job |
| S3 batch validation | No Out-variable uniqueness check | `ValidateSuiteOutVariableUniquenessAsync` called |
| screenName format | Ambiguous, LockRoute expected number | Confirmed string everywhere (Q1) |
| Concurrent variable safety | Any RunBatchGuid matches | Scoped to current RunBatchGuid |
| Running duplicate guard | None | Pre-enqueue active-run check |
| S4 Lock variable validation | None, fails at Dify with 400 | Fail-fast before Dify submission |
| S3/S1 standardization failure | Silent continue with null steps | Blocked with error message |

Posterior Bayesian analysis (post Q1~Q11 confirmations):

| Scenario | Current P(Failure) | Post-Fix P(Failure) | Δ |
|----------|:---:|:---:|:---:|
| S3 Run Batch | **81%** | ~30% | -51% |
| S4 Run Lock | **58%** | ~25% | -33% |
| S1 Run From Start | **36%** | ~12% | -24% |
| S5 Run Part Lock | **28%** | ~10% | -18% |
| S2 Run From Standard | **22%** | ~8% | -14% |

### 1.3 Target State

```
Phase 1 (P0 Critical) ──────── Phase 2 (P1 High) ──────── Phase 3 (P2 Medium)
     │                              │                              │
     ├─ Fix 1: RunGuid unification  ├─ Fix 4(P2): Lock validate   ├─ Q4: Priority semantics
     ├─ Fix 2: S3 Out check         ├─ Fix 5(P2): Std failure     ├─ Q5: S1 double std optimize
     ├─ Fix 3: screenName (no-op)   └─ Fix 6(P2): Base64 norm     ├─ Q7: CleanCurrentRunning
     ├─ Fix 4: RunBatchGuid scoping                              ├─ FP-03: Topology fallback
     └─ Fix 5: Running case guard                                ├─ FP-15: 30s timeout config
                                                                 ├─ FP-17: EnvId mismatch
                                                                 └─ S3+S3 concurrent guard
```

---

## 2. Scenario Inventory

| # | Scenario | Entry | Condition | Post-Fix P(F) |
|---|----------|-------|-----------|:---:|
| S1 | Run From Start | `CreateTestCaseRun` | No standardized steps, from raw TestCaseDetail | ~12% |
| S2 | Run From Standard | `CreateTestCaseStandardRun` | Has TestStepComplete already | ~8% |
| S3 | Run Batch | `CreateTestCaseRunBatch` | Batch select by Case or Module | ~30% |
| S4 | Run Lock | LockTestCaseQuery → trigger | IsLockQuery=true, historical locked script | ~25% |
| S5 | Run Part Lock | AutoStepLock=true + locked steps | AI generation + partial locked step injection | ~10% |
| S6 | MonitorRun | `CreateTestCaseMonitorRun` | **OBSOLETE** — API retained, scenario deprecated | N/A |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.

### Phase P1: Critical Fixes (P0)

**Goal**: Eliminate 5 deterministic failure causes: RunGuid chaos, S3 missing uniqueness, RunBatchGuid scope leak, and running-case guard.

**Priority**: P0 Critical — affects S1/S2/S3/S4/S5, highest-frequency scenarios

**FPs Resolved**: FP-02, FP-04, FP-07, FP-09, FP-19, FP-20, **FP-21 (NEW running guard)**

#### Fix 1: RunGuid Unification + IsRunFromStart Flag

| File | Change |
|------|--------|
| `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/TestCaseHistoryEntity.cs` | ADD `bool IsRunFromStart` field |
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` L2387 | REPLACE `RunGuid = RUN_FROM_START_SIGNAL` → `IsRunFromStart = true` |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` L38 | ADD `IsRunFromStart` property to `EnqueueTestCaseRequest` |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` L260-263 | SET `runHistoryEntity.IsRunFromStart = request.IsRunFromStart` |
| `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` L229 | REPLACE `RunGuid == RUN_FROM_START_SIGNAL` → `IsRunFromStart` |
| `YiSha.Business/YiSha.Service/AIMCPPlaywright/StepClassificationHelper.cs` L13 | KEEP `RUN_FROM_START_SIGNAL`, mark `[Obsolete]` for backward compat |

**Verification**:
- [ ] S1: `IsRunFromStart=true` in RunHistory, standardization triggers correctly
- [ ] S2: `IsRunFromStart=false`, RunGuid set after SaveForm, no `"-1"` magic value
- [ ] S5: RunGuid consistent across trace records

**Rollback**: Remove `IsRunFromStart` field, restore `RunGuid = "-1"` check in Job

#### Fix 2: S3 Batch Out-Variable Uniqueness Check

| File | Change |
|------|--------|
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` L1962 | INSERT `ValidateSuiteOutVariableUniquenessAsync` call before `SaveVariableContractsBatchAsync` |

**Verification**:
- [ ] S3 with duplicate Out variable names → blocked with `Tag=0` + error message
- [ ] S3 with unique Out variables → proceeds normally

**Rollback**: Remove validation call, restore direct `SaveVariableContractsBatchAsync`

#### Fix 3: screenName Format (Q1 Confirmed — No Code Change)

**Decision**: Q1 confirmed all Dify workflows use string format (`"Single"` / `"Batch"`). Dify team already fixed `RunLockedTestCase` workflow. **No code change required.**

#### Fix 4: PreExec RunBatchGuid Scoping

| File | Change |
|------|--------|
| `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/TestCaseHistoryEntity.cs` | ADD `string RunBatchGuid` field |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` L38 | ADD `RunBatchGuid` property to `EnqueueTestCaseRequest` |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` L260-263 | SAVE `RunBatchGuid` to entity |
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` L2283, L1918 | PASS `runBatchGuid` in S1 and S3 enqueue requests |
| `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` L740, L851 | FILTER in/out variables by `LastRunBatchGuid == RunBatchGuid` |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs` L114 | FILTER lock variables by `LastRunBatchGuid == RunBatchGuid` |

**Verification**:
- [ ] Concurrent S3+S1: Case B from batch reads Case A's variable with correct `RunBatchGuid` (not overwritten by S1)
- [ ] Solo S1: variable resolution works normally (no regression)
- [ ] S4 LockRoute: variable filter matches current run's batch

**Rollback**: Remove RunBatchGuid field, restore unfiltered Where clause

#### Fix 5: Running Case Guard (NEW)

| File | Change |
|------|--------|
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` | ADD active-run query before enqueue: if case is running → return `Tag=0` + DebugInfo |

**Verification**:
- [ ] Click "run" on a running case → `Tag=0`, `DebugInfo`="当前case正在运行，请稍后再试"
- [ ] Click "run" on a finished case → proceeds normally
- [ ] S6 Monitor: no regression (API retained, scenario deprecated)

**Rollback**: Remove guard check, restore direct enqueue

---

### Phase P2: Lock Hardening & Systemic Robustness (P1)

**Goal**: Fail-fast for Lock/PartLock paths, block silent standardization failures, normalize Base64 encoding.

**Priority**: P1 High — affects S3/S4/S5, lower-frequency but no alternative path

**Dependencies**: Fix 4 (Lock validate) depends on P1 Fix 1 (RunGuid)

**FPs Resolved**: FP-08, FP-10, FP-11, FP-12

#### Fix 4(P2): Lock Route Variable Validation

| File | Change |
|------|--------|
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs` | ADD `ValidateReplacedVariablesAsync` method |
| `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` L701-720 | INSERT validation call after `ReplaceVariablesInLockScriptsAsync` |

**Verification**:
- [ ] S4 with valid locked variables → validation passes → Dify submission proceeds
- [ ] S4 with unresolved placeholders → validation fails → `PostResult` error, marked Failed before Dify
- [ ] S4 validation exception → gracefully returns `IsValid=false` with exception message

**Rollback**: Remove validation block, restore direct Dify submission

#### Fix 5(P2): Standardization Failure Propagation

| File | Change |
|------|--------|
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` L2061-2082 | MODIFY `StandardizeIfNeededAsync` return type: `void` → `bool` |
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` L1954-1956 | INSERT failure check + early `Tag=0` return |
| `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` L528-536 | ADD backup null/empty check + log |

**Verification**:
- [ ] S3 with one case failing standardization → entire batch returns `Tag=0`
- [ ] S3 with all cases standardized → proceeds normally
- [ ] S1 standardization failure with empty backup → logs error, no silent continue
- [ ] S1 standardization failure with valid backup → backup restored successfully

**Rollback**: Revert `StandardizeIfNeededAsync` to `void`, remove failure check

#### Fix 6(P2): lockedStepScript Base64 Normalization (Q2 Confirmed)

| File | Change |
|------|--------|
| `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` L1170-1178 | INSERT `SecurityHelper.IsBase64String` check + encoding before `step["lockedStepScript"]` assignment |

**Verification**:
- [ ] S5 with plaintext TestScript → normalized to base64 before injection
- [ ] S5 with already-base64 TestScript → unchanged (no double-encoding)
- [ ] S2 (no locked steps) → `PopulateLockedStepScriptsAsync` not called (no regression)

**Rollback**: Remove base64 normalization block, restore direct assignment

---

### Phase P3: Architecture Debt Reduction (P2)

**Goal**: Address remaining low-risk architecture debt. All items are independently scoped and non-blocking.

**Priority**: P2 Medium — no deterministic failures, only improvement/optimization

**FPs Resolved**: FP-01, FP-03, FP-05, FP-15, FP-17

| Item | Source | Description | Action |
|------|--------|-------------|--------|
| P3.1 | Q4 (FP-01) | Priority=1000 semantics inconsistent (S1=1000, S3=0) | Align Priority across all scenarios or document rationale |
| P3.2 | Q5 | S1 double standardization (Controller + Job) wastes ~15-30s | Analyze if Controller-layer standardization can be removed for S1 |
| P3.3 | Q7 | CleanCurrentRunning semantics ambiguous (S3 lacks it) | Clarify and apply consistently |
| P3.4 | FP-03 | Topology sort failure fallback silently uses original order | Add warning/block when dependency sort fails |
| P3.5 | FP-15 | 30s Dify timeout hardcoded, insufficient for complex cases | Make timeout configurable per scenario |
| P3.6 | FP-17 | Batch EnvironmentId shared by all cases, may mismatch per-case env | Validate per-case environment compatibility |
| P3.7 | NEW | S3+S3 concurrent on same Case not guarded | Extend Running Guard to check cross-batch concurrent runs |

---

## 4. Execution Order & Dependencies

```
Phase P1 ──────────────→ Phase P2 ──────────────→ Phase P3
  │                        │                        │
  ├─ Fix 1 (RunGuid) ──→ depends ──→ Fix 4(P2)     │
  │                        │                        │
  ├─ Fix 2 (S3 check)     ├─ Fix 5(P2)             All P3 items
  │  (independent)         │  (independent)          are independent
  │                        │                        and can be parallel
  ├─ Fix 3 (screenName)   └─ Fix 6(P2)
  │  (no-op)                (independent)
  │
  ├─ Fix 4 (RunBatchGuid)
  │  (depends on Fix 1 — shares entity file)
  │
  └─ Fix 5 (Running guard)
     (independent)
```

- **P2 Fix 4 → depends on P1 Fix 1**: Lock validation uses RunGuid for traceability
- **P1 Fix 4 → depends on P1 Fix 1**: shares `TestCaseHistoryEntity.cs` changes
- **P1 Fix 5, P2 Fix 5, P2 Fix 6**: fully independent, can be parallel
- **P3 all items**: fully independent, can be parallel

---

## 5. Risk Matrix

| Phase | Files Changed | Code Lines | Rollback Complexity | Regression Risk | Fault Coverage |
|-------|:---:|:---:|:---:|:---:|:---:|
| P1 | 6 | ~110 | 🟡 Medium | 🟢 Low | **92%** of posterior probability |
| P2 | 3 | ~55 | 🟡 Medium | 🟡 Medium | **40%** incremental |
| P3 | N/A (TBD) | N/A (TBD) | 🟢 Simple | 🟢 Low | **~15%** residual risk |

| Phase | Risk | Mitigation | Rollback |
|-------|------|------------|----------|
| P1 Fix 1 | 🟡 RunGuid migration | `[Obsolete]` on old constant, database default `IsRunFromStart=false` | Remove field, restore `"-1"` check |
| P1 Fix 4 | 🟡 DB field + concurrency semantics | RunBatchGuid filter is additive (narrows scope), no existing data affected | Remove filter Where clause |
| P1 Fix 5 | 🟢 Additive guard check | Only blocks if active run found; no-op for empty results | Remove guard check |
| P2 Fix 4 | 🟡 Validation false positives | Validation only checks obvious issues (unresolved placeholders); logs as Info | Remove validation block |
| P2 Fix 5 | 🟡 Changes method signature | All callers in same Controller method; 1 call site affected | Revert to void |
| P2 Fix 6 | 🟢 Idempotent base64 check | `IsBase64String` already proven in existing code | Remove normalization |

**RunFromStart Impact for P1**: ✅ None — `IsRunFromStart` replaces magic value but behavior is identical.

**RunFromStart Impact for P2**: ⚠️ Fix 5 modifies S1 backup restore logic — empty backup detection added. No regression risk.

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] S1 RunFromStart: `IsRunFromStart=true` in RunHistory, standardization triggers correctly
- [ ] S2 RunFromStandard: `RunGuid` set after SaveForm, no `"-1"` magic value
- [ ] S3 RunBatch: `ValidateSuiteOutVariableUniquenessAsync` called, duplicate Out blocked
- [ ] S4 RunLock: `screenName` passed as string to Dify (Q1 confirmed, no change)
- [ ] S5 PartLock: `RunGuid` consistent across trace records
- [ ] Concurrent S3+S1: Case B from batch reads Case A's variable with correct `RunBatchGuid`
- [ ] Running guard: Click "run" on running case → `Tag=0`, `DebugInfo`=issue
- [ ] S6 Monitor: no regression (API retained, scenario deprecated)

### Phase P2 Verification
- [ ] S4 RunLock: variable mismatch → fail-fast before Dify call
- [ ] S5 PartLock: `lockedStepScript` format consistent (base64)
- [ ] S3 RunBatch: standardization failure → execution blocked (not silent continue)
- [ ] S1: empty backup → logs error, no silent null TestStepComplete

### Phase P3 Verification (Future)
- [ ] Priority aligned or documented across all scenarios
- [ ] S1 single standardization (no redundant Dify call)
- [ ] CleanCurrentRunning applied consistently
- [ ] Topology sort failure generates warning
- [ ] Timeout configurable per scenario
- [ ] Cross-batch concurrent run guarded

---

## 7. Files Changed Summary

### Modified

| File | P1 | P2 | Change Type |
|------|:--:|:--:|-------------|
| `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/TestCaseHistoryEntity.cs` | ✅ | — | Add `IsRunFromStart`, `RunBatchGuid` fields |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` | ✅ | — | Forward `IsRunFromStart`+`RunBatchGuid`; running guard check |
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` | ✅ | ✅ | P1: S1/S3 set fields+unique check; P2: std failure check |
| `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` | ✅ | ✅ | P1: screenName+RunBatchGuid+running guard; P2: Lock validate+lockedStepScript+std backup |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs` | ✅ | ✅ | P1: RunBatchGuid filter; P2: `ValidateReplacedVariablesAsync` |
| `YiSha.Business/YiSha.Service/AIMCPPlaywright/StepClassificationHelper.cs` | ✅ | — | Mark `RUN_FROM_START_SIGNAL` `[Obsolete]` |

### Deleted
(None — all changes are additive or replacement, no file deletion)

### Created

| File | Phase | Purpose |
|------|-------|---------|
| `.trae/specs/six-scenario-failure-remediation/spec.md` | — | This document |
| `.trae/specs/six-scenario-failure-remediation/tasks.md` | — | Actionable task list |
| `.trae/specs/six-scenario-failure-remediation/checklist.md` | — | Verification checklist |

---

## 8. Reference Documents

| Document | Path | Purpose |
|----------|------|---------|
| Master Fix Spec | [MCPPlaywright-Master-Fix-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Master-Fix-Spec.md) | Original consolidated spec |
| Phase 1 Spec | [MCPPlaywright-Phase1-CriticalFixes-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Phase1-CriticalFixes-Spec.md) | Detailed Phase 1 code changes |
| Phase 2 Spec | [MCPPlaywright-Phase2-Robustness-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Phase2-Robustness-Spec.md) | Detailed Phase 2 code changes |
| Failure Analysis | [MCPPlaywright-Six-Scenarios-Failure-Analysis.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Six-Scenarios-Failure-Analysis.md) | Bayesian FP analysis with scenario matrix |
| Clarification Q&A | [MCPPlaywright-Clarification-Questions.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Clarification-Questions.md) | 11 decision points with confirmed/outstanding items |
| Stakeholder Review | [MCPPlaywright-Stakeholder-Review.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Stakeholder-Review.md) | 7-role review with Bayesian posterior update |
| Bayesian Guide | [MCPPlaywright-Bayesian-Analysis-Guide.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Bayesian-Analysis-Guide.md) | Methodology doc for BA Agent training |

---

*End of Document — Status: Approved*