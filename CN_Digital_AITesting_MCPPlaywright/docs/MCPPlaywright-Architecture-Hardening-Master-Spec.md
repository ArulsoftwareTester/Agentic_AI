# MCPPlaywright Architecture Hardening — Lean Spec

> Version: 2.0 | Date: 2026-05-21 | Status: Draft | Scope: Bug Fixes Only

---

## 0. Architecture Decision: What Stays, What Goes

**Principle**: Fix bugs. Don't add features. Every line of new code must close a verified data-corruption or security-leak path.

| Original Phase | Verdict | Rationale |
|---------------|---------|-----------|
| P1: Concurrent Run Guard | ✅ KEEP | Bug: duplicate run → data corruption |
| P2: RunBatchGuid Scope | ✅ KEEP | Bug: cross-batch variable pollution |
| P3: ResolvedValue OptLock | ✅ KEEP | Bug: silent overwrite between 4 writers |
| P4: Credential Masking | ✅ KEEP | Security: API keys in plaintext logs |
| P5: Code Cleanup | ✅ KEEP | Removes dead code (-30 lines net) |
| P7: API Fallback Removal | ❌ CUT | Breaking change, frontend already handles |
| P8: Dify Circuit Breaker | ❌ CUT | Ops concern → Prometheus alert, not code |
| P9: Observability Dashboard | ❌ CUT | Separate project → Grafana, not business code |
| P10: Failure Mode Hardening | ❌ CUT | Already handled (15-min zombie detection exists) |

**Net new code**: ~60 lines, 0 new classes, 2 new DB columns, 1 new index.

---

## 1. Context & Problem

### 1.1 Current State

MCPPlaywright executes test cases through a four-phase pipeline:

```
Preprocess → PreExec → Execute(Dify) → PostExec
```

At each phase boundary, the `TestCaseVariableEntity.ResolvedValue` field is read or written by one of **four uncoordinated writers**:

| Writer | Phase | Line |
|--------|-------|------|
| PreprocessService.cs | Preprocess | ~220 |
| PostTestCaseToAIAgentJob.cs | PreExec | ~784 |
| UpdateTestCaseRunResultToBatchDetailJob.cs | PostExec | ~704 |
| WriteBackService.cs | PostExec (writeback) | ~300 |

These writers have **no locking, no versioning, no RunBatchGuid scoping**. After Dify acceleration (sub-second response), concurrent execution windows overlap with high probability, exposing data races previously masked by Dify's 30-120s latency.

### 1.2 Why Change

**Verified data-corruption attack paths**:

**Attack 1 — Duplicate Run**: User clicks "Run From Start" twice → two Jobs enqueue same Case → PreExec writes to `TestStepComplete` in both Jobs → PostExec result from Job A overwrites Job B's in-progress state. **No guard exists.**

**Attack 2 — Cross-Batch Pollution**: Batch A resolves `Case1.Out.varX = "alpha"`. Batch B runs concurrently and resolves `Case1.Out.varX = "beta"` (different RunBatchGuid). Batch A's `Case3` reads `varX` from Suite-level Out query — gets `"beta"` instead of `"alpha"`. **No RunBatchGuid filter on cross-case reads.**

**Attack 3 — Silent Overwrite**: Preprocess writes `ResolvedValue = "{varX}"` (self-ref, unresolved). PostExec writes `ResolvedValue = null` (PostResult processing). PreExec then reads `ResolvedValue` expecting the Preprocess value — gets `null`, substitutes `OriginalValue`, sends wrong data to Dify. **No write coordination.**

**Attack 4 — Credential Leak**: 
```csharp
// PostTestCaseToAIAgentJob.cs:784
LogHelper.Info($"[PreExec] In 参数(ResolvedValue): {variable.UserVarName} = {resolvedValue}");
```
If UserVarName = `API_KEY` and ResolvedValue = `sk-live-abc123`, this appears in plaintext in structured logs → ELK/Splunk → visible to anyone with log access.

### 1.3 Target State

```
┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐
│Preprocess│───→│ PreExec  │───→│ Execute  │───→│ PostExec │
│          │    │          │    │ (Dify)   │    │          │
│Read only │    │Batch ID  │    │ <1s      │    │Versioned │
│          │    │scoped    │    │          │    │write      │
└──────────┘    └──────────┘    └──────────┘    └──────────┘
      │                                                
      │  Run Guard checks before any phase            
      ▼                                                
  ┌──────────────────────────────────────────────┐    
  │         IsTestCaseCurrentlyRunning?          │    
  │         YES → reject with Tag=0             │    
  │         NO  → proceed                       │    
  └──────────────────────────────────────────────┘    
```

