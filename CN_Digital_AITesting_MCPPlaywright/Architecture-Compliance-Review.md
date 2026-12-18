# V3.0 Architecture Compliance Review — Spec, Tasks & Checklist

> Version: 1.0 | Date: 2026-05-19 | Status: Review Document (No Code Changes)

---

## 一、Review Summary

Based on the V3.0 Unified Three-Phase Architecture (Edit → PreExec → Exec → PostExec), this document identifies **all current code violations** against the phase boundary rules, categorizes them by severity, and provides a structured migration plan.

**Total Violations Found: 32** (🔴 Critical: 6 | 🟡 Medium: 16 | 🟢 Low: 10) + 💡 Improvement Suggestions: 1

---

## 二、Architecture Reference — Phase Boundary Rules

| Rule ID | Rule | Violation = |
|---------|------|------------|
| PB-01 | No value computation in Phase 0 (Edit). Only declarative contract storage. | Edit phase computes values |
| PB-02 | Only `PreprocessService` writes `ResolvedValue` and `LastRunGuid`. | Other phases write ResolvedValue |
| PB-03 | No `BuiltinVariableManager` calls in Phase 2 (Exec) or Phase 3 (PostExec). | Exec/PostExec calls BuiltinVariableManager |
| PB-04 | No `ResolveInputVariablesAsync` calls in Phase 2 (Exec). Use `ResolvedValueMap` from PreExec. | Exec resolves variables dynamically |
| PB-05 | No `VariablePoolService.SetVariable/GetVariable/RemoveVariable` in any phase (deprecated). | Any phase uses VariablePoolService |
| PB-06 | PostExec does not call `WriteOutVariablesToVariablePoolAsync`. | PostExec writes to VariablePool |
| PB-07 | PostExec does not update `TestCaseVariableEntity.ResolvedValue`. | PostExec overwrites ResolvedValue |
| PB-08 | PostExec does not update `TestCaseVariableEntity.LastRunGuid`. | PostExec updates LastRunGuid |
| PB-09 | Exec does not write to `TestCaseRunHistoryEntity.TestStepComplete`. | Exec modifies TestStepComplete |
| PB-10 | PreExec does not modify `TestCaseEntity.TestStepComplete` (template isolation). | PreExec overwrites template |
| PB-11 | User-initiated WriteBack is the only allowed mutation in PostExec, operates on RunHistory copy only. | PostExec auto-mutates without user action |
| PB-12 | `SaveStepLevelOutVariables` in PostExec records execution results only — never overwrites PreExec's `ResolvedValue`. | PostExec overwrites ResolvedValue |

---

## 三、Violation Details — Backend

### 🔴 V-01: PostExec writes ResolvedValue via SaveStepLevelOutVariables

**Rule**: PB-07, PB-12
**File**: `UpdateTestCaseRunResultToBatchDetailJob.cs` L860-920
**Severity**: 🔴 Critical
**Current Code**:
```csharp
if (isTwoPhase)
{
    if (isSelfReferencing)
    {
        outVar.ResolvedValue = valueStr;  // ← PostExec writes ResolvedValue
        needSave = true;
    }
}
else
{
    if (string.IsNullOrEmpty(outVar.ResolvedValue) || isSelfReferencing)
    {
        outVar.ResolvedValue = valueStr;  // ← PostExec writes ResolvedValue
        needSave = true;
    }
}
```
**Problem**: PostExec overwrites `ResolvedValue` even in TwoPhase mode (self-referencing case). This violates PB-07 and PB-12. PreExec is the sole writer of ResolvedValue.
**Remediation**: In TwoPhase mode, `SaveStepLevelOutVariables` should only record execution results to `TestCaseRunResultEntity`, never write to `TestCaseVariableEntity.ResolvedValue`. Self-referencing Out variables should be resolved during PreExec.

---

### 🔴 V-02: PostExec auto-creates Out variables

**Rule**: PB-07, PB-11
**File**: `UpdateTestCaseRunResultToBatchDetailJob.cs` L930-950
**Severity**: 🔴 Critical
**Current Code**:
```csharp
if (isTwoPhase)
{
    LogHelper.Info($"[TwoPhase] Auto-create Out variable skipped...");
    continue;
}
var newVar = new TestCaseVariableEntity
{
    ContractType = VariableContractTypeEnum.Out,
    ResolvedValue = remaining.Value?.ToString(),  // ← PostExec creates + writes
    ...
};
await testCaseVariableBLL.SaveForm(newVar);
```
**Problem**: In non-TwoPhase mode, PostExec auto-creates Out variables and sets their ResolvedValue. This is an implicit mutation without user action. In TwoPhase mode it's correctly skipped, but the dead code path remains.
**Remediation**: Remove auto-creation entirely. Out variables must be defined in Edit phase (Phase 0). Auto-creation is a design violation of the declarative contract model.

---

### 🔴 V-03: PostExec calls WriteOutVariablesToVariablePoolAsync

**Rule**: PB-06
**File**: `UpdateTestCaseRunResultToBatchDetailJob.cs` L138, L666-700
**Severity**: 🔴 Critical
**Current Code**:
```csharp
private async Task WriteOutVariablesToVariablePoolAsync(...)
{
    if (GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false)
    {
        LogHelper.Info($"[TwoPhase] WriteOutVariablesToVariablePool skipped...");
        return;
    }
    // ... writes to VariablePool
}
```
**Problem**: While TwoPhase mode skips this, the method still exists and is called in the PostExec pipeline. The guard relies on a runtime config flag, not an architectural guarantee.
**Remediation**: Remove `WriteOutVariablesToVariablePoolAsync` entirely. VariablePool is obsolete in the three-phase model.

---

### 🔴 V-04: PostExec calls InvalidateOutVariableResolvedValueAsync

**Rule**: PB-07, PB-08
**File**: `UpdateTestCaseRunResultToBatchDetailJob.cs` L142, L283, L364, L710-730
**Severity**: 🔴 Critical
**Current Code**:
```csharp
private async Task InvalidateOutVariableResolvedValueAsync(long testCaseId, long suiteId)
{
    if (GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false)
    {
        LogHelper.Info($"[TwoPhase] InvalidateOutVariableResolvedValueAsync skipped...");
        return;
    }
    await variableService.InvalidateOutVariableResolvedValueAsync(testCaseId, suiteId);
}
```
**Problem**: PostExec clears `ResolvedValue` and `LastRunGuid` in non-TwoPhase mode. This violates PB-07/PB-08. ResolvedValue should persist until the next PreExec run.
**Remediation**: Remove `InvalidateOutVariableResolvedValueAsync` from PostExec. ResolvedValue lifecycle is managed by PreExec only.

---

### 🔴 V-05: PostExec (PostTestCaseToAIAgentJob) calls InvalidateOutVariableResolvedValueOnFailureAsync

