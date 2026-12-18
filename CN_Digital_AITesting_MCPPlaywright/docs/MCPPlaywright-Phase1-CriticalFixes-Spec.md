# MCPPlaywright Phase 1 — Critical Fixes Spec

> Version: 1.0 | Date: 2026-05-20 | Status: Draft
> Parent: [MCPPlaywright-Master-Fix-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Master-Fix-Spec.md)

---

## 1. Context & Problem

### 1.1 Current State

Four critical issues exist in the current codebase that cause deterministic failures or data corruption:

**Issue A — RunGuid 3-stage assignment chaos (FP-02, FP-09, FP-19)**

The `RunGuid` is set at three different stages with three different logic paths:

```
Stage 1 (Controller):    S1 → RunGuid = "-1"           (L2387)
                         S2 → RunGuid = not set        (L2478-2495)
                         S3 → RunGuid = not set        (L1934+)
                         
Stage 2 (EnqueueService): S1 → forwarded if not empty  (L278-279)
                         in RunHistoryFactory → NO RunGuid set at all (L1-55)
                         
Stage 3 (Job):           ALL → RunGuid = Id.ToString() (L230)
                         NeedsReStandardization = (RunGuid=="-1") (L229)
```

File: [PostTestCaseToAIAgentJob.cs L225-231](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L225-L231)
```csharp
context.NeedsReStandardization = context.RunHistory.RunGuid == StepClassificationHelper.RUN_FROM_START_SIGNAL;
context.RunHistory.RunGuid = context.RunHistory.Id.ToString();
```

