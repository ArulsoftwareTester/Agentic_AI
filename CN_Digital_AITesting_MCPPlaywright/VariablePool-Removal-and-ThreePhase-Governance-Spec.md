# OpenSpec: VariablePool Removal & Three-Phase Architecture Governance

> Version: 1.0 | Date: 2026-05-19 | Status: Spec — No Code Changes

---

# Part A: Remove VariablePool — Complete Closed-Loop Spec

## A1. Problem Statement

VariablePoolService is the root cause of 14+ architecture violations. It creates a parallel in-memory variable store that conflicts with the DB-backed `TestCaseVariableEntity.ResolvedValue` model.

| Problem | Impact |
|---------|--------|
| Two sources of truth (DB + memory) | Data inconsistency, stale reads |
| Multi-writer across phases | PreExec/Exec/PostExec all write, race conditions |
| Process-level static state | Lost on server restart, no persistence |
| 30-second cache layer | Stale data served to callers |
| UserTemp concept | Bypasses contract model, untestable |
| 759 lines of code | Dead weight, all replaced by ResolvedValue |

## A2. Target Model (After Removal)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Variable Value: Single Source of Truth                                     │
│                                                                             │
│  Storage:  TestCaseVariableEntity.ResolvedValue (DB)                        │
│  Writer:   PreprocessService (PreExec only)                                 │
│  Identity: LastRunGuid                                                      │
│  Transfer: ResolvedValueMap (request-scoped, in-memory, per-run)            │
│                                                                             │
│  Exec:  reads ResolvedValue from DB (written by PreExec)                    │
│  PostExec: reads ResolvedValue (read-only), never writes                    │
└─────────────────────────────────────────────────────────────────────────────┘
```

## A3. Complete Call Site Inventory

### A3.1 Backend — Direct VariablePoolService Consumers

| # | File | Line | Usage | Category | Migration |
|---|------|------|-------|----------|-----------|
| CS-01 | `ExecutionPlanService.cs` | L42,59 | `_variablePoolService` field | Constructor injection | Remove field, remove from constructors |
| CS-02 | `ExecutionPlanService.cs` | L46 | `new VariablePoolService()` | Default constructor | Remove default constructor |
| CS-03 | `ExecutionPlanService.cs` | L173 | `GetAllVariables(suiteId)` | Read: VariablePool status | Remove `VariablePool` from `ExecutionPlan` return type |
| CS-04 | `ExecutionPlanService.cs` | L336 | `GetGlobalVariables(suiteId)` | Read: global vars for execution plan | Read from `TestCaseVariableService.GetBySuiteId` directly |
| CS-05 | `ExecutionPlanService.cs` | L407 | `GetGlobalVariableValue(...)` | Read: In-variable value resolution | Read `ResolvedValue` from `TestCaseVariableEntity` |
| CS-06 | `ExecutionPlanService.cs` | L457 | `SetVariable(...)` | Write: Exec output to pool | Remove — Exec is pure consumer |
| CS-07 | `ExecutionPlanService.cs` | L511-512 | `GetAllVariables(suiteId)` | Read: VariablePool status | Remove `VariablePoolStatus` class |
| CS-08 | `ExecutionPlanService.cs` | L536-539 | `SetVariableOverride(...)` | Write: user override | Remove method entirely |
| CS-09 | `ExecutionPlanService.cs` | L552-555 | `ClearSuiteVariables(...)` | Write: reset suite vars | Remove method entirely |
| CS-10 | `ExecutionPlanService.cs` | L574-576 | `GetGlobalVariables(suiteId)` | Read: delegate to pool | Read from DB directly |
| CS-11 | `ExecutionPlanService.cs` | L593-596 | `SaveGlobalVariables(...)` | Write: batch save | Remove method entirely |
| CS-12 | `ExecutionPlanService.cs` | L611-614 | `ResetGlobalVariables(...)` | Write: reset all | Remove method entirely |
| CS-13 | `ExecutionPlanService.cs` | L631-634 | `DeleteGlobalVariable(...)` | Write: delete var | Remove method entirely |
| CS-14 | `ExecutionPlanService.cs` | L652-654 | `HasSetVariables(suiteId)` | Read: check if vars exist | Query `TestCaseVariableService` directly |
| CS-15 | `ExecutionPlanService.cs` | L727 | `SetVariable(...)` | Write: UpdateExecutionPlan output | Remove — Exec is pure consumer |
| CS-16 | `ExecutionPlanService.cs` | L744 | `GetGlobalVariableValue(...)` | Read: UpdateExecutionPlan input | Read `ResolvedValue` from DB |
| CS-17 | `ForwardProcessorBase.cs` | L199,204 | `new VariablePoolService()` + `GetGlobalVariableValue(...)` | Read: resolve In vars in Exec | Replace with `ResolvedValue` from PreExec |
| CS-18 | `TestCaseExecutionService.cs` | L179,185 | `VariablePoolService` field + `GetGlobalVariableValue(...)` | Read: resolve In vars | Read `ResolvedValue` from DB |
| CS-19 | `TestCaseExecutionService.cs` | L352 | `GetGlobalVariableValue(...)` | Read: In-variable resolution | Read `ResolvedValue` from DB |
| CS-20 | `LockVariableReplacementService.cs` | L18,29 | `_variablePoolService` field | Constructor injection | Remove field, remove from constructors |
| CS-21 | `LockVariableReplacementService.cs` | L157 | `GetGlobalVariableValue(...)` | Read: Lock mode In-var resolution | Read `ResolvedValue` from DB |
| CS-22 | `TestCaseVariableManager.cs` | L1079,1083 | `new VariablePoolService()` + `GetGlobalVariableValue(...)` | Read: pool values | Read `ResolvedValue` from DB |
| CS-23 | `TestCaseVariableService.cs` | L295,328,330 | `IVariablePoolService` param + `GetGlobalVariables()` + `SetVariable()` | Read+Write: sync pool on save | Remove param, remove pool sync |
| CS-24 | `PreprocessService.cs` | L79,95 | `_variablePoolService` field | Constructor injection | Remove field, remove from constructors |
| CS-25 | `PostTestCaseToAIAgentJob.cs` | L52 | `new VariablePoolService()` | Manual instantiation | Remove, use DI or DB read |
| CS-26 | `Startup.cs` | L85 | `AddSingleton<IVariablePoolService, VariablePoolService>()` | DI registration | Remove registration |

### A3.2 Backend — API Endpoints That Use VariablePool (via ExecutionPlanService)

| # | Endpoint | Method | Controller | Line | Action |
|---|----------|--------|------------|------|--------|
| API-01 | `/Suite/SetVariableOverride` | POST | `SuiteController.cs` (WebAPI) | L575 | Remove endpoint |
| API-02 | `/Suite/ResetVariableOverrides` | POST | `SuiteController.cs` (WebAPI) | L612 | Remove endpoint |
| API-03 | `/Suite/AddGlobalVariable` | POST | `SuiteController.cs` (WebAPI) | L649 | Remove endpoint |
| API-04 | `/Suite/SaveGlobalVariable` | POST | `SuiteController.cs` (WebAPI) | L1119 | Remove endpoint |
| API-05 | `/Suite/ResetGlobalVariables` | POST | `SuiteController.cs` (WebAPI) | L765 | Remove endpoint |
| API-06 | `/Suite/DeleteGlobalVariable` | POST | `SuiteController.cs` (WebAPI) | L1217 | Remove endpoint |
| API-07 | `/Suite/DeleteGlobalVariableByParam` | POST | `SuiteController.cs` (WebAPI) | L1315 | Remove endpoint |
| API-08 | `/Suite/HasSetVariables` | GET | `SuiteController.cs` (WebAPI) | L1426 | Rewrite to query DB |
| API-09 | `/Suite/GetGlobalVariables` | GET | `SuiteController.cs` (WebAPI) | L1069 | Rewrite to query DB |
| API-10 | `/Suite/SetVariableOverrideJson` | POST | `SuiteController.cs` (MVC) | L102 | Remove endpoint |
| API-11 | `/Suite/ClearSuiteVariables` | (called from ResetGlobalVariables) | `SuiteController.cs` (MVC) | L125 | Remove call |

### A3.3 Frontend — API Consumers

| # | File | Line | API Function | Action |
|---|------|------|-------------|--------|
| FE-01 | `suiteExecution.ts` | L20 | `setVariableOverride` | Remove function |
| FE-02 | `suiteExecution.ts` | L28 | `resetVariableOverrides` | Remove function |
| FE-03 | `suiteExecution.ts` | L36 | `addGlobalVariable` | Remove function |
| FE-04 | `suiteExecution.ts` | L44 | `saveGlobalVariable` | Remove function |
| FE-05 | `suiteExecution.ts` | L50 | `resetGlobalVariables` | Remove function |
| FE-06 | `suiteExecution.ts` | L56 | `deleteGlobalVariable` | Remove function |

### A3.4 Frontend — UI Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| FE-07 | `GlobalVariableModal.tsx` | L5 | Import saveGlobalVariable, resetGlobalVariables, deleteGlobalVariable | Remove imports + mutation handlers |
| FE-08 | `GlobalVariableModal.tsx` | L65-131 | handleAddVariable, handleRemoveVariable, handleSave, handleReset | Remove all mutation handlers |
| FE-09 | `GlobalVariableModal.tsx` | L184-260 | Editable Input, Delete button, Save button, Reset button, Add button | Make fully read-only |
| FE-10 | `DynamicExecutionPlanDrawer.tsx` | L4 | Import setVariableOverride | Remove import |
| FE-11 | `DynamicExecutionPlanDrawer.tsx` | L83-100 | handleSaveVariable | Remove handler |
| FE-12 | `DynamicExecutionPlanDrawer.tsx` | L263 | `getPoolValue` (reads VariablePool) | Remove, use ResolvedValue |
| FE-13 | `DynamicExecutionPlanDrawer.tsx` | L400 | `executionPlan.VariablePool` | Remove VariablePool usage |
| FE-14 | `suite.d.ts` | L188 | `VariablePool?: Record<string, string>` | Remove field |
| FE-15 | `VariablePanel.tsx` | L33-37 | Missing `isSkipCasesChecked` prop | Add prop or simplify |

### A3.5 Test Files

| # | File | Action |
|---|------|--------|
| T-01 | `VariablePassingTests.cs` | Rewrite: replace VariablePool with DB-based ResolvedValue assertions |

## A4. Migration Strategy — Phase by Phase

### Phase A1: Make VariablePoolService Methods No-Op (Safe Deactivation)

**Goal**: All VariablePoolService write methods become no-op (log + return). Read methods still work for transition period.

**Changes**:

| File | Change |
|------|--------|
| `VariablePoolService.cs` | `SetVariable` → log + return (already `[Obsolete]`) |
| `VariablePoolService.cs` | `SaveGlobalVariable` → log + return |
| `VariablePoolService.cs` | `SaveGlobalVariables` → log + return |
| `VariablePoolService.cs` | `ResetGlobalVariables` → log + return |
| `VariablePoolService.cs` | `DeleteGlobalVariable` → log + return |
| `VariablePoolService.cs` | `SetVariableOverride` (in ExecutionPlanService) → log + return |
| `VariablePoolService.cs` | `ClearSuiteVariables` (in ExecutionPlanService) → log + return |

**Rollback**: Revert single commit. Methods become functional again.

**RunFromStart Impact**: ✅ None. TwoPhase mode already skips all these methods. Non-TwoPhase mode: writes become no-op, but PreExec writes ResolvedValue to DB, which is the correct source.

---

### Phase A2: Migrate Read Call Sites from VariablePool to DB

**Goal**: Every `GetGlobalVariableValue` / `GetGlobalVariables` / `GetAllVariables` call replaced with direct DB read.

**Migration per call site**:

| Call Site | Current | Replacement |
|-----------|---------|-------------|
| CS-04 (ExecutionPlanService.GetExecutionPlan) | `_variablePoolService.GetGlobalVariables(suiteId)` | `_testCaseVariableService.GetBySuiteId(suiteId)` → aggregate Out vars with ResolvedValue |
| CS-05 (ExecutionPlanService.ExecuteTestCase) | `_variablePoolService.GetGlobalVariableValue(...)` | `_testCaseVariableService.GetByTestCaseId(testCaseId, suiteId)` → read `ResolvedValue` |
| CS-10 (ExecutionPlanService.GetGlobalVariables delegate) | `_variablePoolService.GetGlobalVariables(suiteId)` | `_testCaseVariableService.GetBySuiteId(suiteId)` → filter Out vars |
| CS-14 (ExecutionPlanService.HasSetVariables) | `_variablePoolService.HasSetVariables(suiteId)` | `_testCaseVariableService.GetBySuiteId(suiteId)` → check if any Out var has ResolvedValue |
| CS-16 (ExecutionPlanService.UpdateExecutionPlan) | `_variablePoolService.GetGlobalVariableValue(...)` | `_testCaseVariableService.GetByTestCaseId(testCaseId, suiteId)` → read `ResolvedValue` |
| CS-17 (ForwardProcessorBase) | `variablePoolService.GetGlobalVariableValue(...)` | Read from `ResolvedValueMap` passed from PreExec |
| CS-19 (TestCaseExecutionService) | `_variablePoolService.GetGlobalVariableValue(...)` | `_variableService.GetByTestCaseId(testCaseId, suiteId)` → read `ResolvedValue` |
| CS-21 (LockVariableReplacementService) | `_variablePoolService.GetGlobalVariableValue(...)` | `_testCaseVariableService.GetBySuiteId(suiteId)` → read `ResolvedValue` |
| CS-22 (TestCaseVariableManager) | `variablePoolService.GetGlobalVariableValue(...)` | Read `ResolvedValue` from `TestCaseVariableEntity` directly |
| CS-23 (TestCaseVariableService.SaveVariableContracts) | `variablePoolService.GetGlobalVariables()` + `SetVariable()` | Remove entire pool sync block (already guarded by TwoPhase) |

**Key Pattern for Replacement**:

```csharp
// BEFORE (VariablePool)
string value = await _variablePoolService.GetGlobalVariableValue(
    variable.UserVarName, suiteId, testCaseId, isLockScript);