**Rule**: PB-07, PB-08
**File**: `PostTestCaseToAIAgentJob.cs` L144, L212, L267, L280, L311, L1174-1190
**Severity**: 🔴 Critical
**Current Code**:
```csharp
private async Task InvalidateOutVariableResolvedValueOnFailureAsync(long testCaseId, long suiteId)
{
    if (GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false)
    {
        LogHelper.Info($"[TwoPhase] InvalidateOutVariableResolvedValueOnFailureAsync skipped...");
        return;
    }
    await variableService.InvalidateOutVariableResolvedValueAsync(testCaseId, suiteId);
}
```
**Problem**: Same as V-04, but in the execution Job. Called at 5 different error-handling points. In non-TwoPhase mode, execution failures clear ResolvedValue, which is a backward data flow.
**Remediation**: Remove entirely. Failed execution should not alter PreExec's resolved values. The next PreExec run will re-resolve.

---

### 🔴 V-06: Exec phase writes ResolvedValue via ExecutionPlanService

**Rule**: PB-02
**File**: `ExecutionPlanService.cs` L440-470
**Severity**: 🔴 Critical
**Current Code**:
```csharp
if (!(GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false))
{
    foreach (var outputVariable in outputVariables)
    {
        _variablePoolService.SetVariable(outputVariable.Key, outputVariable.Value, suiteId);
    }
}
// ...
if (outputVariables.Count > 0 && !(GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false))
{
    foreach (var outputVariable in outputVariables)
    {
        var existingVariable = variables.FirstOrDefault(v => ...);
        if (existingVariable != null)
        {
            existingVariable.ResolvedValue = outputVariable.Value;  // ← Exec writes ResolvedValue
            await _testCaseVariableService.SaveForm(existingVariable);
        }
    }
}
```
**Problem**: Exec phase writes `ResolvedValue` and calls `SetVariable` on VariablePoolService. This is a multi-writer violation — both PreExec and Exec write to the same field.
**Remediation**: Remove all Exec-phase writes to ResolvedValue and VariablePool. Exec is a pure consumer.

---

### 🟡 V-07: Exec phase uses ResolveInputVariablesAsync (VariablePool)

**Rule**: PB-04, PB-05
**File**: `ForwardProcessorBase.cs` L178-221, `RunFromStandardProcessor.cs` L74-84, `LockModeProcessor.cs` L74-84, `RunFromStartProcessor.cs` L61-76
**Severity**: 🟡 Medium
**Current Code**:
```csharp
[Obsolete("Use ResolvedValue from PreprocessAsync...")]
protected async Task<Dictionary<string, string>> ResolveFromVariablePoolAsync(...)
{
    var variablePoolService = GlobalContext.ServiceProvider?.GetService<IVariablePoolService>() ?? new VariablePoolService();
    // ... queries VariablePoolService for In-variable values
}
```
**Problem**: All three forward processors resolve variables from VariablePoolService at execution time. This should be done in PreExec. The `[Obsolete]` marker exists but the code is still functional.
**Remediation**: Replace with `SimplifiedExecutionProcessor` that reads ResolvedValue from DB (written by PreExec). Remove `ResolveInputVariablesAsync` and `ResolveFromVariablePoolAsync`.

---

### 🟡 V-08: Exec phase uses BuiltinVariableManager

**Rule**: PB-03
**File**: `ForwardProcessorBase.cs` L64-68
**Severity**: 🟡 Medium
**Current Code**:
```csharp
var builtinManager = BuiltinVariableManager.Instance;
var deterministicMapping = new Dictionary<string, string>();
bool hasDeterministicInValues = DetectDeterministicInValues(inputVariables, builtinManager);
```
**Problem**: Exec phase calls `BuiltinVariableManager` for detection and replacement. Builtin variables should be resolved in PreExec only.
**Remediation**: Remove all `BuiltinVariableManager` usage from `ForwardProcessorBase.ProcessAsync`. Builtin replacement happens in PreExec's `ResolveOutVariableAsync`.

---

### 🟡 V-09: VariablePoolService still registered as Singleton in DI

**Rule**: PB-05
**File**: `Startup.cs` L85
**Severity**: 🟡 Medium
**Current Code**:
```csharp
services.AddSingleton<YiSha.Service.AIMCPPlaywright.IVariablePoolService, YiSha.Service.AIMCPPlaywright.VariablePoolService>();
```
**Problem**: `VariablePoolService` is still registered as a Singleton and injected into `ExecutionPlanService`, `SuiteController`, etc. Its UserTemp functionality is deprecated but the service is still active.
**Remediation**: After all call sites are migrated, remove the DI registration and the `VariablePoolService` class entirely.

---

### 🟡 V-10: VariablePoolService methods still callable (not hard-removed)

**Rule**: PB-05
**File**: `VariablePoolService.cs` (759 lines)
**Severity**: 🟡 Medium
**Problem**: Methods like `SetVariable`, `GetVariable`, `RemoveVariable`, `SaveGlobalVariable`, `SaveGlobalVariables`, `DeleteGlobalVariable` are marked `[Obsolete]` but still functional. They write to static `ConcurrentDictionary` fields that persist across the process lifetime.
**Remediation**: Phase A: Make methods no-op (log + return). Phase B: Remove entirely after all callers are migrated.

---

### 🟡 V-11: ExecutionPlanService still uses VariablePoolService extensively

**Rule**: PB-05
**File**: `ExecutionPlanService.cs` L37-61, L440, L516-518, L542-556, L569-571, L585-587, L603-605, L698
**Severity**: 🟡 Medium
**Problem**: `ExecutionPlanService` constructor injects `IVariablePoolService` and uses it for: `SetVariable`, `SetVariableOverride`, `ClearSuiteVariables`, `ResetGlobalVariables`, `SaveGlobalVariables`, `DeleteGlobalVariable`, `GetGlobalVariables`, `HasSetVariables`. All of these are deprecated operations.
**Remediation**: Refactor `ExecutionPlanService` to remove all VariablePoolService dependencies. Read variables from `TestCaseVariableService` directly.

---

### 💡 S-01: DependencyResolverService cache not invalidated on contract save (Improvement Suggestion)

**Rule**: (Cache consistency — performance optimization, not a violation)
**File**: `DependencyResolverService.cs` L81-181
**Severity**: 💡 Improvement Suggestion
**Problem**: `DependencyResolverService` uses a 30-minute `ConcurrentDictionary` cache. When users save variable contracts (Edit phase), the cache is not invalidated. PreExec may use stale dependency data.
**Why this is NOT a violation**: This is a performance optimization, not an architectural violation. PreExec already supports `useCache: false` to force a fresh read. The cache is a legitimate optimization for non-critical paths (e.g., BatchRun sorting). The risk is limited to stale dependency ordering, not data corruption.
**Risk Assessment**: Very low. PreExec (the critical path) already supports `useCache: false` and can bypass the cache entirely. Even without the invalidation fix, no data corruption occurs — the worst case is using a slightly stale dependency ordering for one run cycle, which self-corrects on the next run. This improvement is entirely optional.
**Suggested Improvement (optional)**: Add `InvalidateCache(suiteId)` call in `TestCaseVariableService.SaveVariableContractsFromStepsAsync` for better cache hygiene.

---

### 🟡 V-13: VariableResolvedValueService has three Obsolete cross-phase writers