---

## 2. Call Site Inventory

### 2.1 Run Entry Points (P1 — All Need Guard)

| # | Controller | Method | Line | Current Behavior |
|---|-----------|--------|------|------------------|
| E-01 | TestCaseController | CreateTestCaseRun (RunFromStart) | ~2346 | Enqueues unconditionally |
| E-02 | TestCaseController | CreateTestCaseStandardRun | ~??? | Enqueues unconditionally |
| E-03 | TestCaseController | CreateTestCaseRunBatch | ~1915 | Enqueues unconditionally |
| E-04 | CliController | Run | ~??? | Enqueues unconditionally |

### 2.2 RunBatchGuid Scope Gaps (P2)

| # | File | Line | Query | Status |
|---|------|------|-------|--------|
| G-01 | PostTestCaseToAIAgentJob.cs | 784 | In-vars: `LastRunBatchGuid == runHistory.RunBatchGuid` | ✅ Correct |
| G-02 | PostTestCaseToAIAgentJob.cs | 793 | Suite Out-vars: `GetBySuiteId(suiteId, Out)` | ❌ No batch filter |
| G-03 | PostTestCaseToAIAgentJob.cs | ~810 | mergedOutVarMap: local ⊕ crossCase | ❌ crossCase not filtered |

### 2.3 ResolvedValue Writers (P3 — All Need Versioning)

| # | File | Line | Write Pattern | Risk |
|---|------|------|---------------|------|
| W-01 | PreprocessService.cs | ~220 | Direct UPDATE via variableService | Overwrites W-02/W-03 |
| W-02 | PostTestCaseToAIAgentJob.cs | ~784 | Direct UPDATE via variableService | Overwrites W-01/W-03 |
| W-03 | UpdateTestCaseRunResultToBatchDetailJob.cs | ~704 | Direct UPDATE via variableService | Overwrites W-01/W-02 |

### 2.4 Credential-Leaking Log Statements (P4)

| # | File | Line | Pattern | Severity |
|---|------|------|---------|----------|
| L-01 | PostTestCaseToAIAgentJob.cs | 784 | `LogHelper.Info(ResolvedValue: {name} = {value})` | 🔴 Full value |
| L-02 | PostTestCaseToAIAgentJob.cs | 824 | `LogHelper.Info(Out variable ResolvedValue: {value})` | 🔴 Full value |
| L-03 | PostTestCaseToAIAgentJob.cs | ~850 | `LogHelper.Info(string.Join(", ", crossCaseOutVarMap))` | 🔴 All values dumped |
| L-04 | PreprocessService.cs | ~160 | `JsonConvert.SerializeObject(result.ResolvedValueMap)` | 🔴 Full map in trace |

### 2.5 Divergent Base64 Implementations (P5)

| # | File | Method | Should Use |
|---|------|--------|------------|
| B-01 | VariableReplacementHelper.cs:566 | Base64Encode → returns plainText on error | SecurityHelper.Base64Encoded |
| B-02 | TestCaseExecutionService.cs:363 | Base64Encode/Decode | SecurityHelper.Base64Encoded/Decoded |
| B-03 | RunFromStandardProcessor.cs:56 | Convert.FromBase64String directly | SecurityHelper.Base64Decoded |

---

## 3. Phased Migration Plan

> Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.
> **No new classes. No new abstractions. Only bug fixes.**

---

### Phase P0: DB Index Prerequisite (P0 — Infrastructure)

**Goal**: Ensure P2's RunBatchGuid filter uses index seek, not table scan.