// AFTER (DB ResolvedValue)
var variable = variables.FirstOrDefault(v => 
    v.UserVarName == userVarName && 
    v.ContractType == VariableContractTypeEnum.Out);
string value = variable?.ResolvedValue ?? variable?.OriginalValue;
```

**Rollback**: Each call site migration is independent. Revert per-file commit.

**RunFromStart Impact**: ✅ None. PreExec writes ResolvedValue to DB before any Exec reads it.

---

### Phase A3: Remove VariablePoolService and Interface

**Goal**: Delete the 759-line service and its interface entirely.

**Changes**:

| File | Action |
|------|--------|
| `VariablePoolService.cs` | Delete file |
| `IVariablePoolService.cs` | Delete file |
| `ExecutionPlanService.cs` | Remove `_variablePoolService` field, remove constructors that take it |
| `PreprocessService.cs` | Remove `_variablePoolService` field, remove constructor param |
| `LockVariableReplacementService.cs` | Remove `_variablePoolService` field, remove constructor param |
| `TestCaseVariableService.cs` | Remove `IVariablePoolService` param from `SaveVariableContracts` |
| `TestCaseVariableBLL.cs` | Remove `IVariablePoolService` param from `SaveVariableContracts` |
| `TestCaseExecutionService.cs` | Remove `_variablePoolService` field |
| `PostTestCaseToAIAgentJob.cs` | Remove `new VariablePoolService()` instantiation |
| `Startup.cs` | Remove `AddSingleton<IVariablePoolService, VariablePoolService>()` |
| `ForwardProcessorBase.cs` | Remove `ResolveFromVariablePoolAsync` method |
| `VariablePoolStatus` class | Delete (if exists as separate class) |
| `GlobalVariableInfo` class | Keep but refactor — remove `Source=UserTemp` path |
| `SuiteIsolatedKey` class | Delete (only used by VariablePoolService) |

**Rollback**: Re-add DI registration in `Startup.cs`. Static fields in VariablePoolService persist in memory during process lifetime, so re-registration restores functionality immediately. No data loss risk.

**RunFromStart Impact**: ✅ None. All VariablePool reads already replaced in Phase A2.

---

### Phase A4: Remove Deprecated API Endpoints

**Goal**: Remove all 11 API endpoints that depend on VariablePool.

**Changes**:

| Endpoint | Controller | Action |
|----------|------------|--------|
| `SetVariableOverride` | WebAPI SuiteController | Remove |
| `ResetVariableOverrides` | WebAPI SuiteController | Remove |
| `AddGlobalVariable` | WebAPI SuiteController | Remove |
| `SaveGlobalVariable` | WebAPI SuiteController | Remove |
| `ResetGlobalVariables` | WebAPI SuiteController | Remove |
| `DeleteGlobalVariable` | WebAPI SuiteController | Remove |
| `DeleteGlobalVariableByParam` | WebAPI SuiteController | Remove |
| `SetVariableOverrideJson` | MVC SuiteController | Remove |
| `ClearSuiteVariables` call | MVC SuiteController | Remove |
| `HasSetVariables` | WebAPI SuiteController | Rewrite to query DB |
| `GetGlobalVariables` | WebAPI SuiteController | Rewrite to query DB |

**Keep and Rewrite**:

| Endpoint | New Implementation |
|----------|-------------------|
| `GetGlobalVariables` | Query `TestCaseVariableService.GetBySuiteId(suiteId)` → return Out vars with ResolvedValue |
| `HasSetVariables` | Query `TestCaseVariableService.GetBySuiteId(suiteId)` → check if any Out var has ResolvedValue |

**Param classes to remove**: `SetVariableOverrideParam`, `ResetVariableOverridesParam`, `AddGlobalVariableParam`, `DeleteGlobalVariableParam`

**Rollback**: Re-add endpoints. They are additive, no data risk.

**RunFromStart Impact**: ✅ None. RunFromStart doesn't call any of these endpoints.

---

### Phase A5: Frontend — Remove VariablePool Dependencies

**Goal**: Remove all VariablePool-related code from frontend.

**Changes**:

| File | Action |
|------|--------|
| `suiteExecution.ts` | Remove 6 deprecated functions (FE-01~FE-06) |
| `GlobalVariableModal.tsx` | Remove mutation handlers (handleSave, handleReset, handleRemoveVariable, handleAddVariable) |
| `GlobalVariableModal.tsx` | Remove editable Input, replace with read-only display |
| `GlobalVariableModal.tsx` | Remove Save/Reset/Add/Delete buttons |
| `GlobalVariableModal.tsx` | Remove `twoPhaseEnabled` guard logic (always read-only now) |
| `DynamicExecutionPlanDrawer.tsx` | Remove `setVariableOverride` import and `handleSaveVariable` |
| `DynamicExecutionPlanDrawer.tsx` | Remove variable editing UI |
| `DynamicExecutionPlanDrawer.tsx` | Remove `getPoolValue` function and `VariablePool` usage |
| `suite.d.ts` | Remove `VariablePool` field from `ExecutionPlan` type |
| `VariablePanel.tsx` | Add `isSkipCasesChecked` prop or simplify |

**Rollback**: Re-add UI components and API functions. Purely additive, no data risk.

**RunFromStart Impact**: ✅ None. Frontend changes don't affect RunFromStart.

---

### Phase A6: Rewrite Tests

**Goal**: Replace VariablePool-based tests with DB-based ResolvedValue tests.

**Changes**:

| File | Action |
|------|--------|
| `VariablePassingTests.cs` | Rewrite: remove VariablePoolService dependency, test ResolvedValue propagation via PreprocessService |

**New test pattern**:

```csharp
// BEFORE: Test VariablePool set/get
_variablePoolService.SetVariable("testVariable", expectedValue, suiteId);
string value = _variablePoolService.GetVariable("testVariable", suiteId);