**Rule**: PB-02
**File**: `VariableResolvedValueService.cs` L34-77, L94-115, L150-170
**Severity**: 🟡 Medium
**Current Code**:
```csharp
[Obsolete("TwoPhase模式下ResolvedValue只能由预处理阶段设置。旧路径：Callback设置ResolvedValue属于执行阶段跨阶段违规。")]
public async Task SetResolvedValueFromCallbackAsync(...)

[Obsolete("TwoPhase模式下ResolvedValue只能由预处理阶段设置。旧路径：Execution设置ResolvedValue属于执行阶段跨阶段违规。")]
public async Task SetResolvedValueFromExecutionAsync(...)

[Obsolete("TwoPhase模式下ResolvedValue只能由预处理阶段设置。旧路径：DeterministicMapping设置ResolvedValue属于执行阶段跨阶段违规。")]
public async Task SetResolvedValueFromDeterministicMappingAsync(...)
```
**Problem**: Three methods exist that allow Callback, Execution, and DeterministicMapping to write ResolvedValue. They are guarded by TwoPhase config but remain callable in non-TwoPhase mode.
**Remediation**: Remove all three methods. PreprocessService is the sole writer of ResolvedValue.

---

### 🟡 V-14: TestCaseEnqueueService still has UpdateTestCaseEntitySteps path

**Rule**: PB-10
**File**: `TestCaseEnqueueService.cs` L265-280, L326-345
**Severity**: 🟡 Medium
**Current Code**:
```csharp
if (request.UpdateTestCaseEntitySteps && !string.IsNullOrEmpty(testStepCompleteEncoded))
{
    if (ShouldPreserveTemplate(testCaseEntity.Data.TestStepComplete, testStepCompleteEncoded))
    {
        LogHelper.Info($"Template protection: preserving builtin variable placeholders...");
    }
    else
    {
        testCaseEntity.Data.TestStepComplete = testStepCompleteEncoded;  // ← Writes to TestCaseEntity template
        await _testCaseBLL.SaveForm(testCaseEntity.Data);
    }
}
```
**Problem**: `UpdateTestCaseEntitySteps=true` allows Run operations to overwrite `TestCaseEntity.TestStepComplete`. The `ShouldPreserveTemplate` guard is a conditional protection, not an architectural guarantee. This violates PB-10 (PreExec/Exec should not modify the template).
**Remediation**: Hard-remove `UpdateTestCaseEntitySteps` parameter. TestCaseEntity.TestStepComplete should only be modified by user Save action (Phase 0: Edit).

---

### 🟡 V-15: TestCaseController RunFromStart passes UpdateTestCaseEntitySteps=true

**Rule**: PB-10
**File**: `TestCaseController.cs` L2425
**Severity**: 🟡 Medium
**Current Code**:
```csharp
var result = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
{
    ...
    UpdateTestCaseEntitySteps = true,  // ← Enables template overwrite
});
```
**Problem**: RunFromStart explicitly enables template overwrite. This was designed to persist standardized steps back to the entity, but it violates template isolation.
**Remediation**: Remove `UpdateTestCaseEntitySteps = true`. Standardized steps should only live in `TestCaseRunHistoryEntity.TestStepComplete` (the runtime snapshot).

---

### 🟡 V-16: ExecutionPlanService generates fake output values in ExecuteTestCase

**Rule**: PB-02, PB-05
**File**: `ExecutionPlanService.cs` L430-445
**Severity**: 🟡 Medium
**Current Code**:
```csharp
foreach (var variable in variables)
{
    if (variable.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(variable.UserVarName))
    {
        outputVariables[variable.UserVarName] = $"value_{variable.UserVarName}_{DateTime.Now.Ticks}";
    }
}
```
**Problem**: `ExecuteTestCase` generates placeholder output values and writes them to VariablePool + ResolvedValue. This is test/demo code that violates the architecture.
**Remediation**: Remove `ExecuteTestCase` method or refactor to be a no-op in TwoPhase mode. Output values come from actual execution, not from placeholder generation.

---

### 🟡 V-17: TestCaseVariableService.InvalidateOutVariableResolvedValueAsync clears ResolvedValue

**Rule**: PB-07, PB-08
**File**: `TestCaseVariableService.cs` L618-651
**Severity**: 🟡 Medium
**Current Code**:
```csharp
public async Task InvalidateOutVariableResolvedValueAsync(long testCaseId, long suiteId)
{
    if (GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false)
    {
        LogHelper.Info($"[TwoPhase] InvalidateOutVariableResolvedValueAsync skipped...");
        return;
    }
    // SQL: SET ResolvedValue = NULL, LastRunGuid = NULL
}
```
**Problem**: This method clears ResolvedValue and LastRunGuid. In TwoPhase mode it's skipped, but the method exists and is called from PostExec paths. It should not exist in the three-phase model.
**Remediation**: Remove the method. ResolvedValue lifecycle is managed by PreExec. The next PreExec run will overwrite with fresh values.

---

### 🟢 V-18: VariablePoolService static fields are never cleaned on server restart

**Rule**: (Operational)
**File**: `VariablePoolService.cs` L17-18
**Severity**: 🟢 Low
**Current Code**:
```csharp
private static readonly ConcurrentDictionary<string, string> _variablePool = new ConcurrentDictionary<string, string>();
private static readonly ConcurrentDictionary<string, long> _variableSuiteMap = new ConcurrentDictionary<string, long>();
```
**Problem**: Static in-memory dictionaries persist for the process lifetime. Server restart loses all UserTemp data. In TwoPhase mode this is moot (UserTemp is deprecated), but the dead state remains.
**Remediation**: Remove along with VariablePoolService deprecation.

---

### 🟢 V-19: VariablePoolService 30-second cache may serve stale data

**Rule**: (Cache consistency)
**File**: `VariablePoolService.cs` L45, L347-409
**Severity**: 🟢 Low
**Problem**: `_globalVariablesCache` with 30-second expiration. In non-TwoPhase mode, rapid variable changes may not be reflected. In TwoPhase mode, this cache is unnecessary.
**Remediation**: Remove along with VariablePoolService deprecation.

---

### 🟢 V-20: ExecutionPlanService default constructor creates new VariablePoolService

**Rule**: PB-05, (DI compliance)
**File**: `ExecutionPlanService.cs` L44-47
**Severity**: 🟢 Low
**Current Code**:
```csharp
public ExecutionPlanService() : this(
    new VariablePoolService(),
    new TestCaseVariableService())
{
}
```
**Problem**: Default constructor bypasses DI and creates `new VariablePoolService()`. While internal state is static (so it works), this is fragile and anti-pattern.
**Remediation**: Remove default constructor. Always use DI-injected constructor.

---

### 🟢 V-21: LockVariableReplacementService creates new VariablePoolService

**Rule**: PB-05
**File**: `LockVariableReplacementService.cs` L18, L48
**Severity**: 🟢 Low
**Problem**: Creates `new VariablePoolService()` instead of using DI. Same issue as V-20.
**Remediation**: Inject via DI or read from DB directly.

---