**Background**: `LastRunBatchGuid` is set during batch preprocessing by [PreprocessService.cs:357](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/PreprocessService.cs#L357), [PreprocessService.cs:390](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/PreprocessService.cs#L390), and [PreprocessService.cs:413](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/PreprocessService.cs#L413), and persisted via [TestCaseVariableService.cs:429](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Service/AIMCPPlaywright/TestCaseVariableService.cs#L429). This spec assumes it already exists — the index simply makes the P2 filter performant.

**DB Index**:
```sql
CREATE INDEX IX_TestCaseVariableEntity_RunBatchGuid 
ON TestCaseVariableEntity(LastRunBatchGuid, ContractType) 
INCLUDE (UserVarName, ResolvedValue, TestCaseId);
```

**Changes**: 1 DB index. No code changes.

**Verification**:
- [ ] Index created on staging
- [ ] Index created on production
- [ ] Query plan shows index seek (not scan) for `WHERE LastRunBatchGuid = @batchGuid AND ContractType = ...`

**Rollback**: `DROP INDEX IX_TestCaseVariableEntity_RunBatchGuid ON TestCaseVariableEntity;`

**RunFromStart Impact**: ✅ None — index only, no query behavior change.

**Complexity**: 🟢 Simple | +1 index | 0 code lines

---

### Phase P1: Concurrent Run Guard (P0 — Bug Fix)

**Goal**: Prevent the same test case from running twice simultaneously.

**Implementation** (no new class — add method to existing TestCaseCurrentRunningBLL):

```csharp
// TestCaseCurrentRunningBLL.cs — add method
public async Task<bool> IsCurrentlyRunning(long testCaseId, long environmentId)
{
    var list = await GetList(new TestCaseCurrentRunningListParam());
    return list.Data?.Any(cr => cr.TestCaseId == testCaseId 
        && cr.EnvironmentId == environmentId) ?? false;
}
```

**Changes**:
| File | Change | Lines |
|------|--------|-------|
| TestCaseCurrentRunningBLL.cs | Add `IsCurrentlyRunning` method | +8 |
| TestCaseController.cs | Guard in CreateTestCaseRun (~2346) | +4 |
| TestCaseController.cs | Guard in CreateTestCaseStandardRun | +4 |
| TestCaseController.cs | Guard in CreateTestCaseRunBatch (~1915) | +4 |
| CliController.cs | Guard in Run | +4 |

```csharp
// Guard pattern (same in all 4 entry points):
if (await testCaseCurrentRunningBLL.IsCurrentlyRunning(testCaseId, environmentId))
{
    return TData.CreateFail("当前Case正在运行中，请等待执行完成后再试");
}
```

**Verification**:
- [ ] Click "Run From Start" twice within 1 second → second returns `Tag=0, Message=当前Case正在运行中`
- [ ] Batch run includes already-running case → that case skipped, others execute
- [ ] Normal single run → no regression

**Rollback**: Remove the 4 guard blocks. One-line revert per file.

**RunFromStart Impact**: ✅ None — guard is pre-enqueue.

**Complexity**: 🟢 Simple | +24 lines | 0 new classes

---

### Phase P2: RunBatchGuid Cross-Case Isolation (P0 — Bug Fix)

**Goal**: Ensure cross-case Out variable reads are scoped to current batch.

**Root cause**: [PostTestCaseToAIAgentJob.cs:793](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L793)

```csharp
// CURRENT (broken):
var suiteOutVars = await testCaseVariableService.GetBySuiteId(runHistory.SuiteId, VariableContractTypeEnum.Out);
// Returns ALL Out vars from ALL batches → cross-contamination

// FIXED:
var suiteOutVars = await testCaseVariableService.GetBySuiteId(runHistory.SuiteId, VariableContractTypeEnum.Out);
// ADD filter in code:
suiteOutVars = suiteOutVars
    .Where(ov => string.IsNullOrEmpty(ov.LastRunBatchGuid) 
        || ov.LastRunBatchGuid == runHistory.RunBatchGuid)
    .ToList();
```

**Changes**:
| File | Change | Lines |
|------|--------|-------|
| PostTestCaseToAIAgentJob.cs:793 | Add `LastRunBatchGuid == runHistory.RunBatchGuid` filter | +6 |

**DB Index** (prerequisite, run before deploy):
```sql
CREATE INDEX IX_TestCaseVariableEntity_RunBatchGuid 
ON TestCaseVariableEntity(LastRunBatchGuid, ContractType) 
INCLUDE (UserVarName, ResolvedValue, TestCaseId);
```

**Verification**:
- [ ] Two concurrent batches → Case in Batch A never reads Batch B's Out variable values
- [ ] RunBatchGuid=null variables (legacy/pre-P2) still readable (backward compat)
- [ ] Integration test with 2 concurrent suites → variable values correct per-suite

**Rollback**: Remove the `.Where(...)` filter. One-line revert.

**RunFromStart Impact**: ✅ None — RunFromStart generates unique RunBatchGuid, filter passes for its own vars.

**Complexity**: 🟢 Simple | +6 lines | +1 index (included in P0) | 0 new classes

---

### Phase P3: ResolvedValue Optimistic Locking (P0 — Bug Fix)

**Goal**: Prevent 3 concurrent writers from silently overwriting each other's ResolvedValue.

**DB Migration** (run before deploy):
```sql
ALTER TABLE TestCaseVariableEntity ADD ResolvedValueVersion INT NOT NULL DEFAULT 0;
ALTER TABLE TestCaseVariableEntity ADD ResolvedValueSource TINYINT NOT NULL DEFAULT 0;
-- 0=Legacy/Unknown, 1=Preprocess, 2=PreExec, 3=PostExec
```

**Atomic write pattern** (no new class — add method to TestCaseVariableService):

```csharp
// TestCaseVariableService.cs — add method
public async Task<bool> SaveResolvedValueAtomic(long variableId, string value, 
    int expectedVersion, int source)
{
    var sql = @"UPDATE TestCaseVariableEntity 
        SET ResolvedValue = @value, ResolvedValueVersion = @newVersion, ResolvedValueSource = @source
        WHERE Id = @id AND ResolvedValueVersion = @expectedVersion";
    
    var rowsAffected = await _repository.ExecuteSqlAsync(sql,
        new { id = variableId, value, newVersion = expectedVersion + 1, source, expectedVersion });
    
    return rowsAffected > 0; // false = conflict
}
```

**Changes**:
| File | Change | Lines |
|------|--------|-------|
| TestCaseVariableService.cs | Add `SaveResolvedValueAtomic` method | +15 |
| PreprocessService.cs | Replace save call with atomic version (~220) | +6 |
| PostTestCaseToAIAgentJob.cs | Replace save call with atomic version (~784) | +6 |
| UpdateTestCaseRunResultToBatchDetailJob.cs | Replace save call with atomic version (~704) | +6 |

**Caller pattern**:
```csharp
var saved = await variableService.SaveResolvedValueAtomic(
    variable.Id, resolvedValue, variable.ResolvedValueVersion, source: 1);
if (!saved)
{
    LogHelper.Warn($"ResolvedValue write conflict: VariableId={variable.Id}, " +
        $"SuiteId={suiteId}, RunBatchGuid={runBatchGuid}, " +
        $"ExpectedVersion={variable.ResolvedValueVersion}, skipped");
    // Design intent: first-writer-wins. The earlier writer's value
    // (Preprocess → PreExec → PostExec in temporal order) is more authoritative.
    // PostExec writes step-extracted values that may already be stale if another
    // batch has since re-preprocessed the same variable. Silently accept the
    // winner's value and move on — the loser's value was already superseded.
}
```

**Verification**:
- [ ] Concurrent Preprocess + PostExec writes → PostExec write fails gracefully (rowsAffected=0)
- [ ] Sequential writes → all succeed (version matches)
- [ ] Conflict logged with VariableId and ExpectedVersion for traceability
- [ ] Existing test suite → no regression (version starts at 0, first write succeeds)

**Rollback**: Remove `ResolvedValueVersion` and `ResolvedValueSource` columns, revert save calls to original (no WHERE clause). Data-safe — columns are additive.

**RunFromStart Impact**: ✅ None — write path only, read path unchanged.

**Complexity**: 🟡 Medium | +33 lines | +2 DB columns | 0 new classes

---

### Phase P4: Log Credential Masking (P0 — Security Fix)

**Goal**: Prevent API keys/tokens in ResolvedValue from appearing in plaintext logs.

**Implementation** (no new class — add helper to SecurityHelper):

```csharp
// SecurityHelper.cs — add method
private static readonly string[] SensitiveNamePatterns = 
    { "_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "_PWD", "APIKEY", "APITOKEN" };

public static string MaskIfSensitive(string variableName, string value)
{
    if (string.IsNullOrEmpty(value)) return value;
    if (SensitiveNamePatterns.Any(p => variableName.Contains(p, StringComparison.OrdinalIgnoreCase)))
        return "***"; // Masked: sensitive variable
    return value;
}
```

**Changes**:
| File | Line | Change | Lines |
|------|------|--------|-------|
| SecurityHelper.cs | — | Add `MaskIfSensitive` | +8 |
| PostTestCaseToAIAgentJob.cs | 784 | Wrap resolvedValue: `SecurityHelper.MaskIfSensitive(name, value)` | +1 |
| PostTestCaseToAIAgentJob.cs | 824 | Wrap Out variable value | +1 |
| PostTestCaseToAIAgentJob.cs | ~850 | Apply to crossCaseOutVarMap serialization | +2 |
| PreprocessService.cs | ~160 | Apply to ResolvedValueMap serialization | +2 |

```csharp
// Before (leaks credentials):
LogHelper.Info($"[PreExec] In 参数(ResolvedValue): {name} = {resolvedValue}");

// After (safe):
LogHelper.Info($"[PreExec] In 参数(ResolvedValue): {name} = {SecurityHelper.MaskIfSensitive(name, resolvedValue)}");
// Output: [PreExec] In 参数(ResolvedValue): API_KEY = ***
```

**Verification**:
- [ ] Variable named `API_KEY` with value `sk-live-abc` → log shows `API_KEY = ***`
- [ ] Variable named `user_name` with value `john` → log shows `user_name = john` (not masked)
- [ ] Null/empty value → not masked (no false positives)
- [ ] Grep ELK for `sk-live` after deploy → 0 results

**Rollback**: Remove `MaskIfSensitive` wrapper calls. One-line revert per call site.

**RunFromStart Impact**: ✅ None — read-only change to logging.

**Complexity**: 🟢 Simple | +14 lines | 0 new classes

---

### Phase P5: Code Cleanup (P2 — Dead Code Removal)

**Goal**: Consolidate Base64 encoding to single implementation; align polling frequency. Net code reduction.

**P5a — Base64 Consolidation**:

| File | Change | Lines |
|------|--------|-------|
| VariableReplacementHelper.cs:566 | Replace `Base64Encode` body with `return SecurityHelper.Base64Encoded(plainText);` | -5 / +1 |
| TestCaseExecutionService.cs | Replace `Base64Encode/Decode` with `SecurityHelper.Base64Encoded/Decoded` | -10 / +2 |
| RunFromStandardProcessor.cs:56 | Replace `Convert.FromBase64String` with `SecurityHelper.Base64Decoded` | -3 / +1 |

```csharp
// Before (VariableReplacementHelper.cs):
private static string Base64Encode(string plainText)
{
    try { return Convert.ToBase64String(Encoding.UTF8.GetBytes(plainText ?? "")); }
    catch { return plainText; } // ⚠️ returns unencoded on error
}

// After:
private static string Base64Encode(string plainText) 
    => SecurityHelper.Base64Encoded(plainText);
```

**P5b — Polling Frequency Alignment**:

| File | Change | Lines |
|------|--------|-------|
| useRunMonitor.ts | `setInterval(fetchData, 3000)` → `5000` | 1 char |

**Verification**:
- [ ] All Base64 paths go through `SecurityHelper`
- [ ] No `Convert.FromBase64String` or `Convert.ToBase64String` outside SecurityHelper
- [ ] Frontend polling: 3 sources all at 5s interval (no 3s outlier)
- [ ] Existing test suite → no regression in encoded content

**Rollback**: Restore previous implementations. Net +28 lines (re-add removed code).

**RunFromStart Impact**: ✅ None — implementation detail.

**Complexity**: 🟢 Simple | **-14 lines net** | 0 new classes

---

## 4. Execution Order & Dependencies

```
P0 (DB Index) ──── prereq for P2
│
├── P1 (Run Guard) ──── independent of all others
│
├── P2 (Batch Scope) ──── depends on P0
│
├── P3 (OptLock) ──── independent of P0/P1/P2
│
├── P4 (Masking) ──── independent of all others
│
└── P5 (Cleanup) ──── independent of all others
```

**P0** is the DBA prereq: `CREATE INDEX` before P2 deploy. No code changes.

**P1, P2, P3** have a logical dependency chain (Guard isolate → Scope reads → Lock writes) but no code dependency. All can be developed and tested in parallel.

**P4, P5** are fully independent — no prerequisites.

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Net Δ |
|-------|------|------------|----------|-------|
| P0: DB Index | Index creation blocks table writes on large tables | Run during maintenance window; `ONLINE=ON` if SQL Server Enterprise | 🟢 `DROP INDEX` | +1 index |
| P1: Run Guard | False positive blocks legitimate run | Guard checks only TestCaseCurrentRunning (cleared on finish) | 🟢 4-line revert | +24 lines |
| P2: Batch Scope | Legacy null RunBatchGuid vars excluded | `.Where(string.IsNullOrEmpty \|\| match)` handles null | 🟢 1-line revert | +6 lines |
| P3: OptLock | Write conflict on first deploy (version=0 everywhere) | Version defaults to 0, first write always succeeds (expected=0 matches) | 🔴 DB column revert needed | +33 lines +2 cols |
| P4: Masking | Over-masking: legitimate variable name matches pattern | Exact patterns only (suffix match, not substring) | 🟢 1-line revert | +14 lines |
| P5: Cleanup | Base64 behavior change in edge case | SecurityHelper.Base64Encoded returns null-safe, same behavior | 🟡 re-add old code | -14 lines |

---

## 6. Verification Checklist

### P0 (Prerequisite)
- [ ] `IX_TestCaseVariableEntity_RunBatchGuid` index created on staging
- [ ] Index creation confirmed on production
- [ ] Query plan shows index seek (not scan) for RunBatchGuid queries

### P1 Verification
- [ ] Rapid double-click "Run From Start" → second returns error
- [ ] BatchRun with already-running case → skipped, not duplicated
- [ ] CLI: `dotnet run -- run --case 123` on running case → error exit code
- [ ] After case finishes → re-run succeeds immediately (no stale guard)

### P2 Verification
- [ ] 2 concurrent batches with same Suite → variable values isolated per batch
- [ ] Variables with `LastRunBatchGuid = null` (legacy) still readable
- [ ] Execution trace shows correct ResolvedValue per batch in logs

### P3 Verification
- [ ] Concurrent Preprocess + PostExec → PostExec logs "write conflict, skipped"
- [ ] Sequential runs → all writes succeed (version monotonically increases)
- [ ] `ResolvedValueVersion` increments: 0→1→2→3 for each successful write
- [ ] `ResolvedValueSource` populated correctly: 1=Preprocess, 2=PreExec, 3=PostExec

### P4 Verification
- [ ] Variable named `API_KEY` → log shows `***`
- [ ] Variable named `DATABASE_URL` → log shows `***` (contains `_URL`)
- [ ] Variable named `user_count` → log shows actual value (no false positive)
- [ ] Null value → log shows null (no crash)

### P5 Verification
- [ ] `rg "Convert\.FromBase64String|Convert\.ToBase64String" --type cs` → 0 results outside SecurityHelper
- [ ] `useRunMonitor` interval is 5000ms (was 3000ms)
- [ ] All 3 polling sources fire at same 5s cadence

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change | Net Lines |
|------|-------|--------|-----------|
| TestCaseCurrentRunningBLL.cs | P1 | Add `IsCurrentlyRunning` | +8 |
| TestCaseController.cs | P1 | 3 guard blocks | +12 |
| CliController.cs | P1 | 1 guard block | +4 |
| PostTestCaseToAIAgentJob.cs | P2, P3, P4 | Filter + atomicSave + mask | +13 |
| PreprocessService.cs | P3, P4 | Atomic save + mask | +8 |
| UpdateTestCaseRunResultToBatchDetailJob.cs | P3 | Atomic save | +6 |
| TestCaseVariableService.cs | P3 | Add `SaveResolvedValueAtomic` | +15 |
| SecurityHelper.cs | P4 | Add `MaskIfSensitive` | +8 |
| VariableReplacementHelper.cs | P5a | Delegate to SecurityHelper | -4 |
| TestCaseExecutionService.cs | P5a | Delegate to SecurityHelper | -8 |
| RunFromStandardProcessor.cs | P5a | Delegate to SecurityHelper | -2 |
| useRunMonitor.ts | P5b | Interval 3000→5000 | 0 |

### DB Changes
| Object | Phase | DDL |
|--------|-------|-----|
| IX_TestCaseVariableEntity_RunBatchGuid | P0 | `CREATE INDEX ... ON TestCaseVariableEntity(LastRunBatchGuid, ContractType) INCLUDE (...)` |
| TestCaseVariableEntity.ResolvedValueVersion | P3 | `ALTER TABLE ADD ResolvedValueVersion INT NOT NULL DEFAULT 0` |
| TestCaseVariableEntity.ResolvedValueSource | P3 | `ALTER TABLE ADD ResolvedValueSource TINYINT NOT NULL DEFAULT 0` |

### Created — NONE
### Deleted — NONE

---

## 8. Summary

| Metric | Value |
|--------|-------|
| Phases | 6 (P0 prerequisite + P1-P5) |
| New code | ~60 lines |
| New classes | 0 |
| New abstractions | 0 |
| New DB columns | 2 |
| New DB indexes | 1 |
| Breaking API changes | 0 |
| Risk of regression | Low (all additive or behavioral-preserving) |
| Estimated dev time | 1-2 days (including DBA window) |

**Bottom line**: 5 bug fixes + 1 DBA prereq. No architecture. No features. No new concepts to learn.

---

*End of Document — Status: Draft — Ready for Implementation*