// AFTER: Test ResolvedValue written by PreExec
await preprocessService.PreprocessAsync(testCaseId, suiteId, runGuid);
var variable = await variableService.GetByTestCaseId(testCaseId, suiteId);
variable.First(v => v.UserVarName == "testVariable").ResolvedValue.Should().Be(expectedValue);
```

**Rollback**: Revert test file. No production impact.

---

## A5. Execution Order & Dependencies

```
Phase A1: No-Op Writes ────────────────────────────────
  (safe, reversible, no behavior change in TwoPhase mode)
  ↓
Phase A2: Migrate Read Call Sites ──────────────────────
  CS-23 → CS-04 → CS-05 → CS-10 → CS-14 → CS-16
  CS-17 → CS-19 → CS-21 → CS-22
  (each call site is independent, can be done in parallel)
  ↓
Phase A3: Delete VariablePoolService + Interface ───────
  (only after ALL call sites migrated)
  ↓
Phase A4: Remove API Endpoints ────────────────────────
  (only after backend no longer uses VariablePool)
  ↓
Phase A5: Frontend Cleanup ────────────────────────────
  (only after API endpoints removed)
  ↓
Phase A6: Rewrite Tests ───────────────────────────────
  (last, after all production code is stable)
```

## A6. Risk Assessment & Rollback Plan

### Core Principle: RunFromStart Must NOT Fail

| Phase | Risk | Why RunFromStart Still Works | Rollback | Complexity |
|-------|------|------------------------------|----------|------------|
| A1 | Write methods become no-op | TwoPhase mode already skips them. PreExec writes ResolvedValue to DB | Revert 1 commit | 🟢 Simple |
| A2 | Read call sites return different values | PreExec writes ResolvedValue before Exec reads. Same data, different source | Revert per-file commit | 🟡 Medium |
| A3 | VariablePoolService deleted | All call sites already migrated in A2. No remaining references | Re-add DI registration + file | 🟢 Simple |
| A4 | API endpoints removed | RunFromStart doesn't call these endpoints | Re-add endpoints | 🟢 Simple |
| A5 | Frontend mutation UI removed | RunFromStart is backend-only | Re-add UI components | 🟢 Simple |
| A6 | Tests rewritten | Tests don't affect production | Revert test file | 🟢 Simple |

### Critical Path: A2 Migration Verification

For each call site in A2, verify:

1. **PreExec writes ResolvedValue** → `PreprocessService.PreprocessAsync` writes `ResolvedValue` to `TestCaseVariableEntity`
2. **Exec reads ResolvedValue** → New code reads from `TestCaseVariableEntity.ResolvedValue` instead of VariablePool
3. **Value is identical** → Same data, different source. VariablePool was just a cache of DB data.

### Edge Case: LockVariableReplacementService

`LockVariableReplacementService.GetGlobalVariableValue` has special logic:
- Lock mode: current case Out vars first, then other cases
- Normal mode: UserTemp > DB Out vars (excluding current case)

After migration:
- Lock mode: read `ResolvedValue` from `TestCaseVariableEntity`, current case first
- Normal mode: read `ResolvedValue` from `TestCaseVariableEntity` (no UserTemp concept)
- UserTemp is eliminated entirely — users edit variable contracts in Edit phase

### Edge Case: TestCaseVariableService.SaveVariableContracts

Current code (L328-330) syncs VariablePool on contract save in non-TwoPhase mode:

```csharp
if (!(GlobalContext.TwoPhaseVariableConfig?.Enabled ?? false))
{
    var globalVariables = await variablePoolService.GetGlobalVariables(suiteId);
    foreach (var globalVariable in globalVariables)
    {
        variablePoolService.SetVariable(globalVariable.UserVarName, globalVariable.Value, suiteId);
    }
}
```

After migration: Remove entire block. Contract save is Phase 0 (Edit), no pool sync needed.

## A7. Verification Checklist

### A7.1 Phase A1 Verification

- [ ] `SetVariable` logs warning and returns without writing
- [ ] `SaveGlobalVariable` logs warning and returns without writing
- [ ] `SaveGlobalVariables` logs warning and returns without writing
- [ ] `ResetGlobalVariables` logs warning and returns without writing
- [ ] `DeleteGlobalVariable` logs warning and returns without writing
- [ ] TwoPhase mode: no behavior change (already skipped)
- [ ] Non-TwoPhase mode: writes silently dropped, PreExec still writes ResolvedValue to DB

### A7.2 Phase A2 Verification

- [ ] `ExecutionPlanService.GetExecutionPlan` reads Out vars from DB
- [ ] `ExecutionPlanService.ExecuteTestCase` reads In vars from DB ResolvedValue
- [ ] `ExecutionPlanService.UpdateExecutionPlan` reads In vars from DB ResolvedValue
- [ ] `ExecutionPlanService.HasSetVariables` queries DB
- [ ] `ExecutionPlanService.GetGlobalVariables` queries DB
- [ ] `ForwardProcessorBase.ResolveFromVariablePoolAsync` removed
- [ ] `TestCaseExecutionService.GetInputVariables` reads ResolvedValue from DB
- [ ] `LockVariableReplacementService.BuildInputVariables` reads ResolvedValue from DB
- [ ] `TestCaseVariableManager.GetVariableValuesFromPoolAsync` reads ResolvedValue from DB
- [ ] `TestCaseVariableService.SaveVariableContracts` no longer syncs VariablePool

### A7.3 Phase A3 Verification

- [ ] `VariablePoolService.cs` deleted
- [ ] `IVariablePoolService.cs` deleted
- [ ] `SuiteIsolatedKey` class deleted
- [ ] No compilation errors (no remaining references)
- [ ] DI container starts without VariablePoolService registration
- [ ] All constructors updated (no IVariablePoolService param)

### A7.4 Phase A4 Verification

- [ ] 7 mutation endpoints return 404 (removed)
- [ ] `GetGlobalVariables` returns data from DB
- [ ] `HasSetVariables` queries DB
- [ ] No frontend calls to removed endpoints cause errors

### A7.5 Phase A5 Verification

- [ ] `suiteExecution.ts` has 0 deprecated functions
- [ ] `GlobalVariableModal` is fully read-only
- [ ] `DynamicExecutionPlanDrawer` has no variable editing
- [ ] `ExecutionPlan` type has no `VariablePool` field
- [ ] No console errors on variable-related pages

### A7.6 Phase A6 Verification

- [ ] `VariablePassingTests` uses PreprocessService + DB assertions
- [ ] No VariablePoolService references in test code
- [ ] All tests pass

## A8. Files Changed Summary

### Backend Files Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `VariablePoolService.cs` | A1, A3 | No-op → Delete |
| `IVariablePoolService.cs` | A3 | Delete |
| `ExecutionPlanService.cs` | A1, A2, A3 | Remove pool methods → migrate reads → remove field |
| `ForwardProcessorBase.cs` | A2 | Remove `ResolveFromVariablePoolAsync` |
| `TestCaseExecutionService.cs` | A2, A3 | Migrate reads → remove field |
| `LockVariableReplacementService.cs` | A2, A3 | Migrate reads → remove field |
| `TestCaseVariableManager.cs` | A2 | Migrate reads |
| `TestCaseVariableService.cs` | A2, A3 | Remove pool param |
| `TestCaseVariableBLL.cs` | A2, A3 | Remove pool param |
| `PreprocessService.cs` | A3 | Remove pool field |
| `PostTestCaseToAIAgentJob.cs` | A3 | Remove pool instantiation |
| `Startup.cs` | A3 | Remove DI registration |
| `SuiteController.cs` (WebAPI) | A4 | Remove 7 endpoints, rewrite 2 |
| `SuiteController.cs` (MVC) | A4 | Remove 2 endpoints |

### Frontend Files Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `suiteExecution.ts` | A5 | Remove 6 functions |
| `GlobalVariableModal.tsx` | A5 | Make read-only |
| `DynamicExecutionPlanDrawer.tsx` | A5 | Remove editing + VariablePool |
| `suite.d.ts` | A5 | Remove VariablePool field |
| `VariablePanel.tsx` | A5 | Add isSkipCasesChecked |

### Test Files Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `VariablePassingTests.cs` | A6 | Rewrite |

### Files Deleted

| File | Phase |
|------|-------|
| `VariablePoolService.cs` | A3 |
| `IVariablePoolService.cs` | A3 |

---

# Part B: Three-Phase Architecture Governance Spec

> Prerequisite: Part A completed. VariablePoolService fully removed.

## B1. Remaining Violations After VariablePool Removal

After Part A, the following violations from the Architecture Compliance Review remain:

| Violation | Severity | Description | Status After Part A |
|-----------|----------|-------------|---------------------|
| V-01 | 🔴 Critical | PostExec writes ResolvedValue via SaveStepLevelOutVariables | Still exists |
| V-02 | 🔴 Critical | PostExec auto-creates Out variables | Still exists |
| V-03 | 🔴 Critical | PostExec calls WriteOutVariablesToVariablePoolAsync | ✅ Resolved by Part A |
| V-04 | 🔴 Critical | PostExec calls InvalidateOutVariableResolvedValueAsync | Still exists |
| V-05 | 🔴 Critical | PostExec (PostTestCaseToAIAgentJob) calls InvalidateOutVariableResolvedValueOnFailureAsync | Still exists |
| V-06 | 🔴 Critical | Exec phase writes ResolvedValue via ExecutionPlanService | ✅ Resolved by Part A |
| V-07 | 🟡 Medium | Exec phase uses ResolveInputVariablesAsync (VariablePool) | ✅ Resolved by Part A |
| V-08 | 🟡 Medium | Exec phase uses BuiltinVariableManager | Still exists |
| V-09 | 🟡 Medium | VariablePoolService still registered in DI | ✅ Resolved by Part A |
| V-10 | 🟡 Medium | VariablePoolService methods still callable | ✅ Resolved by Part A |
| V-11 | 🟡 Medium | ExecutionPlanService uses VariablePoolService | ✅ Resolved by Part A |
| S-01 | 💡 Improvement | DependencyResolverService cache not invalidated | Still exists |
| V-13 | 🟡 Medium | VariableResolvedValueService cross-phase writers | Still exists |
| V-14 | 🟡 Medium | TestCaseEnqueueService has UpdateTestCaseEntitySteps path | Still exists |
| V-15 | 🟡 Medium | TestCaseController RunFromStart passes UpdateTestCaseEntitySteps=true | Still exists |
| V-16 | 🟡 Medium | ExecutionPlanService generates fake output values | ✅ Resolved by Part A |
| V-17 | 🟡 Medium | TestCaseVariableService.InvalidateOutVariableResolvedValueAsync | Still exists |
| V-18 | 🟢 Low | VariablePoolService static fields never cleaned | ✅ Resolved by Part A |
| V-19 | 🟢 Low | VariablePoolService 30-second cache | ✅ Resolved by Part A |
| V-20 | 🟢 Low | ExecutionPlanService default constructor creates new VariablePoolService | ✅ Resolved by Part A |
| V-21 | 🟢 Low | LockVariableReplacementService creates new VariablePoolService | ✅ Resolved by Part A |
| V-22 | 🟢 Low | PostTestCaseToAIAgentJob creates new VariablePoolService | ✅ Resolved by Part A |
| V-23 | 🟢 Low | TestCaseVariableManager uses VariablePoolService | ✅ Resolved by Part A |
| V-24 | 🟢 Low | SimplifiedExecutionProcessor not yet implemented | Still exists |
| V-25 | 💡 Improvement | GenPhase_TestScript compliance verification | Still exists |
| V-FE-01 | 🟡 Medium | GlobalVariableModal has edit/save/delete | ✅ Resolved by Part A |
| V-FE-02 | 🟡 Medium | DynamicExecutionPlanDrawer allows variable override | ✅ Resolved by Part A |
| V-FE-03 | 🟡 Medium | Deprecated API functions still used | ✅ Resolved by Part A |
| V-FE-04 | 🟢 Low | VariablePanel missing isSkipCasesChecked | ✅ Resolved by Part A |
| V-FE-05 | 🟢 Low | GlobalVariableModal fetches from VariablePool API | ✅ Resolved by Part A |
| V-FE-06 | 🟢 Low | ExecutionPlan type includes VariablePool field | ✅ Resolved by Part A |
| V-API-01 | 🟡 Medium | SuiteController exposes deprecated variable mutation endpoints | ✅ Resolved by Part A |
| V-API-02 | 🟡 Medium | SuiteController Web (MVC) also exposes SetVariableOverride | ✅ Resolved by Part A |

**Summary**: Part A resolves **18 out of 32** violations. **14 violations remain** for Part B (plus 2 improvements: S-01, V-25).

## B2. Remaining Violations Grouped by Theme

### Theme 1: PostExec Writes ResolvedValue (V-01, V-02, V-04, V-05, V-17)

All of these are about PostExec phase writing to `TestCaseVariableEntity.ResolvedValue` or `LastRunGuid`.

| Violation | File | Method |
|-----------|------|--------|
| V-01 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | `SaveStepLevelOutVariables` writes ResolvedValue |
| V-02 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Auto-creates Out variables + writes ResolvedValue |
| V-04 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | `InvalidateOutVariableResolvedValueAsync` clears ResolvedValue |
| V-05 | `PostTestCaseToAIAgentJob.cs` | `InvalidateOutVariableResolvedValueOnFailureAsync` clears ResolvedValue |
| V-17 | `TestCaseVariableService.cs` | `InvalidateOutVariableResolvedValueAsync` method exists |

**Remediation**: Remove all PostExec ResolvedValue writes. PreExec is the sole writer.

### Theme 2: Cross-Phase Writers (V-13)

| Violation | File | Method |
|-----------|------|--------|
| V-13 | `VariableResolvedValueService.cs` | `SetResolvedValueFromCallbackAsync`, `SetResolvedValueFromExecutionAsync`, `SetResolvedValueFromDeterministicMappingAsync` |

**Remediation**: Remove all three methods. PreprocessService is the sole writer.

### Theme 3: Template Isolation (V-14, V-15)

| Violation | File | Method |
|-----------|------|--------|
| V-14 | `TestCaseEnqueueService.cs` | `UpdateTestCaseEntitySteps` parameter |
| V-15 | `TestCaseController.cs` | `UpdateTestCaseEntitySteps = true` in RunFromStart |

**Remediation**: Remove `UpdateTestCaseEntitySteps` parameter. RunFromStart writes to RunHistory only.

### Theme 4: Exec Pipeline Simplification (V-08, V-24)

| Violation | File | Method |
|-----------|------|--------|
| V-08 | `ForwardProcessorBase.cs` | Uses `BuiltinVariableManager` in Exec |
| V-24 | (Does not exist) | `SimplifiedExecutionProcessor` not created |

**Remediation**: Create `SimplifiedExecutionProcessor` that only does `{UserVarName}` → `ResolvedValue` string replacement. No BuiltinVariableManager, no VariablePool.

### Theme 5: Cache & Compliance (S-01, V-25)

| Violation | File | Method |
|-----------|------|--------|
| S-01 | `DependencyResolverService.cs` | Cache not invalidated on contract save |
| V-25 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | GenPhase_TestScript compliance verification |

**Remediation**: Add cache invalidation + compliance annotation.

## B3. Migration Tasks

### Phase B1: PostExec ResolvedValue Write Removal (P0)

| # | Task | Violation | Files | Rollback |
|---|------|-----------|-------|----------|
| B1.1 | Remove `SaveStepLevelOutVariables` ResolvedValue write | V-01, V-02 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Re-add `ResolvedValue = valueStr` line |
| B1.2 | Remove `InvalidateOutVariableResolvedValueAsync` from PostExec | V-04 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Re-add method call |
| B1.3 | Remove `InvalidateOutVariableResolvedValueOnFailureAsync` | V-05 | `PostTestCaseToAIAgentJob.cs` | Re-add method call |
| B1.4 | Remove `InvalidateOutVariableResolvedValueAsync` method | V-17 | `TestCaseVariableService.cs` | Re-add method |
| B1.5 | Remove `VariableResolvedValueService` cross-phase writers | V-13 | `VariableResolvedValueService.cs` | Re-add 3 methods |

**RunFromStart Impact**: ✅ None. PreExec re-resolves all variables at the start of each run. Stale ResolvedValue is overwritten, not relied upon.

### Phase B2: Template Isolation (P0)

| # | Task | Violation | Files | Rollback |
|---|------|-----------|-------|----------|
| B2.1 | Remove `UpdateTestCaseEntitySteps` parameter | V-14, V-15 | `TestCaseEnqueueService.cs`, `TestCaseController.cs` | Revert 1 commit |

**RunFromStart Impact**: ✅ None. RunFromStart creates new RunHistory with standardized steps. Job reads from RunHistory, not TestCaseEntity.

**Verification**:
1. RunFromStart → check `TestCaseRunHistoryEntity.TestStepComplete` has steps ✅
2. Job reads from RunHistory ✅
3. `TestCaseEntity.TestStepComplete` unchanged ✅

### Phase B3: Exec Pipeline Simplification (P0)

| # | Task | Violation | Files | Rollback |
|---|------|-----------|-------|----------|
| B3.1 | Create `SimplifiedExecutionProcessor` | V-08, V-24 | New file | Keep old processors as `[Obsolete]` |
| B3.2 | Integrate `SimplifiedExecutionProcessor` into execution pipeline | V-08 | `PostTestCaseToAIAgentJob.cs` | Switch factory method |
| B3.3 | Mark old processors `[Obsolete]` | V-08 | `ForwardProcessorBase.cs`, 3 processor files | No removal, just annotation |

**RunFromStart Impact**: ✅ None. Old processors preserved as fallback.

### Phase B4: Cache & Compliance (P2)

| # | Task | Violation | Files | Rollback |
|---|------|-----------|-------|----------|
| B4.1 | Add `InvalidateCache(suiteId)` in `SaveVariableContractsFromStepsAsync` | S-01 | `TestCaseVariableService.cs` | Remove 1 line |
| B4.2 | Ensure PreExec calls `ResolveDependencies` with `useCache: false` | S-01 | `PreprocessService.cs` | Remove 1 param |
| B4.3 | Add compliance annotation to `GenerateGenPhaseTestScript` | V-25 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Remove comment |

**RunFromStart Impact**: ✅ None. Cache tuning and annotations only.

## B4. Execution Order

```
Phase B1: PostExec ResolvedValue Write Removal ─────────
  B1.1 → B1.2 → B1.3 → B1.4 → B1.5
  ↓