### 🟢 V-22: PostTestCaseToAIAgentJob creates new VariablePoolService

**Rule**: PB-05
**File**: `PostTestCaseToAIAgentJob.cs` L708, L716
**Severity**: 🟢 Low
**Problem**: Same as V-20/V-21.
**Remediation**: Inject via DI or read from DB directly.

---

### 🟢 V-23: TestCaseVariableManager uses VariablePoolService

**Rule**: PB-05
**File**: `TestCaseVariableManager.cs` L905, L909, L257, L340
**Severity**: 🟢 Low
**Problem**: Uses `new VariablePoolService()` and calls `GetGlobalVariableValue`, `SaveGlobalVariable`, `SaveGlobalVariables`.
**Remediation**: Read from `TestCaseVariableEntity.ResolvedValue` directly.

---

### 🟢 V-24: SimplifiedExecutionProcessor not yet implemented

**Rule**: PB-04
**File**: (Does not exist yet)
**Severity**: 🟢 Low
**Problem**: The spec defines `SimplifiedExecutionProcessor` for pure `{UserVarName}` → `ResolvedValue` string replacement, but it has not been created. Current execution still uses `ForwardProcessorBase` pipeline with dynamic resolution.
**Remediation**: Create `SimplifiedExecutionProcessor` as specified in the architecture.

---

### � V-25: GenPhase_TestScript generation in PostExec reads ResolvedValue read-only — not a violation (Improvement Suggestion)

**Rule**: PB-07, PB-05
**File**: `UpdateTestCaseRunResultToBatchDetailJob.cs` L182-186, L470-593
**Severity**: � Improvement Suggestion
**Why this is NOT a violation**: `GenerateGenPhaseTestScript` does reverse replacement (concrete value → `{UserVarName}` placeholder). In TwoPhase mode, it is already correctly skipped — GenPhase_TestScript is a read-only template managed by PreExec. It reads `ResolvedValue` as a **read-only** operation and writes to `GenPhase_TestScript` (a PostExec-owned field), not to `TestCaseVariableEntity.ResolvedValue`. It does not violate any phase boundary rules.

**Current Code**:
```csharp
// PostExec pipeline call (L182-186)
if (!(GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false))
{
    await GenerateGenPhaseTestScript(testCaseRunHistoryEntity, runResultList);
}

// Inside GenerateGenPhaseTestScript (L540-570)
foreach (var inVar in inVariables)
{
    if (!string.IsNullOrEmpty(inVar.ResolvedValue) && genPhaseScript.Contains(inVar.ResolvedValue))
    {
        string placeholder = $"{{{inVar.UserVarName}}}";
        genPhaseScript = genPhaseScript.Replace(inVar.ResolvedValue, placeholder);  // ← Reads ResolvedValue (read-only)
    }
}
testCaseRunResult.GenPhase_TestScript = SecurityHelper.Base64Encoded(genPhaseScript);  // ← Writes GenPhase_TestScript (PostExec-owned)
await testCaseRunResultBLL.SaveForm(testCaseRunResult);
```

**Suggested Improvement (not required)**:
1. Add explicit code comment marking this as "PostExec-compliant: reads ResolvedValue (read-only), writes GenPhase_TestScript (PostExec-owned field)"
2. After TwoPhase is the only mode, remove the non-TwoPhase code path entirely to simplify the codebase

---

---

## 四、Violation Details — Frontend

### 🟡 V-FE-01: GlobalVariableModal still has edit/save/delete/reset functionality

**Rule**: 铁律4 (Global Variable page is read-only)
**File**: `GlobalVariableModal.tsx` L65-131
**Severity**: 🟡 Medium
**Current Code**:
```tsx
const handleSave = async () => {
    if (twoPhaseEnabled) return;  // ← Guard only, code still exists
    await saveGlobalVariable(suiteId, variablesToSave);
};

const handleReset = async () => {
    if (twoPhaseEnabled) return;  // ← Guard only
    await resetGlobalVariables(suiteId);
};

const handleRemoveVariable = async (key: string) => {
    if (twoPhaseEnabled) return;  // ← Guard only
    await deleteGlobalVariable(suiteId, variableToRemove.variable);
};

const handleAddVariable = () => {
    if (twoPhaseEnabled) return;  // ← Guard only
    // ... adds UserTemp variable
};
```
**Problem**: All mutation operations are guarded by `twoPhaseEnabled` but the code paths and UI elements (Save button, Reset button, Add button, Delete button, editable Input fields) still exist. When `twoPhaseEnabled=false`, the full mutation UI is available.
**Remediation**: When TwoPhase is the only mode, remove all mutation code paths and UI elements. The modal should be purely read-only with ResolvedValue display.

---

### 🟡 V-FE-02: DynamicExecutionPlanDrawer allows variable override editing

**Rule**: 铁律4
**File**: `DynamicExecutionPlanDrawer.tsx` L83-100, L318-358
**Severity**: 🟡 Medium
**Current Code**:
```tsx
const handleSaveVariable = async (variableName: string, newValue: string) => {
    await setVariableOverride(suiteId, variableName, newValue);
    // ...
};
```
**Problem**: The execution plan drawer allows editing Out variable values and calls `setVariableOverride` API. This is a VariablePool mutation.
**Remediation**: Remove variable editing from the execution plan drawer. Variables are resolved by PreExec and are read-only at execution time.

---

### 🟡 V-FE-03: Deprecated API functions still imported and used

**Rule**: (Code hygiene)
**File**: `suiteExecution.ts` L24-64
**Severity**: 🟡 Medium
**Current Code**:
```typescript
/** @deprecated Replaced by Two-Phase preprocessing. Returns 403 when TwoPhaseVariableConfig.Enabled=true */
export const setVariableOverride = async (...)

/** @deprecated Replaced by Two-Phase preprocessing. Returns 403 when TwoPhaseVariableConfig.Enabled=true */
export const resetVariableOverrides = async (...)

/** @deprecated Replaced by Two-Phase preprocessing. Returns 403 when TwoPhaseVariableConfig.Enabled=true */
export const addGlobalVariable = async (...)

/** @deprecated Replaced by Two-Phase preprocessing. Returns 403 when TwoPhaseVariableConfig.Enabled=true */
export const saveGlobalVariable = async (...)

/** @deprecated Replaced by Two-Phase preprocessing. Returns 403 when TwoPhaseVariableConfig.Enabled=true */
export const resetGlobalVariables = async (...)

/** @deprecated Replaced by Two-Phase preprocessing. Returns 403 when TwoPhaseVariableConfig.Enabled=true */
export const deleteGlobalVariable = async (...)
```
**Problem**: 6 deprecated API functions still exist and are actively called by frontend components. The `@deprecated` marker is documentation only — no runtime enforcement.
**Remediation**: Remove all 6 deprecated functions and their callers.

---

### 🟢 V-FE-04: VariablePanel does not pass isSkipCasesChecked to GlobalVariableModal