The magic value `"-1"` (declared in [StepClassificationHelper.cs L13](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Service/AIMCPPlaywright/StepClassificationHelper.cs#L13)) is the SOLE mechanism to distinguish RunFromStart from other scenarios. If any intermediate logic overwrites or fails to propagate RunGuid, NeedsReStandardization is silently false → TestStepComplete stays null → execution fails.

File: [RunHistoryFactory.cs L1-55](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/RunHistoryFactory.cs#L1-L55)
```csharp
// RunGuid is NEVER set in this factory
return new TestCaseRunHistoryEntity
{
    TestCaseId = entity.Id.Value,
    // ... all other fields ...
    // RunGuid = ???  ← NOT SET
};
```

**Issue B — S3 batch path missing Out-variable uniqueness check (FP-04)**

S1 ([L2278](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L2278)) and S2 ([L2436](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L2436)) both call `ValidateSuiteOutVariableUniquenessAsync` before saving variable contracts. S3 does not.

File: [TestCaseController.cs CreateTestCaseRunBatch L1934-2022](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L1934-L2022)
```csharp
public async Task<TData<RunResultVO>> CreateTestCaseRunBatch(CreateTestCaseRunBatchInput input)
{
    // ... standardization ...
    await SaveVariableContractsBatchAsync(input.VariableContracts, testCases, suiteIdLong);
    // ↑ NO ValidateSuiteOutVariableUniquenessAsync call before this
```

Without this check, if two test cases in a batch define the same Out variable name (e.g., `{result}`), the last writer wins silently in `BatchPreprocessAsync`, causing incorrect variable values for one of the cases.

**Issue C — screenName format not route-aware (FP-07)**

File: [PostTestCaseToAIAgentJob.cs L889-927](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L889-L927)
```csharp
Dictionary<string, string> inputDIC = new Dictionary<string, string>
{
    // ...
    { "screenName", screenNameStr },  // ← ALWAYS string: "Single"/"Batch"
    // ...
};
```

In [PreExec_SubmitWorkflow L964](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L964), this `InputDIC` is sent to Dify as-is. But `RunLockedTestCase` workflow (used by S4 LockRoute) expects `screenName` as a number (`"0"` or `"4"`), not a string enum name. This causes deterministic 400 error: `"screenName in input form must be a valid number"`.

**Issue D — PreExec variables not scoped by RunBatchGuid (FP-20, NEW)**

When PreExec reads variables from `TestCaseVariable` table, it filters only by `LastRunBatchGuid != null` — it does NOT verify that the value belongs to the CURRENT run's preprocessing session. This means concurrent runs on the same Suite can silently consume each other's resolved values.

**Concrete attack path**:

```
T0 ─ S3 Batch Run (Case A + Case B), runBatchGuid = "aaa"
     BatchPreprocessAsync → Case A Out var: ResolvedValue="alpha", LastRunBatchGuid="aaa"

T1 ─ Someone opens Case A, clicks Run From Start (S1), runBatchGuid = "bbb"
     PreprocessAsync → SAME TestCaseVariable row OVERWRITTEN:
       ResolvedValue = "beta"
       LastRunBatchGuid = "bbb"

T2 ─ S3 batch still running, Case B enters PreExec
     Reads Case A's Out var → sees LastRunBatchGuid="bbb", ResolvedValue="beta"
     → Uses "beta" instead of "alpha" ← WRONG VALUE, NO ERROR THROWN

T3 ─ S3 batch completes. Case B ran with silently incorrect data.
```

Both [PostTestCaseToAIAgentJob.cs L740](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L740) and [LockVariableReplacementService.cs L114](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs#L114) suffer from the same lack of scope filtering:

```csharp
// PreExec_ReplaceVariables L740
.Where(v => !string.IsNullOrEmpty(v.LastRunBatchGuid))  // ← any batch, not THIS batch

// LockVariableReplacementService L114  
.Where(v => !string.IsNullOrEmpty(v.LastRunBatchGuid))  // ← same problem
```

The entity `TestCaseRunHistoryEntity` has no `RunBatchGuid` field, so the Job layer has no way to know which preprocessing session it belongs to.

### 1.2 Why Change

| Issue | Impact | Scenarios Affected |
|-------|--------|-------------------|
| A (RunGuid) | RunFromStart silently fails to standardize; RunGuid null causes trace/dedup breakage | S1, S2, S5, S6 |
| B (S3 unique) | Duplicate Out variables silently overwritten in batch runs | S3 |
| C (screenName) | Lock execution deterministically fails with 400 | S4 |
| D (RunBatchGuid) | Concurrent runs silently consume each other's variable values; no error, wrong results | S1+S3 concurrent, S3+S3 concurrent |

### 1.3 Target State

After Phase 1:
- `IsRunFromStart` is an explicit boolean field on `TestCaseRunHistoryEntity`, set by Controller S1 only
- `RunGuid` is set exactly once: in `PostTestCaseToAIAgentJob` to `RunHistory.Id.ToString()`
- S3 calls `ValidateSuiteOutVariableUniquenessAsync` before saving variable contracts
- `screenName` passed to Dify is route-aware: string for AIRoute, number for LockRoute
- `RunBatchGuid` is persisted to `TestCaseRunHistoryEntity` and used to scope PreExec variable reads to the correct preprocessing session

---

## 2. Call Site Inventory

### 2.1 Fix 1: RunGuid Unification + IsRunFromStart Flag

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | `StepClassificationHelper.cs` | L13 | `RUN_FROM_START_SIGNAL = "-1"` | KEEP (for backward compat), mark `[Obsolete]` |
| 2 | `TestCaseHistoryEntity.cs` | ~L60 | `RunGuid` field | ADD `IsRunFromStart` field after |
| 3 | `TestCaseController.cs` | L2387 | `RunGuid = RUN_FROM_START_SIGNAL` | REPLACE with `IsRunFromStart = true` |
| 4 | `TestCaseEnqueueService.cs` | L38-39 | `EnqueueTestCaseRequest` class | ADD `IsRunFromStart` property; KEEP `RunGuid` property (unused) |
| 5 | `TestCaseEnqueueService.cs` | L278-279 | `if (!string.IsNullOrEmpty(request.RunGuid))` | REMOVE block |
| 6 | `TestCaseEnqueueService.cs` | L260-263 | `CreateNewRunHistoryAsync` | ADD `runHistoryEntity.IsRunFromStart = request.IsRunFromStart` |
| 7 | `PostTestCaseToAIAgentJob.cs` | L229 | `context.RunHistory.RunGuid == RUN_FROM_START_SIGNAL` | REPLACE with `context.RunHistory.IsRunFromStart` |
| 8 | `PostTestCaseToAIAgentJob.cs` | L230 | `context.RunHistory.RunGuid = context.RunHistory.Id.ToString()` | KEEP — this is the single RunGuid assignment point |
| 9 | `RunHistoryFactory.cs` | L1-55 | `CreateFromTestCaseEntity` | NO CHANGE — RunGuid remains unset (set only in Job) |

### 2.2 Fix 2: S3 Batch Out-Variable Uniqueness Check

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 10 | `TestCaseController.cs` | L1962 | `SaveVariableContractsBatchAsync(...)` | INSERT `ValidateSuiteOutVariableUniquenessAsync` call before |
| 11 | `TestCaseVariableBLL.cs` | L463 | `ValidateSuiteOutVariableUniquenessAsync` | NO CHANGE — already exists, just call it |

### 2.3 Fix 3: Route-Aware screenName Format

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 12 | `PostTestCaseToAIAgentJob.cs` | L919 | `{ "screenName", screenNameStr }` | REPLACE with route-conditioned value |
| 13 | `PipelineContext.cs` | L37-41 | `RouteType` enum | NO CHANGE — used for route detection |

### 2.4 Fix 4: PreExec RunBatchGuid Scoping

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 14 | `TestCaseHistoryEntity.cs` | ~L63 | Entity fields | ADD `RunBatchGuid` field |
| 15 | `TestCaseEnqueueService.cs` | L38-39 | `EnqueueTestCaseRequest` | ADD `RunBatchGuid` property |
| 16 | `TestCaseEnqueueService.cs` | L260-263 | `CreateNewRunHistoryAsync` | SAVE `RunBatchGuid` to entity |
| 17 | `TestCaseController.cs` | L2283 | S1 `runBatchGuid` | PASS in enqueue request |
| 18 | `TestCaseController.cs` | L1918 | S3 `runBatchGuid` | PASS in enqueue request via `CreateOrUpdateRunHistoryBatchAsync` |
| 19 | `PostTestCaseToAIAgentJob.cs` | L740 | In-variable filter | FILTER by `LastRunBatchGuid == RunBatchGuid` |
| 20 | `PostTestCaseToAIAgentJob.cs` | L851 | Out-variable filter | FILTER by `LastRunBatchGuid == RunBatchGuid` |
| 21 | `LockVariableReplacementService.cs` | L114 | Lock var filter | FILTER by `LastRunBatchGuid == RunBatchGuid` |

---

## 3. Detailed Changes

### 3.1 Fix 1: RunGuid Unification + IsRunFromStart Flag

**Goal**: Eliminate the magic `"-1"` RunGuid value. Use an explicit boolean `IsRunFromStart` to control standardization behavior. Retain single RunGuid assignment point in Job.

#### Change 1.1: TestCaseHistoryEntity.cs — Add IsRunFromStart field

**File**: `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/TestCaseHistoryEntity.cs`

**Location**: After `RunGuid` property (~L63)

**Old**:
```csharp
[MaxLength(50)]
public string RunGuid { get; set; }
```

**New**:
```csharp
[MaxLength(50)]
public string RunGuid { get; set; }
public bool IsRunFromStart { get; set; } = false;
```

#### Change 1.2: TestCaseController.cs — S1 sets IsRunFromStart instead of RunGuid="-1"

**File**: `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs`

**Location**: L2382-2393

**Old**:
```csharp
var result = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
{
    TestCaseId = TestCaseId.ParseToLong(),
    EnvironmentId = environmentId.ParseToLong(),
    ForceExecution = IsMandatoryExecution,
    Priority = 1000,
    RunGuid = StepClassificationHelper.RUN_FROM_START_SIGNAL,
    CleanCurrentRunning = true,
    CleanLockRecords = true,
    TestStepCompleteEncoded = standardizedSteps,
});
```

**New**:
```csharp
var result = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
{
    TestCaseId = TestCaseId.ParseToLong(),
    EnvironmentId = environmentId.ParseToLong(),
    ForceExecution = IsMandatoryExecution,
    Priority = 1000,
    IsRunFromStart = true,
    CleanCurrentRunning = true,
    CleanLockRecords = true,
    TestStepCompleteEncoded = standardizedSteps,
});
```

#### Change 1.3: TestCaseEnqueueService.cs — Request class + forward IsRunFromStart

**File**: `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs`

**Location A**: ~L38 in `EnqueueTestCaseRequest` class — Add `IsRunFromStart` property

**Old**:
```csharp
public string RunGuid { get; set; }
public bool ForceExecution { get; set; }
```

**New**:
```csharp
public string RunGuid { get; set; }
public bool IsRunFromStart { get; set; }
public bool ForceExecution { get; set; }
```

**Location B**: ~L260-263 in `CreateNewRunHistoryAsync` — Set IsRunFromStart on entity

**Old**:
```csharp
if (!string.IsNullOrEmpty(request.RunGuid))
    runHistoryEntity.RunGuid = request.RunGuid;
```

**New**:
```csharp
runHistoryEntity.IsRunFromStart = request.IsRunFromStart;
```

**Location C**: ~L320-340 in `UpdateExistingRunHistoryAsync` — Also propagate IsRunFromStart for completeness

After the existing `TestStepComplete` update logic, add:
```csharp
if (request.IsRunFromStart)
{
    item.IsRunFromStart = true;
}
```
(This ensures that if an existing NoStart record is being reused for RunFromStart, the flag is still set.)

#### Change 1.4: PostTestCaseToAIAgentJob.cs — Use IsRunFromStart flag

**File**: `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs`

**Location**: L225-231

**Old**:
```csharp
context.NeedsReStandardization = context.RunHistory.RunGuid == StepClassificationHelper.RUN_FROM_START_SIGNAL;
context.RunHistory.RunGuid = context.RunHistory.Id.ToString();
```

**New**:
```csharp
context.NeedsReStandardization = context.RunHistory.IsRunFromStart;
context.RunHistory.RunGuid = context.RunHistory.Id.ToString();
```

**Note**: The `RunGuid = Id.ToString()` line is KEPT. This is the single, canonical RunGuid assignment. It runs for every scenario after SaveForm has generated the Snowflake Id. No other file sets RunGuid.

---

### 3.2 Fix 2: S3 Batch Out-Variable Uniqueness Check

**Goal**: Block batch execution if duplicate Out variable names exist across test cases.

#### Change 2.1: TestCaseController.cs — Add validation before variable contract save

**File**: `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs`

**Location**: L1962 — Before `SaveVariableContractsBatchAsync(...)` call

**Old**:
```csharp
await SaveVariableContractsBatchAsync(input.VariableContracts, testCases, suiteIdLong);
```

**New**:
```csharp
var duplicateCheck = await testCaseVariableBLL.ValidateSuiteOutVariableUniquenessAsync(suiteIdLong);
if (duplicateCheck.Tag == 0)
{
    return new TData<RunResultVO> { Tag = 0, Message = duplicateCheck.Message };
}

await SaveVariableContractsBatchAsync(input.VariableContracts, testCases, suiteIdLong);
```

---

### 3.3 Fix 3: screenName Format — Confirmed Always String (Q1)

**Decision**: Q1 已确认所有 Dify 工作流统一使用**字符串**格式（`"Single"` / `"Batch"`）。`RunLockedTestCase` 之前的数字格式错误已由 Dify 团队修正。

**Conclusion**: **No code change required.** 当前代码已正确传递字符串格式。此前为 LockRoute 做的数字转换逻辑如有残留需清理，但本次不引入新改动。

---

### 3.4 Fix 4: PreExec RunBatchGuid Scoping

**Goal**: Prevent concurrent runs from consuming each other's variable values. Each PreExec only reads variables whose `LastRunBatchGuid` matches the current run's `RunBatchGuid`.

#### Change 4.1: TestCaseHistoryEntity.cs — Add RunBatchGuid field

**File**: `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/TestCaseHistoryEntity.cs`

**Location**: After `IsRunFromStart` property

**New**:
```csharp
[MaxLength(50)]
public string RunBatchGuid { get; set; }
```

#### Change 4.2: EnqueueTestCaseRequest — Add RunBatchGuid property

**File**: `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs`

**Location**: In `EnqueueTestCaseRequest` class, after `bool IsRunFromStart { get; set; }`

**New**:
```csharp
public string RunBatchGuid { get; set; }
```

#### Change 4.3: TestCaseEnqueueService.cs — Save RunBatchGuid to entity

**File**: `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs`

**Location**: `CreateNewRunHistoryAsync`, after `runHistoryEntity.IsRunFromStart = request.IsRunFromStart`

**New**:
```csharp
if (!string.IsNullOrEmpty(request.RunBatchGuid))
    runHistoryEntity.RunBatchGuid = request.RunBatchGuid;
```

**Location**: `UpdateExistingRunHistoryAsync`, also propagate `RunBatchGuid`

**New**:
```csharp
if (!string.IsNullOrEmpty(request.RunBatchGuid))
    item.RunBatchGuid = request.RunBatchGuid;
```

#### Change 4.4: TestCaseController.cs — Pass RunBatchGuid in S1 enqueue

**File**: `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs`

**Location**: L2318-2327 — S1's `EnqueueTestCaseAsync` call

**Old**:
```csharp
var result = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
{
    TestCaseId = testCaseIdLong,
    EnvironmentId = environmentIdLong,
    SuiteId = suiteIdLong,
    // ...
    IsRunFromStart = true,
    // ...
});
```

**New** (add `RunBatchGuid = runBatchGuid`):
```csharp
var result = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
{
    TestCaseId = testCaseIdLong,
    EnvironmentId = environmentIdLong,
    SuiteId = suiteIdLong,
    RunBatchGuid = runBatchGuid,
    // ...
    IsRunFromStart = true,
    // ...
});
```

#### Change 4.5: TestCaseController.cs — Pass RunBatchGuid in S3 batch

**File**: `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs`

**Location**: L2125-2136 — `CreateOrUpdateRunHistoryBatchAsync` method

**Signature change**: Add `string runBatchGuid` parameter

**Old**:
```csharp
private async Task CreateOrUpdateRunHistoryBatchAsync(
    List<TestCaseEntity> testCases, Dictionary<long, string> processedTestSteps,
    ScreenNameEnum screenName, long suiteId, long environmentId)
```

**New**:
```csharp
private async Task CreateOrUpdateRunHistoryBatchAsync(
    List<TestCaseEntity> testCases, Dictionary<long, string> processedTestSteps,
    ScreenNameEnum screenName, long suiteId, long environmentId, string runBatchGuid)
```

**In the method body**, add to each `EnqueueTestCaseRequest`:
```csharp
var requests = testCases.Select(item => new EnqueueTestCaseRequest
{
    TestCaseId = item.Id.Value,
    EnvironmentId = environmentId,
    SuiteId = suiteId,
    RunBatchGuid = runBatchGuid,
    // ...
}).ToList();
```

**Call site update** (L2012):
```csharp
await CreateOrUpdateRunHistoryBatchAsync(testCases, processedTestSteps, screenName,
    suiteIdLong, input.EnvironmentId.ParseToLong(), runBatchGuid);
```

#### Change 4.6: PostTestCaseToAIAgentJob.cs — Filter by RunBatchGuid

**File**: `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs`

**Location**: L740 — `inVarsWithResolved` filter

**Old**:
```csharp
var inVarsWithResolved = variables.Where(v => v.ContractType == VariableContractTypeEnum.In
    && !string.IsNullOrEmpty(v.UserVarName)
    && !string.IsNullOrEmpty(v.LastRunBatchGuid)).ToList();
```

**New**:
```csharp
var currentRunBatchGuid = runHistory.RunBatchGuid;
var inVarsWithResolved = variables.Where(v => v.ContractType == VariableContractTypeEnum.In
    && !string.IsNullOrEmpty(v.UserVarName)
    && !string.IsNullOrEmpty(v.LastRunBatchGuid)
    && (string.IsNullOrEmpty(currentRunBatchGuid) || v.LastRunBatchGuid == currentRunBatchGuid))
    .ToList();
```

**Note**: `string.IsNullOrEmpty(currentRunBatchGuid)` is the fallback for S2 (no preprocessing) or legacy records. This ensures backward compatibility.

**Location**: L851 — `outVarsWithUnresolved` filter (same change)

**Old**:
```csharp
&& !string.IsNullOrEmpty(v.LastRunBatchGuid)).ToList();
```

**New**:
```csharp
&& !string.IsNullOrEmpty(v.LastRunBatchGuid)
&& (string.IsNullOrEmpty(currentRunBatchGuid) || v.LastRunBatchGuid == currentRunBatchGuid))
.ToList();
```

#### Change 4.7: LockVariableReplacementService.cs — Filter by RunBatchGuid

**File**: `YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs`

**Location**: `BuildInputVariablesFromResolvedValue` L114 — filter

**Old**:
```csharp
var matchedVariables = variables.Where(v =>
    v.ContractType == VariableContractTypeEnum.In
    && !string.IsNullOrEmpty(v.ResolvedValue)
    && !string.IsNullOrEmpty(v.LastRunBatchGuid)).ToList();
```

**New**:
```csharp
var matchedVariables = variables.Where(v =>
    v.ContractType == VariableContractTypeEnum.In
    && !string.IsNullOrEmpty(v.ResolvedValue)
    && !string.IsNullOrEmpty(v.LastRunBatchGuid)
    && (string.IsNullOrEmpty(runGuid) || v.LastRunBatchGuid == runGuid))
    .ToList();
```

**Note**: `LockVariableReplacementService` doesn't have direct access to `RunBatchGuid`. We use the `runGuid` parameter as a proxy — but actually, `runGuid` is the `RunHistory.RunGuid`, not `RunBatchGuid`. 

**Correction**: We need to add the `RunBatchGuid` parameter to `ReplaceVariablesInLockScriptsAsync`. The call site in `PostTestCaseToAIAgentJob.cs` already has access to `context.RunHistory.RunBatchGuid`.

**LockVariableReplacementService.cs** — Update method signature:
```csharp
public async Task ReplaceVariablesInLockScriptsAsync(
    long testCaseId, long suiteId, string runGuid, string runBatchGuid = null)
```

And in both `BuildInputVariablesFromResolvedValue` and `BuildInputVariablesFromDb`, add the filter:
```csharp
&& (string.IsNullOrEmpty(runBatchGuid) || v.LastRunBatchGuid == runBatchGuid)
```

**PostTestCaseToAIAgentJob.cs** — Update each call site to pass `runBatchGuid`:
```csharp
// LockRoute branch (L702)
await LockVarReplaceService.ReplaceVariablesInLockScriptsAsync(
    runHistory.TestCaseId, runHistory.SuiteId, runHistory.RunGuid, runHistory.RunBatchGuid);

// AIWithLockedRoute branch (L724)
await LockVarReplaceService.ReplaceVariablesInLockScriptsAsync(
    runHistory.TestCaseId, runHistory.SuiteId, runHistory.RunGuid, runHistory.RunBatchGuid);
```

---

## 4. Verification

### Fix 1: RunGuid Unification

- [ ] **S1 RunFromStart**: `IsRunFromStart=true` in `TestCaseRunHistoryEntity` record after enqueue
- [ ] **S1 RunFromStart**: `NeedsReStandardization=true` in Job → standardization executes
- [ ] **S1 RunFromStart**: `RunGuid` = Snowflake Id (long number string, not "-1")
- [ ] **S2 RunFromStandard**: `IsRunFromStart=false` in RunHistory record
- [ ] **S2 RunFromStandard**: `NeedsReStandardization=false` in Job → standardization skipped
- [ ] **S2 RunFromStandard**: `RunGuid` = Snowflake Id (not null)
- [ ] **S3 RunBatch**: `RunGuid` set correctly for each case in batch
- [ ] **S4 RunLock**: `RunGuid` = Snowflake Id (not null)
- [ ] **ALL**: No `"-1"` value appears in `RunGuid` column in DB

### Fix 2: S3 Batch Unique Check

- [ ] **S3 with duplicate Out vars**: API returns `Tag=0` with error message listing duplicates
- [ ] **S3 with unique Out vars**: API returns `Tag=1`, execution proceeds normally
- [ ] **S3 single case**: no regression (unique check passes trivially)

### Fix 3: screenName Format

- [ ] **All scenarios**: Dify receives `"screenName": "Single"` / `"Batch"` (string) — no regression
- [ ] **S4 LockRoute**: `screenName` passed as string → workflow succeeds (Dify side corrected)

### Fix 4: RunBatchGuid Scoping

- [ ] **S3 then S1 concurrent**: Case B from the batch reads Case A's variable with `LastRunBatchGuid == batchRunGuid` (not S1's new value)
- [ ] **S2 without preprocessing**: `RunBatchGuid` is null → falls back to old behavior (any non-null `LastRunBatchGuid`)
- [ ] **S3 batch**: All cases in the batch share the same `RunBatchGuid` in `TestCaseRunHistoryEntity`
- [ ] **DB verification**: `SELECT RunBatchGuid, COUNT(*) FROM TestCaseRunHistoryEntity GROUP BY RunBatchGuid` — batch cases share one value, S1 has unique value
- [ ] **Log verification**: PreExec trace shows `filtered by RunBatchGuid = "aaa-bbb"`

## 5. Fix 5: Running Case Guard — Prevent Concurrent Re-Run

### 3.5 Fix 5: Running Case Guard

**Goal**: 如果某个 case 正在执行中，阻止用户再次点击运行，在 `DebugInfo` 返回警告"当前case正在运行，请稍后再试"。

**Attack path**:
```
T0 ─ User clicks "Run From Standard" on Case A, enqueues to Job
T1 ─ Case A is picked up by Job, enters PreExec, TestStepComplete is being standardized
T2 ─ User clicks "Run From Start" on Case A without realizing it's running
     → New enqueue creates a second RunHistory record
     → Second instance also enters PreExec, re-standardizes steps
     → Two Jobs processing the same case concurrently → data corruption
```

#### Change 5.1: TestCaseController.cs — Check running status before enqueue (all scenarios)

**File**: `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs`

**Location**: In each run entry method (CreateTestCaseRun, CreateTestCaseStandardRun, CreateTestCaseRunBatch), before enqueue

**New check** (insert before enqueue call for each scenario):
```csharp
var isRunning = await testCaseEnqueueService.IsTestCaseCurrentlyRunning(testCaseId);
if (isRunning)
{
    return new TData<RunResultVO>
    {
        Tag = 0,
        Message = "当前case正在运行，请稍后再试",
        Data = new RunResultVO
        {
            DebugInfo = "当前case正在运行，请稍后再试。TestCaseId=" + testCaseId
        }
    };
}
```

For S3 RunBatch, iterate all testCases and check each:
```csharp
foreach (var testCase in testCases)
{
    var isRunning = await testCaseEnqueueService.IsTestCaseCurrentlyRunning(testCase.Id.Value);
    if (isRunning)
    {
        return new TData<RunResultVO>
        {
            Tag = 0,
            Message = $"测试用例 {testCase.Id} 正在执行中，请稍后再试",
            Data = new RunResultVO
            {
                DebugInfo = $"TestCaseId={testCase.Id} 正在运行，批量执行已阻止"
            }
        };
    }
}
```

#### Change 5.2: TestCaseEnqueueService.cs — Add IsTestCaseCurrentlyRunning

**File**: `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs`

**New method**:
```csharp
public async Task<bool> IsTestCaseCurrentlyRunning(long testCaseId)
{
    var runningStatuses = new[]
    {
        TestCaseRunStatusEnum.Queued,
        TestCaseRunStatusEnum.Running
    };

    var activeRuns = await testCaseRunHistoryEntityBLL.GetListAsync(
        x => x.TestCaseId == testCaseId
            && runningStatuses.Contains(x.RunStatus)
            && x.BaseIsDelete == 0);

    return activeRuns != null && activeRuns.Any();
}
```

**Note**: Uses existing `TestCaseRunHistoryEntity.RunStatus` to check for `Queued` or `Running` state. `Queued` is included because a queued job will pick up the case shortly, and starting a second run would cause conflict.

### Fix 5: Running Case Guard Verification

- [ ] **S1 RunFromStart on running case**: API returns `Tag=0`, `DebugInfo` contains "当前case正在运行"
- [ ] **S2 RunFromStandard on running case**: API returns `Tag=0`, `DebugInfo` contains "当前case正在运行"
- [ ] **S3 RunBatch with one running case**: Entire batch blocked, `Message` identifies the blocking case
- [ ] **S4 RunLock on running case**: API returns `Tag=0`, same guard applies
- [ ] **All scenarios on idle case**: Guard check passes, enqueue proceeds normally (no regression)

### Fix 5: Rollback

- Remove the `IsTestCaseCurrentlyRunning` method from `TestCaseEnqueueService.cs`
- Remove the guard check blocks from each Controller method
- **Complexity**: 🟢 Simple — additive removal, no existing logic changed

### Fix 5: Risk Assessment

| Fix | Risk | Mitigation |
|-----|------|------------|
| 5 (Running guard) | 🟢 Low — purely additive check, no modification to execution path | `Queued` state is transient (~seconds); worst case is false positive blocking for 1-2 seconds after enqueue+dequeue transition. Acceptable. |

---

## 6. Rollback

### Fix 1 Rollback
- Revert `TestCaseHistoryEntity.cs`: remove `IsRunFromStart` field
- Revert `TestCaseController.cs`: restore `RunGuid = StepClassificationHelper.RUN_FROM_START_SIGNAL`
- Revert `TestCaseEnqueueService.cs`: restore `RunGuid` forwarding, remove `IsRunFromStart` forwarding
- Revert `PostTestCaseToAIAgentJob.cs`: restore `RunGuid == "-1"` check
- **Complexity**: 🟢 Simple — all changes are additive (new field) or simple revert

### Fix 2 Rollback
- Remove the 4-line validation block from `TestCaseController.cs`
- **Complexity**: 🟢 Simple — one-line deletion

### Fix 3 Rollback
- Restore `{ "screenName", screenNameStr }` in `PostTestCaseToAIAgentJob.cs`
- **Complexity**: 🟢 Simple — one-line revert

### Fix 4 Rollback
- Remove `RunBatchGuid` field from `TestCaseHistoryEntity.cs`
- Remove `RunBatchGuid` from `EnqueueTestCaseRequest`
- Remove filter conditions from `PostTestCaseToAIAgentJob.cs` and `LockVariableReplacementService.cs`
- **Complexity**: 🟡 Medium — involves entity field removal (DB migration) and filter condition removal in 3 files

---

## 7. Risk Assessment

| Fix | Risk | Mitigation |
|-----|------|------------|
| 1 (RunGuid) | 🟢 Low — RunGuid was already overwritten in Job; the only change is HOW NeedsReStandardization is detected | DB column `IsRunFromStart` defaults to `false`, backward-compatible with existing records |
| 2 (S3 unique) | 🟢 Low — `ValidateSuiteOutVariableUniquenessAsync` already proven in S1/S2 paths | Same method, same call pattern |
| 3 (screenName) | 🟢 Low — Q1 confirmed: no code change needed | Dify 团队已统一所有工作流为字符串输入 |
| 4 (RunBatchGuid) | 🟡 Medium — new DB field, new filter logic in hot path | `string.IsNullOrEmpty(currentRunBatchGuid)` fallback ensures S2 and legacy records are unaffected; filter is additive (narrower scope, not broader) |
| 5 (Running guard) | 🟢 Low — purely additive check, no modification to execution path | `Queued` state is transient (~seconds); worst case is false positive blocking |

**RunFromStart Impact**: ✅ None — Fix 1 makes the standardization trigger MORE reliable, not less. Fixes 2/3/5 do not affect RunFromStart. Fix 4 protects ARC (attack chains).

---

## 8. Execution Order

```
Fix 1 (RunGuid) ──── can be done parallel ──── Fix 2 (S3 check) ──── Fix 5 (Running guard)
       │                                              │                     │
       └──────────── Fix 3 (screenName) ──────────────┘                     │
                    (Q1: no code change)                                    │
                                                                           │
Fix 4 (RunBatchGuid) — depends on Fix 1 (needs RunHistory entity change)   │
                    — also depends on controller changes already touched ──┘

Deploy: Fix 1+2+3+4+5 together as a single PR/commit
Smoke test: S1 → S2 → S3+concurrent S1 → S4 (in order of increasing complexity)
```

---

*End of Document — Status: Draft*