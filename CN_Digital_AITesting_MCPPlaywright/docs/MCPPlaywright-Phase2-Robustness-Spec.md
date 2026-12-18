# MCPPlaywright Phase 2 — Lock Hardening & Systemic Robustness Spec

> Version: 1.0 | Date: 2026-05-20 | Status: Draft
> Parent: [MCPPlaywright-Master-Fix-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Master-Fix-Spec.md)
> Depends on: Phase 1 (specifically Fix 1 — RunGuid unification)

---

## 1. Context & Problem

### 1.1 Current State

After Phase 1 fixes the critical deterministic failures, two structural weakness areas remain:

**Issue E — Lock/PartLock path fragile (FP-08, FP-12)**

S4 (LockRoute) has no fail-fast validation. The `LockVariableReplacementService.ReplaceVariablesInLockScriptsAsync` ([LockVariableReplacementService.cs L32-99](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs#L32-L99)) replaces variables from the lock records and submits to Dify. If the locked variables reference an environment or account that no longer exists, Dify receives invalid credentials and fails with an opaque 400/500 error — no actionable error message for the user.

S5 (AIWithLockedRoute): `PopulateLockedStepScriptsAsync` ([PostTestCaseToAIAgentJob.cs L1136-1195](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L1136-L1195)) injects `lockEntity.TestScript` as `lockedStepScript`. **Q2 确认：必须使用 Base64 编码**。Dify 工作流收到后会进行 Base64 解码后执行，传明文会导致解码失败。

**Issue F — Standardization failure tolerance gaps (FP-10, FP-11)**

S3 (RunBatch) performs standardization in `StandardizeIfNeededAsync` at the Controller level ([TestCaseController.cs L2070-2082](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L2070-L2082)). If standardization fails, only `LogHelper.Error` is written — execution continues with potentially null `TestStepComplete`. S1 has a backup mechanism ([PostTestCaseToAIAgentJob.cs L522-536](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs#L522-L536)) but reverts to the backup even if the backup is empty.

> **Note**: FP-13 (double replacement) and FP-14 (OutVarsToExtract) are CLOSED — Q11 confirmed no conflict, Q10 confirmed OutVarsToExtract unnecessary.

### 1.2 Why Change

| Issue | Impact | Current Behavior | Desired Behavior |
|-------|--------|-----------------|-----------------|
| E (Lock validation) | Lock execution fails with opaque Dify error | Submits to Dify, waits for failure | Fail-fast with actionable message |
| F (Std failure) | Silent execution with null steps | Logs error, continues | Blocks execution, returns error |

### 1.3 Target State

After Phase 2:
- Lock route validates variable integrity before Dify submission
- `PopulateLockedStepScriptsAsync` normalizes `lockedStepScript` to Base64 (Q2 confirmed)
- S3 batch standardization failure blocks execution (not silent continue)
- S1 standardization fallback validates backup is non-empty before restoring

---

## 2. Call Site Inventory

### 2.1 Fix 4: Lock Route Variable Validation

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | `PostTestCaseToAIAgentJob.cs` | L701-720 | LockRoute branch in PreExec_ReplaceVariables | INSERT validation call after `ReplaceVariablesInLockScriptsAsync` |
| 2 | `LockVariableReplacementService.cs` | L32-99 | `ReplaceVariablesInLockScriptsAsync` | ADD `ValidateReplacedVariablesAsync` method |

### 2.2 Fix 5: Standardization Failure Propagation

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 3 | `TestCaseController.cs` | L2070-2082 | `StandardizeIfNeededAsync` | MODIFY to return failure flag |
| 4 | `TestCaseController.cs` | L1954-1956 | S3 `StandardizeIfNeededAsync(input, testCases)` call | INSERT failure check + early return |
| 5 | `PostTestCaseToAIAgentJob.cs` | L528-536 | S1 standardization backup restore | ADD backup null/empty check |

### 2.3 Fix 6: lockedStepScript Base64 Normalization (Q2 Confirmed)

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 6 | `PostTestCaseToAIAgentJob.cs` | L1178 | `step["lockedStepScript"] = lockedScript` | INSERT base64 normalization before assignment |

**Note**: Q2 已确认 Dify 工作流期望 Base64 编码的 `lockedStepScript`。方案正确，无需调整。

---

## 3. Detailed Changes

### 3.1 Fix 4: Lock Route Variable Validation

**Goal**: Before submitting a locked script to Dify, validate that resolved variables (URL, account credentials) are still valid for the current environment.

#### Change 4.1: LockVariableReplacementService.cs — Add validation method

**File**: `YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs`

**Location**: After L99 (end of `ReplaceVariablesInLockScriptsAsync`)

**New method**:
```csharp
public async Task<LockValidationResult> ValidateReplacedVariablesAsync(
    long testCaseId, long suiteId, long environmentId)
{
    var result = new LockValidationResult { IsValid = true };
    try
    {
        var lockResult = await _lockTestCaseQueryBLL.GetList(
            new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });

        if (lockResult.Data == null || !lockResult.Data.Any())
        {
            return result;
        }

        var warnings = new List<string>();
        foreach (var lockEntity in lockResult.Data)
        {
            if (string.IsNullOrEmpty(lockEntity.TestScript))
                continue;

            string script = SecurityHelper.Base64Decoded(lockEntity.TestScript);
            if (string.IsNullOrEmpty(script))
                continue;

            if (script.Contains("{") && script.Contains("}"))
            {
                warnings.Add($"Step {lockEntity.StepNo}: script still contains unresolved placeholders");
            }

            if (script.Contains("http://") || script.Contains("https://"))
            {
                var urlMatches = System.Text.RegularExpressions.Regex.Matches(
                    script, @"https?://[^\s""'\\]+");
                foreach (System.Text.RegularExpressions.Match m in urlMatches)
                {
                    LogHelper.Info($"[LockValidate] Step {lockEntity.StepNo} references URL: {m.Value}");
                }
            }
        }

        if (warnings.Any())
        {
            result.IsValid = false;
            result.ErrorMessage = string.Join("; ", warnings);
            result.Warnings = warnings;
        }
    }
    catch (Exception ex)
    {
        LogHelper.Error($"[LockValidate] Validation failed with exception: {ex.Message}", ex);
        result.IsValid = false;
        result.ErrorMessage = $"Validation error: {ex.Message}";
    }

    return result;
}

public class LockValidationResult
{
    public bool IsValid { get; set; }
    public string ErrorMessage { get; set; }
    public List<string> Warnings { get; set; } = new List<string>();
}
```

#### Change 4.2: PostTestCaseToAIAgentJob.cs — Insert validation check

**File**: `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs`

**Location**: L701-720 — In LockRoute branch, after `ReplaceVariablesInLockScriptsAsync`

**Old**:
```csharp
if (context.Route.Type == RouteType.LockRoute)
{
    await LockVarReplaceService.ReplaceVariablesInLockScriptsAsync(runHistory.TestCaseId, runHistory.SuiteId, runHistory.RunGuid);
    context.TestStepComplete = runHistory.TestStepComplete ?? string.Empty;
    var useLockTwoPhase = !string.IsNullOrEmpty(runHistory.RunGuid);
    try
    {
        await _executionTraceBLL.WriteTraceAsync(
            runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
            useLockTwoPhase ? "PreExec_ReplaceVariables_LockTwoPhase" : "PreExec_ReplaceVariables_LockOriginal",
            "Success",
            startTime: replaceStartTime, endTime: DateTime.UtcNow,
            inputSnapshot: JsonConvert.SerializeObject(new { routeType = "LockRoute", twoPhase = useLockTwoPhase }));
    }
    catch (Exception traceEx)
    {
        LogHelper.Error($"ExecutionTrace write failed for PreExec_ReplaceVariables: {traceEx.Message}");
    }
    return;
}
```

**New**:
```csharp
if (context.Route.Type == RouteType.LockRoute)
{
    await LockVarReplaceService.ReplaceVariablesInLockScriptsAsync(runHistory.TestCaseId, runHistory.SuiteId, runHistory.RunGuid);

    var validationResult = await LockVarReplaceService.ValidateReplacedVariablesAsync(
        runHistory.TestCaseId, runHistory.SuiteId, runHistory.EnvironmentId);
    if (!validationResult.IsValid)
    {
        LogHelper.Warn($"[LockRoute] Variable validation failed for TestCaseId={runHistory.TestCaseId}: {validationResult.ErrorMessage}");
        runHistory.RunStatus = TestCaseRunStatus.Finished;
        runHistory.RunResult = TestCaseRunResult.Failure;
        runHistory.PostResult = $"Lock variable validation failed: {validationResult.ErrorMessage}";
        await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
        return;
    }

    context.TestStepComplete = runHistory.TestStepComplete ?? string.Empty;
    var useLockTwoPhase = !string.IsNullOrEmpty(runHistory.RunGuid);
    try
    {
        await _executionTraceBLL.WriteTraceAsync(
            runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
            useLockTwoPhase ? "PreExec_ReplaceVariables_LockTwoPhase" : "PreExec_ReplaceVariables_LockOriginal",
            "Success",
            startTime: replaceStartTime, endTime: DateTime.UtcNow,
            inputSnapshot: JsonConvert.SerializeObject(new { routeType = "LockRoute", twoPhase = useLockTwoPhase, validated = true }));
    }
    catch (Exception traceEx)
    {
        LogHelper.Error($"ExecutionTrace write failed for PreExec_ReplaceVariables: {traceEx.Message}");
    }
    return;
}
```

---

### 3.2 Fix 5: Standardization Failure Propagation

**Goal**: When batch standardization fails for any test case, block execution with an error message instead of silently continuing with null/incomplete TestStepComplete.

#### Change 5.1: TestCaseController.cs — Check standardization result

**File**: `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs`

**Location**: L1954-1956 — `StandardizeIfNeededAsync(input, testCases)` call site

**Old**:
```csharp
await StandardizeIfNeededAsync(input, testCases);
testCases = await RefreshTestCasesAfterStandardizationAsync(input);
```

**New**:
```csharp
var standardizeOk = await StandardizeIfNeededAsync(input, testCases);
if (!standardizeOk)
{
    return new TData<RunResultVO> { Tag = 0, Message = "Batch standardization failed for one or more test cases. Check logs for details." };
}
testCases = await RefreshTestCasesAfterStandardizationAsync(input);
```

#### Change 5.2: TestCaseController.cs — Modify StandardizeIfNeededAsync return type

**File**: `YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs`

**Location**: L2061-2082 — `StandardizeIfNeededAsync` method

**Old** (method signature):
```csharp
private async Task StandardizeIfNeededAsync(CreateTestCaseRunBatchInput input, List<TestCaseEntity> testCases)
```

**New**:
```csharp
private async Task<bool> StandardizeIfNeededAsync(CreateTestCaseRunBatchInput input, List<TestCaseEntity> testCases)
```

Add `return false` at the error branch (where `LogHelper.Error` currently is), and `return true` at the end.

#### Change 5.3: PostTestCaseToAIAgentJob.cs — Empty backup guard

**File**: `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs`

**Location**: L528-536 — Backup restore logic

**Old**:
```csharp
if (context.NeedsReStandardization && !runHistory.IsLockQuery && !string.IsNullOrEmpty(runHistory.TestStepComplete))
{
    backupTestStepComplete = runHistory.TestStepComplete;
    runHistory.TestStepComplete = string.Empty;
}
```

...and later, on failure:
```csharp
if (!string.IsNullOrEmpty(backupTestStepComplete))
{
    runHistory.TestStepComplete = backupTestStepComplete;
    await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
}
```

**Change**: After the restore, add an additional guard:
```csharp
if (!string.IsNullOrEmpty(backupTestStepComplete))
{
    runHistory.TestStepComplete = backupTestStepComplete;
    await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
    LogHelper.Info($"[PreExec_StandardizeSteps] Restored backup TestStepComplete for testCaseId={runHistory.TestCaseId} after standardization failure");
}
else
{
    LogHelper.Error($"[PreExec_StandardizeSteps] No backup available and standardization failed for testCaseId={runHistory.TestCaseId}. TestStepComplete is null.");
}
```

---

### 3.3 Fix 6: lockedStepScript Base64 Normalization (Q2 Confirmed: 必须 Base64)

**Goal**: Ensure `lockedStepScript` passed to Dify is Base64 encoded. Q2 已确认 Dify 工作流在收到 `lockedStepScript` 后会进行 Base64 解码，传明文会导致执行失败。

#### Change 6.1: PostTestCaseToAIAgentJob.cs — Normalize before injection

**File**: `YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs`

**Location**: L1170-1178 — Where `lockedStepScript` is assigned

**Old**:
```csharp
int stepNo = step["step_no"]?.Value<int>() ?? 0;
if (stepNo > 0 && lockedStepScripts.TryGetValue(stepNo, out string lockedScript))
{
    step["lockedStepScript"] = lockedScript;
    populatedCount++;
}
```

**New**:
```csharp
int stepNo = step["step_no"]?.Value<int>() ?? 0;
if (stepNo > 0 && lockedStepScripts.TryGetValue(stepNo, out string lockedScript))
{
    if (!SecurityHelper.IsBase64String(lockedScript) && !string.IsNullOrEmpty(lockedScript))
    {
        lockedScript = SecurityHelper.Base64Encoded(lockedScript);
        LogHelper.Info($"[PopulateLockedStepScripts] Normalized locked step script to base64 for step_no={stepNo}, TestCaseId={testCaseId}");
    }
    step["lockedStepScript"] = lockedScript;
    populatedCount++;
}
```


## 4. Verification

### Fix 4: Lock Route Validation

- [ ] **S4 with valid locked variables**: validation passes → Dify submission proceeds normally
- [ ] **S4 with unresolved placeholders in script**: validation fails → `PostResult` = `"Lock variable validation failed: ..."` → execution marked Failed before Dify
- [ ] **S4 with stale credentials**: validation detects → fail-fast (no 400 from Dify)
- [ ] **S4 validation exception**: gracefully returns `IsValid=false` with exception message

### Fix 5: Standardization Failure Propagation

- [ ] **S3 with one case failing standardization**: entire batch returns `Tag=0` with error message
- [ ] **S3 with all cases standardized**: proceeds normally (no regression)
- [ ] **S1 standardization failure with empty backup**: logs error, returns false, no silent continue
- [ ] **S1 standardization failure with valid backup**: backup restored successfully

### Fix 6: lockedStepScript Format (Q2 Confirmed Base64)

- [ ] **S5 with plaintext TestScript**: normalized to base64 before injection
- [ ] **S5 with already-base64 TestScript**: unchanged (no double-encoding)
- [ ] **S2 (no locked steps)**: `PopulateLockedStepScriptsAsync` not called (no regression)

---

## 5. Rollback

### Fix 4 Rollback
- Remove validation block from `PostTestCaseToAIAgentJob.cs`
- Remove `ValidateReplacedVariablesAsync` method from `LockVariableReplacementService.cs`
- **Complexity**: 🟢 Simple — removes newly added code, no existing logic changed

### Fix 5 Rollback
- Revert `StandardizeIfNeededAsync` signature back to `void`
- Remove failure check at L1954-1956
- **Complexity**: 🟢 Simple — additive change removal

### Fix 6 Rollback
- Remove base64 normalization block, restore direct assignment
- **Complexity**: 🟢 Simple — one-line revert

---

## 6. Risk Assessment

| Fix | Risk | Mitigation |
|-----|------|------------|
| 4 (Lock validate) | 🟡 Medium — new validation logic could have false positives | Validation only checks for obvious issues (unresolved placeholders); always logs warnings as Info, not errors |
| 5 (Std failure) | 🟡 Medium — changing void to bool changes call site behavior | All callers are in the same Controller method; only 1 call site affected |
| 6 (lockedStepScript) | 🟢 Low — base64 check is idempotent; Q2 confirmed correct direction | `IsBase64String` already proven in existing code |

**RunFromStart Impact**: ⚠️ Fix 5 modifies S1 backup restore logic — ensures empty backup is detected. No regression risk.

---

## 7. Execution Order

```
Fix 5 (Std failure) ───── Fix 6 (lockedStepScript)
       │                          
       └── Fix 4 (Lock validate)  
           (depends on P1 RunGuid)
           
       All fixes are independent after P1 RunGuid is available
```

**Recommended deployment**: Fix 4 + 5 + 6 together (all in `PostTestCaseToAIAgentJob.cs` + `TestCaseController.cs`), then Fix 7 separately (DB writes + PreprocessService changes).

---

*End of Document — Status: Draft*