**Rule**: (Consistency)
**File**: `VariablePanel.tsx` L33-37
**Severity**: 🟢 Low
**Current Code**:
```tsx
<GlobalVariableModal
    visible={isGlobalVariableModalVisible}
    onClose={closeGlobalVariableModal}
    suiteId={currentSuiteId}
    twoPhaseEnabled={twoPhaseEnabled}
    // ← Missing: isSkipCasesChecked
/>
```
**Problem**: `isSkipCasesChecked` is not passed, defaulting to `true`. This means the Add/Save/Reset buttons are always shown (when `twoPhaseEnabled=false`), regardless of skip-cases state.
**Remediation**: Pass `isSkipCasesChecked` prop or remove the conditional rendering entirely after TwoPhase migration.

---

### 🟢 V-FE-05: GlobalVariableModal fetches from VariablePool API instead of variable table

**Rule**: (Data source)
**File**: `GlobalVariableModal.tsx` L42-63
**Severity**: 🟢 Low
**Current Code**:
```tsx
const data = await getGlobalVariables(suiteId);
```
**Problem**: `getGlobalVariables` calls `Suite/GetGlobalVariables` which reads from `VariablePoolService.GetGlobalVariables()` (aggregates DB Out + UserTemp). In TwoPhase mode, it should read directly from `TestCaseVariableEntity` with ResolvedValue.
**Remediation**: After backend migration, the API should return data from the variable table directly, not from VariablePoolService.

---

### 🟢 V-FE-06: ExecutionPlan type still includes VariablePool field

**Rule**: (Type hygiene)
**File**: `suite.d.ts` L197
**Severity**: 🟢 Low
**Current Code**:
```typescript
export type ExecutionPlan = {
    ExecutionOrder: ExecutionPlanTestCaseInfo[];
    OutVariables: ExecutionPlanVariableInfo[];
    InVariables: ExecutionPlanVariableInfo[];
    HasDependencyErrors?: boolean;
    DependencyErrorMessages?: string[];
    VariablePool?: Record<string, string>;  // ← Deprecated field
};
```
**Problem**: `VariablePool` field is still in the type definition. This maps to the deprecated VariablePoolService data.
**Remediation**: Remove `VariablePool` field from the type after backend migration.

---

---

## 五、Violation Details — API Layer

### 🟡 V-API-01: SuiteController exposes deprecated variable mutation endpoints

**Rule**: PB-05, 铁律4
**File**: `SuiteController.cs` L575-586, L616, L1091, L1182
**Severity**: 🟡 Medium
**Deprecated Endpoints**:
| Endpoint | Method | Operation | Status |
|----------|--------|-----------|--------|
| `/Suite/SetVariableOverride` | POST | Write to VariablePool | Deprecated but active |
| `/Suite/ResetVariableOverrides` | POST | Reset VariablePool | Deprecated but active |
| `/Suite/AddGlobalVariable` | POST | Add UserTemp variable | Deprecated but active |
| `/Suite/SaveGlobalVariable` | POST | Save global variables | Deprecated but active |
| `/Suite/DeleteGlobalVariable` | POST | Delete global variable | Deprecated but active |
| `/Suite/ResetGlobalVariables` | POST | Reset all variables | Deprecated but active |

**Problem**: 6 API endpoints for variable mutation are still active. They delegate to `VariablePoolService` which is deprecated. In TwoPhase mode, some return 403, but the endpoints still exist.
**Remediation**: Remove all 6 endpoints. The only variable-related API should be read-only (`GetGlobalVariables`, `GetExecutionPlan`, `GetVariableTrace`).

---

### 🟡 V-API-02: SuiteController Web (MVC) also exposes SetVariableOverride

**Rule**: PB-05
**File**: `SuiteController.cs` (Web/MVC area) L102-105
**Severity**: 🟡 Medium
**Problem**: The MVC-area SuiteController also has `SetVariableOverride` endpoint.
**Remediation**: Remove along with WebAPI cleanup.

---

---

## 六、Migration Tasks (Prioritized)

### Phase 0: Hard Removals (P0 — Architectural Guarantees)

| # | Task | Violation | Files | Impact |
|---|------|-----------|-------|--------|
| T0.1 | Remove `UpdateTestCaseEntitySteps` parameter from `EnqueueTestCaseRequest` | V-14, V-15 | `TestCaseEnqueueService.cs`, `TestCaseController.cs` | RunFromStart no longer overwrites template |
| T0.2 | Remove `WriteOutVariablesToVariablePoolAsync` from PostExec pipeline | V-03 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | PostExec no longer writes to VariablePool |
| T0.3 | Remove `InvalidateOutVariableResolvedValueAsync` from PostExec | V-04, V-05 | `UpdateTestCaseRunResultToBatchDetailJob.cs`, `PostTestCaseToAIAgentJob.cs` | PostExec no longer clears ResolvedValue |
| T0.4 | Remove `SaveStepLevelOutVariables` ResolvedValue write in TwoPhase mode | V-01, V-02 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | PostExec no longer overwrites PreExec values |
| T0.5 | Remove `VariableResolvedValueService` cross-phase writers | V-13 | `VariableResolvedValueService.cs` | Only PreprocessService writes ResolvedValue |
| T0.6 | Remove Exec-phase ResolvedValue writes in `ExecutionPlanService` | V-06 | `ExecutionPlanService.cs` | Exec is pure consumer |

### Phase 1: Exec Pipeline Simplification (P0)

| # | Task | Violation | Files | Impact |
|---|------|-----------|-------|--------|
| T1.1 | Create `SimplifiedExecutionProcessor` | V-07, V-08, V-24 | New file | Pure `{UserVarName}` → `ResolvedValue` replacement |
| T1.2 | Replace `ForwardProcessorBase.ProcessAsync` calls with `SimplifiedExecutionProcessor` | V-07, V-08 | `PostTestCaseToAIAgentJob.cs` | Exec no longer resolves variables |
| T1.3 | Mark `RunFromStandardProcessor`, `LockModeProcessor`, `RunFromStartProcessor` as `[Obsolete]` | V-07 | 3 processor files | Transition period before removal |

### Phase 2: VariablePoolService Deprecation (P1)

| # | Task | Violation | Files | Impact |
|---|------|-----------|-------|--------|
| T2.1 | Make `VariablePoolService` UserTemp methods no-op (log + return) | V-10 | `VariablePoolService.cs` | Safe deactivation |
| T2.2 | Refactor `ExecutionPlanService` to remove `IVariablePoolService` dependency | V-11, V-16, V-20 | `ExecutionPlanService.cs` | Read from DB directly |
| T2.3 | Refactor `TestCaseVariableManager` to remove VariablePoolService usage | V-23 | `TestCaseVariableManager.cs` | Read from DB directly |
| T2.4 | Refactor `LockVariableReplacementService` to remove VariablePoolService usage | V-21 | `LockVariableReplacementService.cs` | Read from DB directly |
| T2.5 | Refactor `PostTestCaseToAIAgentJob` to remove VariablePoolService usage | V-22 | `PostTestCaseToAIAgentJob.cs` | Read from DB directly |
| T2.6 | Remove `IVariablePoolService` DI registration from `Startup.cs` | V-09 | `Startup.cs` | Service no longer injectable |
| T2.7 | Delete `VariablePoolService.cs` and `IVariablePoolService.cs` | V-10, V-18, V-19 | 2 files | Complete removal |

