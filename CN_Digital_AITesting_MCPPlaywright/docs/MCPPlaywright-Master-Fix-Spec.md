# MCPPlaywright Master Fix Spec — Six-Scenario Failure Remediation

> Version: 1.0 | Date: 2026-05-20 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

The MCPPlaywright test execution system has 5 active run scenarios (RunFromStart, RunFromStandard, RunBatch, RunLock, RunPartLock) — S6 MonitorRun is obsolete. The scenarios share ~80% of the PreExec pipeline but diverge at key decision points. The divergence logic is scattered across Controller, EnqueueService, and PostTestCaseToAIAgentJob, creating 20 identified failure points as documented in [MCPPlaywright-Six-Scenarios-Failure-Analysis.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Six-Scenarios-Failure-Analysis.md).

### 1.2 Why Change

20 failure points identified. Bayesian posterior analysis shows the following scenario-level failure probabilities (updated after Q1~Q10 confirmations, see [Stakeholder-Review](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Stakeholder-Review.md) for full methodology):

| Scenario | Posterior P(Failure) | Δ from Original | Critical FPs |
|----------|:---:|:---:|------|
| S3 Run Batch | **81%** | +6% ↑ | FP-04 unique check, FP-20 concurrency confirmed, FP-10 silent continue |
| S4 Run Lock | **58%** | -27% ↓ | FP-12 no var fallback (FP-07 resolved by Q1) |
| S1 Run From Start | **36%** | -34% ↓ | FP-11 empty backup fallback (FP-02/FP-09 resolved by Fix 1) |
| S5 Run Part Lock | **28%** | -32% ↓ | FP-08 base64 validation (FP-13 closed by Q11) |
| S2 Run From Standard | **22%** | -28% ↓ | FP-01 Priority semantics (FP-02 resolved by Fix 1) |
| S6 Monitor | N/A | — | **OBSOLETE** — 废弃 |

Root causes converge to 7 core issues (20 → 7 after root-cause clustering):
- **A**: RunGuid 3-stage assignment chaos (FP-02, FP-09, FP-19)
- **B**: S3 batch path missing validation (FP-04)
- **C**: Dify parameter format not route-aware (FP-07) — **Q1 confirmed: screenName always string**
- **D**: PreExec variables not scoped by RunBatchGuid (FP-20, NEW — confirmed concurrency bug)
- **E**: Lock/PartLock path fragile (FP-08, FP-12, ~~FP-13~~ CLOSED — Q11 no conflict)
- **F**: Standardization/variable pipeline tolerance gaps (FP-10, FP-11, ~~FP-14~~ CLOSED — Q10 OutVarsToExtract unnecessary)
- **G**: No running-case guard — duplicate runs silently corrupt state (NEW)

### 1.3 Target State

After all phases complete:
| Scenario | Post-Fix P(Failure) | Δ |
|----------|:---:|:---:|
| S3 Run Batch | **~30%** | -51% (remaining: FP-03 topology, FP-17 env mismatch) |
| S4 Run Lock | **~25%** | -33% |
| S1 Run From Start | **~12%** | -24% |
| S5 Run Part Lock | **~10%** | -18% |
| S2 Run From Standard | **~8%** | -14% |

---

## 2. Phase Overview

| Phase | Spec Document | Priority | FPs Resolved | Status |
|-------|--------------|----------|-------------|--------|
| P1 | [Phase1-CriticalFixes](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Phase1-CriticalFixes-Spec.md) | P0 Critical | FP-02, FP-04, FP-07, FP-09, FP-19, FP-20, **FP-21 (NEW)** | Draft |
| P2 | [Phase2-Robustness](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Phase2-Robustness-Spec.md) | P1 High | FP-08, FP-10, FP-11, FP-12 | Draft |

---

## 3. Cross-Phase Dependencies

```
Phase P1 ────────────→ Phase P2
  │                      │
  ├─ Fix 1: RunGuid      ├─ Fix 4: Lock validation
  │  unification          │  (needs P1 RunGuid)
  │                       │
  ├─ Fix 2: S3 Out check  ├─ Fix 5: Std failure propagation
  │  (independent)        │  (independent)
  │                       │
  ├─ Fix 3: screenName    └─ Fix 6: lockedStepScript
  │  (Q1: always string)     (Q2: confirmed Base64)
  │
  ├─ Fix 4: RunBatchGuid
  │  scoping (Q8 confirmed)
  │
  └─ Fix 5: Running guard
     (independent)
```

- **P2 Fix 4 depends on P1 Fix 1**: Lock variable validation uses RunGuid for traceability
- **P1 Fix 4 depends on P1 Fix 1**: shares entity file changes
- **P1 Fix 5 (new) is fully independent**: no cross-fix dependencies
- **P2 Fixes 5,6 are independent**: no cross-fix dependencies

---

## 4. Overall Risk Matrix

| Phase | Files Changed | Code Lines | Rollback Complexity | Regression Risk | Fault Coverage |
|-------|:---:|:---:|:---:|:---:|:---:|
| P1 | 6 | ~110 | 🟡 Medium | 🟢 Low | **92%** of posterior probability |
| P2 | 3 | ~55 | 🟡 Medium | 🟡 Medium | **40%** (incremental) |

---

## 5. Overall Verification Checklist

### Phase P1 Verification
- [ ] S1 RunFromStart: `IsRunFromStart=true` in RunHistory, standardization triggers correctly
- [ ] S2 RunFromStandard: `RunGuid` set after SaveForm, no `"-1"` magic value
- [ ] S3 RunBatch: `ValidateSuiteOutVariableUniquenessAsync` called, duplicate Out blocked
- [ ] S4 RunLock: `screenName` passed as string to Dify (Q1 confirmed)
- [ ] S5 PartLock: `RunGuid` consistent across trace records
- [ ] **Concurrent S3+S1**: Case B from batch reads Case A's variable with the correct `RunBatchGuid` (not overwritten by S1)
- [ ] **Running guard**: Click "run" on a running case → `Tag=0`, `DebugInfo`="当前case正在运行，请稍后再试"
- [ ] S6 Monitor: no regression (API retained, scenario deprecated)

### Phase P2 Verification
- [ ] S4 RunLock: variable mismatch → fail-fast before Dify call (not 400 error)
- [ ] S5 PartLock: `lockedStepScript` format consistent (base64)
- [ ] S3 RunBatch: standardization failure → execution blocked (not silent continue)

---

## 6. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/TestCaseHistoryEntity.cs` | P1 | Add `IsRunFromStart`, `RunBatchGuid` fields |
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs` | P1+P2 | P1: S1/S3 set `IsRunFromStart`+`RunBatchGuid`+unique check+running guard; P2: std failure |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` | P1 | Forward `IsRunFromStart`+`RunBatchGuid`; remove `RunGuid` forwarding; running guard check |
| `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs` | P1+P2 | P1: screenName string+RunBatchGuid filter+running guard; P2: Lock validate+lockedStepScript base64 |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs` | P1+P2 | P1: RunBatchGuid filter; P2: `ValidateReplacedVariablesAsync` |
| `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs` | P1 | Running guard check: query active runs before enqueue |

### Deleted
(None)

### Created

| File | Phase |
|------|-------|
| `docs/MCPPlaywright-Phase1-CriticalFixes-Spec.md` | P1 |
| `docs/MCPPlaywright-Phase2-Robustness-Spec.md` | P2 |
| `docs/MCPPlaywright-Master-Fix-Spec.md` | — (this file) |

---

*End of Document — Status: Draft*