Phase B2: Template Isolation ───────────────────────────
  B2.1
  ↓
Phase B3: Exec Pipeline Simplification ─────────────────
  B3.1 → B3.2 → B3.3
  ↓
Phase B4: Cache & Compliance ───────────────────────────
  B4.1 → B4.2 → B4.3
```

## B5. Risk Assessment & Rollback Plan

| Phase | Risk | Why RunFromStart Still Works | Rollback | Complexity |
|-------|------|------------------------------|----------|------------|
| B1 | PostExec no longer writes ResolvedValue | PreExec re-resolves all variables at start of each run | Re-add lines/methods | 🟢 Simple |
| B2 | RunFromStart no longer writes to TestCaseEntity | Standardized steps stored in RunHistory, Job reads from there | Revert 1 commit | 🟢 Simple |
| B3 | New processor may miss edge cases | Old processors preserved as `[Obsolete]` fallback | Switch factory method | 🟡 Medium |
| B4 | Cache invalidation causes extra DB reads | Performance improvement, not correctness fix | Remove 1 line | 🟢 Simple |

## B6. Verification Checklist

### B6.1 Phase B1 Verification

- [ ] `SaveStepLevelOutVariables` does not write `TestCaseVariableEntity.ResolvedValue`
- [ ] `SaveStepLevelOutVariables` does not auto-create Out variables
- [ ] `InvalidateOutVariableResolvedValueAsync` removed from `UpdateTestCaseRunResultToBatchDetailJob`
- [ ] `InvalidateOutVariableResolvedValueOnFailureAsync` removed from `PostTestCaseToAIAgentJob`
- [ ] `InvalidateOutVariableResolvedValueAsync` method removed from `TestCaseVariableService`
- [ ] `SetResolvedValueFromCallbackAsync` removed from `VariableResolvedValueService`
- [ ] `SetResolvedValueFromExecutionAsync` removed from `VariableResolvedValueService`
- [ ] `SetResolvedValueFromDeterministicMappingAsync` removed from `VariableResolvedValueService`

### B6.2 Phase B2 Verification

- [ ] `UpdateTestCaseEntitySteps` parameter removed from `EnqueueTestCaseRequest`
- [ ] `TestCaseController.RunFromStart` no longer passes `UpdateTestCaseEntitySteps = true`
- [ ] RunFromStart creates RunHistory with standardized steps
- [ ] Job reads steps from RunHistory, not TestCaseEntity
- [ ] TestCaseEntity.TestStepComplete unchanged after RunFromStart

### B6.3 Phase B3 Verification

- [ ] `SimplifiedExecutionProcessor` created with pure `{UserVarName}` → `ResolvedValue` replacement
- [ ] No `BuiltinVariableManager` usage in `SimplifiedExecutionProcessor`
- [ ] No `VariablePoolService` usage in `SimplifiedExecutionProcessor`
- [ ] Old processors marked `[Obsolete]` but still functional
- [ ] Factory method can switch between new and old processors

### B6.4 Phase B4 Verification

- [ ] `DependencyResolverService` cache invalidated on contract save
- [ ] PreExec calls `ResolveDependencies` with `useCache: false`
- [ ] `GenerateGenPhaseTestScript` has compliance annotation
- [ ] `GenerateGenPhaseTestScript` does not use VariablePoolService

---

# Appendix: Overall Execution Timeline

```
Part A: Remove VariablePool ────────────────────────────
  A1 (No-Op Writes)     → A2 (Migrate Reads)
                        → A3 (Delete Service)
                        → A4 (Remove APIs)
                        → A5 (Frontend Cleanup)
                        → A6 (Rewrite Tests)
  ↓
Part B: Three-Phase Architecture Governance ─────────────
  B1 (PostExec Writes)  → B2 (Template Isolation)
                        → B3 (Exec Pipeline)
                        → B4 (Cache & Compliance)
```

**Part A resolves 18/32 violations. Part B resolves the remaining 14.**

**Total after both parts: 0 violations + 2 improvement suggestions (S-01, V-25).**

---

*End of Document — No code changes have been made. This document is for review and planning purposes only.*