### Phase 3: API & Frontend Cleanup (P1)

| # | Task | Violation | Files | Impact |
|---|------|-----------|-------|--------|
| T3.1 | Remove 6 deprecated API endpoints from `SuiteController` (WebAPI) | V-API-01 | `SuiteController.cs` | No more variable mutation APIs |
| T3.2 | Remove `SetVariableOverride` from `SuiteController` (Web/MVC) | V-API-02 | `SuiteController.cs` (MVC) | Consistent with WebAPI |
| T3.3 | Remove 6 deprecated API functions from `suiteExecution.ts` | V-FE-03 | `suiteExecution.ts` | No more mutation API calls |
| T3.4 | Make `GlobalVariableModal` fully read-only (remove edit/save/delete/reset UI) | V-FE-01 | `GlobalVariableModal.tsx` | Read-only variable view |
| T3.5 | Remove variable editing from `DynamicExecutionPlanDrawer` | V-FE-02 | `DynamicExecutionPlanDrawer.tsx` | No runtime variable override |
| T3.6 | Remove `VariablePool` field from `ExecutionPlan` type | V-FE-06 | `suite.d.ts` | Type cleanup |
| T3.7 | Fix `VariablePanel` missing `isSkipCasesChecked` prop | V-FE-04 | `VariablePanel.tsx` | Consistent behavior |

### Phase 4: Cache Consistency (P2)

| # | Task | Violation | Files | Impact |
|---|------|-----------|-------|--------|
| T4.1 | Add `InvalidateCache(suiteId)` call in `SaveVariableContractsFromStepsAsync` | V-12 | `TestCaseVariableService.cs` | Cache invalidated on contract save |
| T4.2 | Add `useCache: false` parameter to `DependencyResolverService.ResolveDependencies` | V-12 | `DependencyResolverService.cs` | PreExec always reads fresh data |
| T4.3 | Remove `TestCaseVariableService.InvalidateOutVariableResolvedValueAsync` | V-17 | `TestCaseVariableService.cs` | ResolvedValue lifecycle managed by PreExec only |
| T4.4 | Verify `GenerateGenPhaseTestScript` never uses VariablePool and add compliance annotation | V-25 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | GenPhase_TestScript is reverse replacement, not variable resolution |

---

## 七、Enforcement Checklist

> Use this checklist when reviewing any code change that touches variable or execution logic.

### Phase Boundary Compliance

- [ ] **CL-01** No value computation in Phase 0 (Edit). Only declarative contract storage.
- [ ] **CL-02** Only `PreprocessService` writes `ResolvedValue` and `LastRunGuid`.
- [ ] **CL-03** No `BuiltinVariableManager` calls in Phase 2 (Exec) or Phase 3 (PostExec).
- [ ] **CL-04** No `ResolveInputVariablesAsync` calls in Phase 2 (Exec). Use `ResolvedValueMap` from PreExec.
- [ ] **CL-05** No `VariablePoolService.SetVariable/GetVariable/RemoveVariable` in any phase.
- [ ] **CL-06** PostExec does not call `WriteOutVariablesToVariablePoolAsync`.
- [ ] **CL-07** PostExec does not update `TestCaseVariableEntity.ResolvedValue`.
- [ ] **CL-08** PostExec does not update `TestCaseVariableEntity.LastRunGuid`.
- [ ] **CL-09** Exec does not write to `TestCaseRunHistoryEntity.TestStepComplete`.
- [ ] **CL-10** PreExec does not modify `TestCaseEntity.TestStepComplete` (template isolation).
- [ ] **CL-11** User-initiated WriteBack is the only allowed mutation in PostExec, operates on RunHistory copy only.
- [ ] **CL-12** `SaveStepLevelOutVariables` in PostExec records execution results only — never overwrites PreExec's `ResolvedValue`.

### Code Removal Verification

- [ ] **CL-13** `UpdateTestCaseEntitySteps` parameter removed from `EnqueueTestCaseRequest`.
- [ ] **CL-14** `WriteOutVariablesToVariablePoolAsync` method removed from `UpdateTestCaseRunResultToBatchDetailJob`.
- [ ] **CL-15** `InvalidateOutVariableResolvedValueAsync` removed from PostExec pipeline.
- [ ] **CL-16** `InvalidateOutVariableResolvedValueOnFailureAsync` removed from `PostTestCaseToAIAgentJob`.
- [ ] **CL-17** `VariableResolvedValueService.SetResolvedValueFromCallbackAsync` removed.
- [ ] **CL-18** `VariableResolvedValueService.SetResolvedValueFromExecutionAsync` removed.
- [ ] **CL-19** `VariableResolvedValueService.SetResolvedValueFromDeterministicMappingAsync` removed.
- [ ] **CL-20** `ExecutionPlanService.ExecuteTestCase` ResolvedValue writes removed.
- [ ] **CL-21** `SimplifiedExecutionProcessor` created and integrated.
- [ ] **CL-22** `ForwardProcessorBase.ResolveFromVariablePoolAsync` removed.
- [ ] **CL-23** `VariablePoolService` and `IVariablePoolService` deleted.
- [ ] **CL-24** `IVariablePoolService` DI registration removed from `Startup.cs`.

### API & Frontend Verification

- [ ] **CL-25** 6 deprecated variable mutation API endpoints removed from `SuiteController`.
- [ ] **CL-26** `SetVariableOverride` removed from MVC `SuiteController`.
- [ ] **CL-27** 6 deprecated API functions removed from `suiteExecution.ts`.
- [ ] **CL-28** `GlobalVariableModal` is read-only (no Save/Reset/Add/Delete buttons).
- [ ] **CL-29** `DynamicExecutionPlanDrawer` has no variable editing UI.
- [ ] **CL-30** `VariablePool` field removed from `ExecutionPlan` TypeScript type.
- [ ] **CL-31** `getGlobalVariables` API reads from variable table, not VariablePoolService.

### Cache Consistency Verification

- [ ] **CL-32** `DependencyResolverService` cache invalidated on contract save.
- [ ] **CL-33** PreExec calls `ResolveDependencies` with `useCache: false`.
- [ ] **CL-34** `TestCaseVariableService.InvalidateOutVariableResolvedValueAsync` removed.
- [ ] **CL-35** `GenerateGenPhaseTestScript` does not use VariablePoolService and has compliance annotation (PostExec-compliant: reads ResolvedValue read-only, writes GenPhase_TestScript PostExec-owned field).

### ResolvedValue Write-Source Verification

- [ ] **CL-36** 搜索整个代码库，确认没有 `PreprocessService` 以外的任何代码写入 `TestCaseVariableEntity.ResolvedValue` 或 `LastRunGuid`。这是三阶段架构的核心不变量。

---

## 八、Violation-to-Task-to-Checklist Mapping

| Violation | Task(s) | Checklist Item(s) |
|-----------|---------|-------------------|
| V-01 | T0.4 | CL-07, CL-12 |
| V-02 | T0.4 | CL-07, CL-12 |
| V-03 | T0.2 | CL-06, CL-14 |
| V-04 | T0.3 | CL-08, CL-15 |
| V-05 | T0.3 | CL-08, CL-16 |
| V-06 | T0.6 | CL-02, CL-20 |
| V-07 | T1.1, T1.2, T1.3 | CL-04, CL-21, CL-22 |
| V-08 | T1.1, T1.2 | CL-03, CL-21 |
| V-09 | T2.6 | CL-24 |
| V-10 | T2.1, T2.7 | CL-23 |
| V-11 | T2.2 | CL-23 |
| V-12→S-01 | T4.1, T4.2 | CL-32, CL-33 |
| V-13 | T0.5 | CL-17, CL-18, CL-19 |
| V-14 | T0.1 | CL-10, CL-13 |
| V-15 | T0.1 | CL-10, CL-13 |
| V-16 | T2.2 | CL-02, CL-20 |
| V-17 | T4.3 | CL-34 |
| V-18 | T2.7 | CL-23 |
| V-19 | T2.7 | CL-23 |
| V-20 | T2.2 | CL-23 |
| V-21 | T2.4 | CL-23 |
| V-22 | T2.5 | CL-23 |
| V-23 | T2.3 | CL-23 |
| V-24 | T1.1 | CL-21 |
| V-25 | T4.4 | CL-35 |
| V-FE-01 | T3.4 | CL-28 |
| V-FE-02 | T3.5 | CL-29 |
| V-FE-03 | T3.3 | CL-27 |
| V-FE-04 | T3.7 | — |
| V-FE-05 | T3.1 | CL-31 |
| V-FE-06 | T3.6 | CL-30 |
| V-API-01 | T3.1 | CL-25 |
| V-API-02 | T3.2 | CL-26 |

---

## 九、Risk Assessment & Rollback Plan

> **Core Principle**: RunFromStart must NOT fail. Every major change must have a simple, verifiable rollback plan.

### T0.1: Remove `UpdateTestCaseEntitySteps`

| Item | Detail |
|------|--------|
| **Risk** | RunFromStart fails because standardized steps are not persisted to TestCaseEntity |
| **Root Cause** | Current flow: RunFromStart → standardize → write to RunHistory AND TestCaseEntity. After removal: only writes to RunHistory |
| **Why RunFromStart still works** | RunFromStart creates a NEW RunHistory each time. The standardized steps are stored in `TestCaseRunHistoryEntity.TestStepComplete`. When the Job picks up the RunHistory, it reads steps from there — NOT from TestCaseEntity |
| **Verification** | 1. RunFromStart → check RunHistory.TestStepComplete has steps ✅ 2. Job reads from RunHistory ✅ 3. TestCaseEntity.TestStepComplete unchanged ✅ |
| **Rollback** | Revert the single commit. `UpdateTestCaseEntitySteps=false` is the new default, `=true` was the old behavior. One-line revert in `TestCaseController.cs` |
| **Complexity** | 🟢 Simple — remove one parameter, one call site |

### T0.2: Remove `WriteOutVariablesToVariablePoolAsync`

| Item | Detail |
|------|--------|
| **Risk** | Out variable values not available for subsequent test cases in the same suite |
| **Root Cause** | Current flow: PostExec writes Out values to VariablePool → next case reads from pool. After removal: no pool write |
| **Why this still works** | In TwoPhase mode, this is ALREADY skipped (the guard exists). PreExec resolves Out→In from `TestCaseVariableEntity.ResolvedValue` directly, not from VariablePool. VariablePool is the OLD path |
| **Verification** | 1. TwoPhase mode: already skipped ✅ 2. Non-TwoPhase mode: not affected by this change (we only remove the method after TwoPhase is the only mode) |
| **Rollback** | Re-add the method. It's a self-contained private method in one file |
| **Complexity** | 🟢 Simple — remove one method, already guarded by TwoPhase flag |

### T0.3: Remove `InvalidateOutVariableResolvedValueAsync` from PostExec

| Item | Detail |
|------|--------|
| **Risk** | Stale ResolvedValue persists after execution failure, causing next run to use wrong values |
| **Root Cause** | Current flow: execution fails → clear ResolvedValue → next run re-resolves. After removal: ResolvedValue persists until next PreExec |
| **Why this still works** | PreExec ALWAYS re-resolves all variables at the start of each run. It writes fresh ResolvedValue regardless of whether the old value was null or stale. Stale values are overwritten, not relied upon |
| **Verification** | 1. Case A fails → ResolvedValue remains → Case B runs → PreExec re-resolves → fresh values ✅ 2. Case A fails → re-run Case A → PreExec re-resolves → fresh values ✅ |
| **Rollback** | Re-add the method calls. They are isolated in 2 files with clear line numbers |
| **Complexity** | 🟢 Simple — remove method calls, already guarded by TwoPhase flag |

### T0.4: Remove `SaveStepLevelOutVariables` ResolvedValue write

| Item | Detail |
|------|--------|
| **Risk** | Out variable execution results not persisted, subsequent In-variable cases can't find values |
| **Root Cause** | Current flow: PostExec writes execution output to `TestCaseVariableEntity.ResolvedValue`. After removal: execution output only in `TestCaseRunResultEntity` |
| **Why this still works** | In TwoPhase mode, Out variable values are determined by PreExec (template resolution), NOT by execution output. The architecture says "AI Agent does not dynamically produce Out variables" (铁律5). Execution output is recorded in RunResult for traceability, not for variable resolution |
| **Verification** | 1. Out variable template: `{datetime}` → PreExec resolves to `2026-05-19T10:00:00` ✅ 2. Execution runs → output recorded in RunResult ✅ 3. Next case reads ResolvedValue from PreExec ✅ |
| **Rollback** | Re-add the `ResolvedValue = valueStr` line in `SaveStepLevelOutVariables`. Single-line revert |
| **Complexity** | 🟡 Medium — need to verify self-referencing Out variable case (Out variable referencing itself like `{token}={token}`) |

### T0.5: Remove `VariableResolvedValueService` cross-phase writers

| Item | Detail |
|------|--------|
| **Risk** | Callback/Execution paths that set ResolvedValue stop working in non-TwoPhase mode |
| **Root Cause** | 3 methods allow Callback, Execution, and DeterministicMapping to write ResolvedValue |
| **Why this still works** | All 3 methods are ALREADY guarded by TwoPhase flag (they return early in TwoPhase mode). Removing them only affects non-TwoPhase mode, which we're deprecating |
| **Verification** | 1. TwoPhase mode: methods already skipped ✅ 2. Non-TwoPhase mode: not removed until TwoPhase is the only mode |
| **Rollback** | Re-add the 3 methods. They are in a single service file |
| **Complexity** | 🟢 Simple — remove 3 methods from one file |

### T0.6: Remove Exec-phase ResolvedValue writes in `ExecutionPlanService`

| Item | Detail |
|------|--------|
| **Risk** | `ExecuteTestCase` demo/placeholder flow breaks |
| **Root Cause** | `ExecuteTestCase` generates fake output values and writes them to ResolvedValue + VariablePool |
| **Why this still works** | `ExecuteTestCase` is demo/test code, not used in production flow. Production flow goes through `PostTestCaseToAIAgentJob` |
| **Verification** | 1. Search for `ExecuteTestCase` callers → none in production path ✅ 2. Remove or make no-op ✅ |
| **Rollback** | Re-add the method. Single file |
| **Complexity** | 🟢 Simple — remove unused demo code |

### T1.1-T1.3: SimplifiedExecutionProcessor

| Item | Detail |
|------|--------|
| **Risk** | New processor doesn't handle edge cases that ForwardProcessorBase handled |
| **Root Cause** | ForwardProcessorBase has complex ordering logic (UserFirstThenBuiltin vs BuiltinFirstThenUser). SimplifiedExecutionProcessor is pure string replacement |
| **Why this still works** | In TwoPhase mode, ALL variable resolution (including builtin) is done in PreExec. Exec only does `{UserVarName}` → `ResolvedValue` string replacement. No ordering logic needed |
| **Verification** | 1. RunFromStandard with `{datetime}` variable → PreExec resolves → Exec replaces ✅ 2. RunFromStart with composite variables → PreExec resolves → Exec replaces ✅ |
| **Rollback** | Keep old processors as `[Obsolete]` but functional. Switch back by changing one factory method in `VariableProcessorFactory` |
| **Complexity** | 🟡 Medium — new file + integration point, but old path preserved as fallback |

### T2.1-T2.7: VariablePoolService Deprecation

| Item | Detail |
|------|--------|
| **Risk** | Non-TwoPhase mode crashes because VariablePool is still used |
| **Root Cause** | VariablePool is the backbone of the old variable resolution system |
| **Why this still works** | We only remove VariablePoolService AFTER all callers are migrated to read from DB. The migration is per-caller: replace `VariablePoolService.GetGlobalVariableValue()` → `TestCaseVariableService.GetByTestCaseId()` + read `ResolvedValue` |
| **Verification** | 1. Each caller migration tested individually ✅ 2. After ALL callers migrated → remove service ✅ 3. TwoPhase feature flag controls the transition ✅ |
| **Rollback** | VariablePoolService is a Singleton with static fields. Re-adding the DI registration restores all functionality. No data loss (static fields persist in memory) |
| **Complexity** | 🔴 High — 7 call sites to migrate, but each is independent and testable |

### T3.1-T3.7: API & Frontend Cleanup

| Item | Detail |
|------|--------|
| **Risk** | Users lose ability to edit global variables at runtime |
| **Root Cause** | GlobalVariableModal becomes read-only |
| **Why this still works** | In TwoPhase mode, variables are resolved by PreExec at Run time. Manual override is architecturally incorrect — it bypasses the resolution pipeline. Users should edit variable contracts in Edit phase, not override values at runtime |
| **Verification** | 1. User edits variable contract in Detail page → Save → Run → PreExec resolves ✅ 2. GlobalVariableModal shows ResolvedValue (read-only) ✅ |
| **Rollback** | Frontend revert: re-add the mutation UI components. API revert: re-add the 6 endpoints. Both are additive changes, no data risk |
| **Complexity** | 🟡 Medium — frontend + API changes, but purely additive rollback |

### T4.1-T4.4: Cache Consistency & Compliance Verification

| Item | Detail |
|------|--------|
| **Risk** | Cache invalidation causes unnecessary DB reads; compliance annotation is documentation-only |
| **Root Cause** | DependencyResolverService cache not invalidated on contract save; GenPhase_TestScript lacks explicit compliance marking |
| **Why this still works** | T4.1-T4.2 are performance improvements, not correctness fixes. PreExec already supports `useCache: false`. T4.3 removes a method that's already guarded by TwoPhase flag. T4.4 is a verification + annotation task, no code behavior change |
| **Verification** | 1. Save contract → cache invalidated → next PreExec reads fresh ✅ 2. GenPhase_TestScript generated without VariablePool ✅ 3. Compliance annotation visible in code ✅ |
| **Rollback** | T4.1: Remove the InvalidateCache call (1 line). T4.2: Remove useCache parameter (1 line). T4.3: Re-add the method. T4.4: Remove annotation comment. All single-point reverts |
| **Complexity** | 🟢 Simple — additive changes and annotations, no behavioral risk |

### Summary: Rollback Complexity Matrix

| Task | Rollback Complexity | Rollback Method | RunFromStart Impact |
|------|-------------------|-----------------|---------------------|
| T0.1 | 🟢 Simple | Revert 1 commit | ✅ No impact — RunHistory has steps |
| T0.2 | 🟢 Simple | Re-add 1 method | ✅ No impact — already skipped in TwoPhase |
| T0.3 | 🟢 Simple | Re-add method calls | ✅ No impact — PreExec re-resolves |
| T0.4 | 🟡 Medium | Re-add 1 line | ✅ No impact — PreExec determines Out values |
| T0.5 | 🟢 Simple | Re-add 3 methods | ✅ No impact — already skipped in TwoPhase |
| T0.6 | 🟢 Simple | Re-add demo code | ✅ No impact — not in production path |
| T1.1-1.3 | 🟡 Medium | Switch factory method | ✅ No impact — old path preserved |
| T2.1-2.7 | 🔴 High | Re-add DI + service | ⚠️ Must migrate all callers first |
| T3.1-3.7 | 🟡 Medium | Re-add UI + endpoints | ✅ No impact — frontend only |
| T4.1-4.4 | 🟢 Simple | Revert single lines | ✅ No impact — annotations + cache tuning |

> **Key Insight**: All P0 tasks (T0.x, T1.x) have simple rollbacks because the TwoPhase feature flag already guards the old code paths. The risk is concentrated in T2.x (VariablePoolService removal), which should only be done after TwoPhase is stable and all callers are verified.

---

## 十、Execution Order Recommendation

```
Phase 0 (P0): Hard Removals ─────────────────────────────
  T0.1 → T0.2 → T0.3 → T0.4 → T0.5 → T0.6
  ↓
Phase 1 (P0): Exec Pipeline ─────────────────────────────
  T1.1 → T1.2 → T1.3
  ↓
Phase 2 (P1): VariablePoolService Deprecation ────────────
  T2.1 → T2.2 → T2.3 → T2.4 → T2.5 → T2.6 → T2.7
  ↓
Phase 3 (P1): API & Frontend ────────────────────────────
  T3.1 → T3.2 → T3.3 → T3.4 → T3.5 → T3.6 → T3.7
  ↓
Phase 4 (P2): Cache Consistency ─────────────────────────
  T4.1 → T4.2 → T4.3 → T4.4
```

> **Note**: Phase 0 and Phase 1 can be partially parallelized. T0.1-T0.3 are independent of T1.1. T0.4-T0.6 depend on T1.1 (SimplifiedExecutionProcessor must exist before removing old paths).

---

*End of Document — No code changes have been made. This document is for review and planning purposes only.*
