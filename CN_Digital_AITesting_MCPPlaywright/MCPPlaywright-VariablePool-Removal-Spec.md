# MCPPlaywright VariablePool Removal Spec

> Version: 1.0 | Date: 2026-05-19 | Status: Review
> Parent: [MCPPlaywright-Master-Spec.md](./MCPPlaywright-Master-Spec.md) — Wave 1

---

## 1. Context & Problem

### 1.1 Current State

`VariablePoolService` (759 lines) is an in-memory variable store using `ConcurrentDictionary<string, string>` with:
- Suite-scoped keys (`suiteId_variableName`)
- 30-second cache (`_globalVariablesCache`)
- UserTemp variable support (debug mode)
- Static fields that persist for process lifetime but are lost on restart

It is injected into or manually instantiated by **10 backend classes**, exposed via **9 API endpoints**, and consumed by **6 frontend API functions** and **2 UI components**.

### 1.2 Why Change

VariablePoolService is the root cause of **18 of 33** architecture violations:

| Problem | Violations |
|---------|-----------|
| VariablePool still registered in DI | V-09 |
| VariablePool methods still callable | V-10 |
| ExecutionPlanService uses VariablePool | V-11, V-16, V-20 |
| Exec writes ResolvedValue via VariablePool | V-06 |
| Exec resolves from VariablePool | V-07 |
| LockVariableReplacementService uses VariablePool | V-21 |
| PostTestCaseToAIAgentJob uses VariablePool | V-22 |
| TestCaseVariableManager uses VariablePool | V-23 |
| PostExec writes to VariablePool | V-03 |
| VariablePool static fields never cleaned | V-18 |
| VariablePool 30-second cache stale | V-19 |
| Frontend mutation UI + deprecated APIs | V-FE-01~V-FE-06, V-API-01, V-API-02 |

### 1.3 Target State

```
Storage:  TestCaseVariableEntity.ResolvedValue (DB)
Writer:   PreprocessService (PreExec only)
Identity: LastRunGuid
Transfer: ResolvedValueMap (request-scoped)

VariablePoolService: DELETED (759 lines → 0)
IVariablePoolService: DELETED
SuiteIsolatedKey: DELETED
```

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage | Category | Migration |
|---|------|------|-------|----------|-----------|
| CS-01 | `ExecutionPlanService.cs` | L42,59 | `_variablePoolService` field | Injection | Remove field + constructors |
| CS-02 | `ExecutionPlanService.cs` | L46 | `new VariablePoolService()` | Default ctor | Remove default ctor |
| CS-03 | `ExecutionPlanService.cs` | L173 | `GetAllVariables(suiteId)` | Read | Remove from ExecutionPlan return |
| CS-04 | `ExecutionPlanService.cs` | L336 | `GetGlobalVariables(suiteId)` | Read | Read from TestCaseVariableService |
| CS-05 | `ExecutionPlanService.cs` | L407 | `GetGlobalVariableValue(...)` | Read | Read ResolvedValue from DB |
| CS-06 | `ExecutionPlanService.cs` | L457 | `SetVariable(...)` | Write | Remove — Exec is pure consumer |
| CS-07 | `ExecutionPlanService.cs` | L511-512 | `GetAllVariables(suiteId)` | Read | Remove VariablePoolStatus |
| CS-08 | `ExecutionPlanService.cs` | L536-539 | `SetVariableOverride(...)` | Write | Remove method |
| CS-09 | `ExecutionPlanService.cs` | L552-555 | `ClearSuiteVariables(...)` | Write | Remove method |
| CS-10 | `ExecutionPlanService.cs` | L574-576 | `GetGlobalVariables(suiteId)` | Read | Read from DB |
| CS-11 | `ExecutionPlanService.cs` | L593-596 | `SaveGlobalVariables(...)` | Write | Remove method |
| CS-12 | `ExecutionPlanService.cs` | L611-614 | `ResetGlobalVariables(...)` | Write | Remove method |
| CS-13 | `ExecutionPlanService.cs` | L631-634 | `DeleteGlobalVariable(...)` | Write | Remove method |
| CS-14 | `ExecutionPlanService.cs` | L652-654 | `HasSetVariables(suiteId)` | Read | Query DB |
| CS-15 | `ExecutionPlanService.cs` | L727 | `SetVariable(...)` | Write | Remove |
| CS-16 | `ExecutionPlanService.cs` | L744 | `GetGlobalVariableValue(...)` | Read | Read ResolvedValue |
| CS-17 | `ForwardProcessorBase.cs` | L199,204 | `new VariablePoolService()` + `GetGlobalVariableValue(...)` | Read | Use ResolvedValueMap |
| CS-18 | `TestCaseExecutionService.cs` | L179,185 | `VariablePoolService` field | Injection | Remove field |
| CS-19 | `TestCaseExecutionService.cs` | L352 | `GetGlobalVariableValue(...)` | Read | Read ResolvedValue |
| CS-20 | `LockVariableReplacementService.cs` | L18,29 | `_variablePoolService` field | Injection | Remove field + ctor param |
| CS-21 | `LockVariableReplacementService.cs` | L157 | `GetGlobalVariableValue(...)` | Read | Read ResolvedValue |
| CS-22 | `TestCaseVariableManager.cs` | L1079,1083 | `new VariablePoolService()` + `GetGlobalVariableValue(...)` | Read | Read ResolvedValue |
| CS-23 | `TestCaseVariableService.cs` | L295,328,330 | `IVariablePoolService` param + pool sync | Read+Write | Remove param + sync block |
| CS-24 | `PreprocessService.cs` | L79,95 | `_variablePoolService` field | Injection | Remove field + ctor param |
| CS-25 | `PostTestCaseToAIAgentJob.cs` | L52 | `new VariablePoolService()` | Manual | Remove instantiation |
| CS-26 | `Startup.cs` | L85 | `AddSingleton<IVariablePoolService, VariablePoolService>()` | DI | Remove registration |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Line | Action |
|---|----------|--------|------------|------|--------|
| API-01 | `/Suite/SetVariableOverride` | POST | WebAPI SuiteController | L575 | Remove |
| API-02 | `/Suite/ResetVariableOverrides` | POST | WebAPI SuiteController | L612 | Remove |
| API-03 | `/Suite/AddGlobalVariable` | POST | WebAPI SuiteController | L649 | Remove |
| API-04 | `/Suite/SaveGlobalVariable` | POST | WebAPI SuiteController | L1119 | Remove |
| API-05 | `/Suite/ResetGlobalVariables` | POST | WebAPI SuiteController | L765 | Remove |
| API-06 | `/Suite/DeleteGlobalVariable` | POST | WebAPI SuiteController | L1217 | Remove |
| API-07 | `/Suite/DeleteGlobalVariableByParam` | POST | WebAPI SuiteController | L1315 | Remove |
| API-08 | `/Suite/HasSetVariables` | GET | WebAPI SuiteController | L1426 | Rewrite to DB query |
| API-09 | `/Suite/GetGlobalVariables` | GET | WebAPI SuiteController | L1069 | Rewrite to DB query |
| API-10 | `/Suite/SetVariableOverrideJson` | POST | MVC SuiteController | L102 | Remove |
| API-11 | `/Suite/ClearSuiteVariables` | call | MVC SuiteController | L125 | Remove call |

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| FE-01 | `suiteExecution.ts` | L20 | `setVariableOverride` | Remove function |
| FE-02 | `suiteExecution.ts` | L28 | `resetVariableOverrides` | Remove function |
| FE-03 | `suiteExecution.ts` | L36 | `addGlobalVariable` | Remove function |
| FE-04 | `suiteExecution.ts` | L44 | `saveGlobalVariable` | Remove function |
| FE-05 | `suiteExecution.ts` | L50 | `resetGlobalVariables` | Remove function |
| FE-06 | `suiteExecution.ts` | L56 | `deleteGlobalVariable` | Remove function |
| FE-07 | `GlobalVariableModal.tsx` | L5 | Import mutation functions | Remove imports |
| FE-08 | `GlobalVariableModal.tsx` | L65-131 | Mutation handlers | Remove all |
| FE-09 | `GlobalVariableModal.tsx` | L184-260 | Editable UI elements | Make read-only |
| FE-10 | `DynamicExecutionPlanDrawer.tsx` | L4 | Import setVariableOverride | Remove import |
| FE-11 | `DynamicExecutionPlanDrawer.tsx` | L83-100 | handleSaveVariable | Remove handler |
| FE-12 | `DynamicExecutionPlanDrawer.tsx` | L263 | getPoolValue (VariablePool) | Remove, use ResolvedValue |
| FE-13 | `DynamicExecutionPlanDrawer.tsx` | L400 | executionPlan.VariablePool | Remove VariablePool usage |
| FE-14 | `suite.d.ts` | L188 | VariablePool field | Remove field |
| FE-15 | `VariablePanel.tsx` | L33-37 | Missing isSkipCasesChecked | Add prop |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| T-01 | `VariablePassingTests.cs` | Rewrite: VariablePool → ResolvedValue assertions |

---

## 3. Phased Migration Plan

### Phase P1-A1: No-Op Writes (P0 — Safety Switch)

**Goal**: All VariablePoolService write methods become no-op (log + return). Zero behavior change in TwoPhase mode.

**Changes**:

| File | Method | Change |
|------|--------|--------|
| `VariablePoolService.cs` | `SetVariable` | Log warning + return (already `[Obsolete]`) |
| `VariablePoolService.cs` | `SaveGlobalVariable` | Log warning + return |
| `VariablePoolService.cs` | `SaveGlobalVariables` | Log warning + return |
| `VariablePoolService.cs` | `ResetGlobalVariables` | Log warning + return |
| `VariablePoolService.cs` | `DeleteGlobalVariable` | Log warning + return |
| `ExecutionPlanService.cs` | `SetVariableOverride` | Log warning + return |
| `ExecutionPlanService.cs` | `ClearSuiteVariables` | Log warning + return |

**Verification**:
- [ ] `SetVariable` logs warning and returns without writing
- [ ] `SaveGlobalVariable` logs warning and returns without writing
- [ ] TwoPhase mode: no behavior change (already skipped)
- [ ] Non-TwoPhase mode: writes silently dropped, PreExec still writes ResolvedValue to DB

**Rollback**: Revert single commit. Methods become functional again.

**RunFromStart Impact**: ✅ None. PreExec writes ResolvedValue to DB independently.

---

### Phase P1-A2: Migrate Read Call Sites (P0 — Core Migration)

**Goal**: Every `GetGlobalVariableValue` / `GetGlobalVariables` / `GetAllVariables` call replaced with direct DB read.

**Migration per call site**:

| Call Site | Current | Replacement |
|-----------|---------|-------------|
| CS-04 | `_variablePoolService.GetGlobalVariables(suiteId)` | `_testCaseVariableService.GetBySuiteId(suiteId)` → aggregate Out vars |
| CS-05 | `_variablePoolService.GetGlobalVariableValue(...)` | `_testCaseVariableService.GetByTestCaseId()` → read `ResolvedValue` |
| CS-10 | `_variablePoolService.GetGlobalVariables(suiteId)` | `_testCaseVariableService.GetBySuiteId(suiteId)` → filter Out vars |
| CS-14 | `_variablePoolService.HasSetVariables(suiteId)` | `_testCaseVariableService.GetBySuiteId(suiteId)` → check ResolvedValue |
| CS-16 | `_variablePoolService.GetGlobalVariableValue(...)` | `_testCaseVariableService.GetByTestCaseId()` → read `ResolvedValue` |
| CS-17 | `variablePoolService.GetGlobalVariableValue(...)` | Read from `ResolvedValueMap` passed from PreExec |
| CS-19 | `_variablePoolService.GetGlobalVariableValue(...)` | `_variableService.GetByTestCaseId()` → read `ResolvedValue` |
| CS-21 | `_variablePoolService.GetGlobalVariableValue(...)` | `_testCaseVariableService.GetBySuiteId()` → read `ResolvedValue` |
| CS-22 | `variablePoolService.GetGlobalVariableValue(...)` | Read `ResolvedValue` from `TestCaseVariableEntity` |
| CS-23 | `variablePoolService.GetGlobalVariables()` + `SetVariable()` | Remove entire pool sync block |

**Key Replacement Pattern**:

```csharp
// BEFORE
string value = await _variablePoolService.GetGlobalVariableValue(
    variable.UserVarName, suiteId, testCaseId, isLockScript);

// AFTER
var variable = variables.FirstOrDefault(v =>
    v.UserVarName == userVarName &&
    v.ContractType == VariableContractTypeEnum.Out);
string value = variable?.ResolvedValue ?? variable?.OriginalValue;
```

**Also remove in this phase**:
- CS-06, CS-15: `SetVariable` calls in Exec (already no-op from P1-A1, now remove code)
- CS-03, CS-07: `GetAllVariables` for VariablePoolStatus (remove VariablePoolStatus class)
- CS-08, CS-09, CS-11, CS-12, CS-13: Write methods in ExecutionPlanService (already no-op, now remove code)

**Verification**:
- [ ] `ExecutionPlanService.GetExecutionPlan` reads Out vars from DB
- [ ] `ExecutionPlanService.ExecuteTestCase` reads In vars from DB ResolvedValue
- [ ] `ExecutionPlanService.HasSetVariables` queries DB
- [ ] `ExecutionPlanService.GetGlobalVariables` queries DB
- [ ] `ForwardProcessorBase.ResolveFromVariablePoolAsync` removed
- [ ] `TestCaseExecutionService.GetInputVariables` reads ResolvedValue from DB
- [ ] `LockVariableReplacementService.BuildInputVariables` reads ResolvedValue from DB
- [ ] `TestCaseVariableManager.GetVariableValuesFromPoolAsync` reads ResolvedValue from DB
- [ ] `TestCaseVariableService.SaveVariableContracts` no longer syncs VariablePool

**Rollback**: Each call site migration is independent. Revert per-file commit.

**RunFromStart Impact**: ✅ None. PreExec writes ResolvedValue to DB before Exec reads it.

---

### Phase P1-A3: Delete VariablePoolService + Interface (P0 — Remove Dead Code)

**Goal**: Delete the 759-line service and its interface. No remaining references.

**Changes**:

| File | Action |
|------|--------|
| `VariablePoolService.cs` | Delete |
| `IVariablePoolService.cs` | Delete |
| `ExecutionPlanService.cs` | Remove `_variablePoolService` field + constructors |
| `PreprocessService.cs` | Remove `_variablePoolService` field + constructor param |
| `LockVariableReplacementService.cs` | Remove `_variablePoolService` field + constructor param |
| `TestCaseVariableService.cs` | Remove `IVariablePoolService` param from `SaveVariableContracts` |
| `TestCaseVariableBLL.cs` | Remove `IVariablePoolService` param from `SaveVariableContracts` |
| `TestCaseExecutionService.cs` | Remove `_variablePoolService` field |
| `PostTestCaseToAIAgentJob.cs` | Remove `new VariablePoolService()` instantiation |
| `Startup.cs` | Remove `AddSingleton<IVariablePoolService, VariablePoolService>()` |
| `SuiteIsolatedKey` class | Delete |
| `VariablePoolStatus` class | Delete |

**Verification**:
- [ ] `VariablePoolService.cs` deleted
- [ ] `IVariablePoolService.cs` deleted
- [ ] No compilation errors
- [ ] DI container starts without VariablePoolService registration
- [ ] All constructors updated (no IVariablePoolService param)

**Rollback**: Re-add DI registration in `Startup.cs`. Static fields persist in memory during process lifetime, so re-registration restores functionality immediately.

**RunFromStart Impact**: ✅ None. All VariablePool reads already replaced in P1-A2.

---

### Phase P1-A4: Remove Deprecated API Endpoints (P1)

**Goal**: Remove all VariablePool-dependent API endpoints. Rewrite 2 read endpoints to query DB.

**Remove**:

| Endpoint | Controller | Param Classes to Remove |
|----------|------------|------------------------|
| `SetVariableOverride` | WebAPI | `SetVariableOverrideParam` |
| `ResetVariableOverrides` | WebAPI | `ResetVariableOverridesParam` |
| `AddGlobalVariable` | WebAPI | `AddGlobalVariableParam` |
| `SaveGlobalVariable` | WebAPI | — |
| `ResetGlobalVariables` | WebAPI | — |
| `DeleteGlobalVariable` | WebAPI | `DeleteGlobalVariableParam` |
| `DeleteGlobalVariableByParam` | WebAPI | — |
| `SetVariableOverrideJson` | MVC | — |
| `ClearSuiteVariables` call | MVC | — |

**Rewrite**:

| Endpoint | New Implementation |
|----------|-------------------|
| `GetGlobalVariables` | Query `TestCaseVariableService.GetBySuiteId(suiteId)` → return Out vars with ResolvedValue |
| `HasSetVariables` | Query `TestCaseVariableService.GetBySuiteId(suiteId)` → check if any Out var has ResolvedValue |

**Verification**:
- [ ] 7 mutation endpoints return 404
- [ ] `GetGlobalVariables` returns data from DB
- [ ] `HasSetVariables` queries DB
- [ ] No frontend calls to removed endpoints cause errors

**Rollback**: Re-add endpoints. Additive change, no data risk.

**RunFromStart Impact**: ✅ None. RunFromStart doesn't call these endpoints.

---

### Phase P1-A5: Frontend Cleanup (P1)

**Goal**: Remove all VariablePool-related code from frontend.

**Changes**:

| File | Action |
|------|--------|
| `suiteExecution.ts` | Remove 6 deprecated functions (FE-01~FE-06) |
| `GlobalVariableModal.tsx` | Remove mutation handlers + editable UI → fully read-only |
| `DynamicExecutionPlanDrawer.tsx` | Remove `setVariableOverride` + variable editing + VariablePool usage |
| `suite.d.ts` | Remove `VariablePool` field from `ExecutionPlan` type |
| `VariablePanel.tsx` | Add `isSkipCasesChecked` prop |

**Verification**:
- [ ] `suiteExecution.ts` has 0 deprecated functions
- [ ] `GlobalVariableModal` is fully read-only
- [ ] `DynamicExecutionPlanDrawer` has no variable editing
- [ ] `ExecutionPlan` type has no `VariablePool` field
- [ ] No console errors on variable-related pages

**Rollback**: Re-add UI components and API functions. Purely additive, no data risk.

**RunFromStart Impact**: ✅ None. Frontend changes don't affect RunFromStart.

---

### Phase P1-A6: Rewrite Tests (P2)

**Goal**: Replace VariablePool-based tests with DB-based ResolvedValue tests.

**Changes**:

| File | Action |
|------|--------|
| `VariablePassingTests.cs` | Rewrite: remove VariablePoolService, test ResolvedValue via PreprocessService |

**New test pattern**:

```csharp
// BEFORE
_variablePoolService.SetVariable("testVariable", expectedValue, suiteId);
string value = _variablePoolService.GetVariable("testVariable", suiteId);

// AFTER
await preprocessService.PreprocessAsync(testCaseId, suiteId, runGuid);
var variable = await variableService.GetByTestCaseId(testCaseId, suiteId);
variable.First(v => v.UserVarName == "testVariable").ResolvedValue.Should().Be(expectedValue);
```

**Verification**:
- [ ] `VariablePassingTests` uses PreprocessService + DB assertions
- [ ] No VariablePoolService references in test code
- [ ] All tests pass

**Rollback**: Revert test file. No production impact.

**RunFromStart Impact**: ✅ None. Tests don't affect production.

---

## 4. Execution Order & Dependencies

```
P1-A1 (No-Op Writes) ─── safety switch, deploy first
     │
     ▼
P1-A2 (Migrate Reads) ─── core migration, 26 call sites
     │
     ▼
P1-A3 (Delete Service) ─── remove 759 lines, only after A2 complete
     │
     ├──────────────────────┐
     ▼                      ▼
P1-A4 (Remove APIs)    P1-A5 (Frontend)
     │                      │
     └──────────┬───────────┘
                ▼
          P1-A6 (Rewrite Tests)
```

- P1-A1 must be first (safety switch)
- P1-A2 must complete before P1-A3 (can't delete while still reading)
- P1-A4 and P1-A5 can run in parallel after P1-A3
- P1-A6 is last (after production code is stable)

---

## 5. Risk Matrix

| Phase | Risk | Why Safe | Rollback | Complexity |
|-------|------|----------|----------|------------|
| P1-A1 | Writes silently dropped | TwoPhase already skips; PreExec writes to DB | Revert 1 commit | 🟢 Simple |
| P1-A2 | Read returns different value | Same data (ResolvedValue), different source | Revert per-file | 🟡 Medium |
| P1-A3 | Compilation errors | All references removed in A2 | Re-add DI registration | 🟢 Simple |
| P1-A4 | API 404 for existing callers | Frontend updated in A5 | Re-add endpoints | 🟢 Simple |
| P1-A5 | UI missing features | Read-only is the target state | Re-add UI components | 🟢 Simple |
| P1-A6 | Test failures | Tests don't affect production | Revert test file | 🟢 Simple |

---

## 6. Verification Checklist

### P1-A1 Verification
- [ ] All write methods log warning and return
- [ ] TwoPhase mode: no behavior change
- [ ] Non-TwoPhase mode: writes dropped, PreExec still works

### P1-A2 Verification
- [ ] All 10 read call sites migrated to DB
- [ ] ExecutionPlanService has no `_variablePoolService` reads
- [ ] ForwardProcessorBase has no VariablePool references
- [ ] TestCaseExecutionService reads ResolvedValue from DB
- [ ] LockVariableReplacementService reads ResolvedValue from DB
- [ ] TestCaseVariableManager reads ResolvedValue from DB
- [ ] TestCaseVariableService.SaveVariableContracts no pool sync

### P1-A3 Verification
- [ ] VariablePoolService.cs deleted
- [ ] IVariablePoolService.cs deleted
- [ ] No compilation errors
- [ ] DI container starts correctly

### P1-A4 Verification
- [ ] 7 mutation endpoints removed
- [ ] GetGlobalVariables returns DB data
- [ ] HasSetVariables queries DB

### P1-A5 Verification
- [ ] 6 deprecated API functions removed
- [ ] GlobalVariableModal is read-only
- [ ] DynamicExecutionPlanDrawer has no editing
- [ ] VariablePool field removed from ExecutionPlan type

### P1-A6 Verification
- [ ] VariablePassingTests rewritten
- [ ] No VariablePoolService in test code
- [ ] All tests pass

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `VariablePoolService.cs` | A1 | Write methods → no-op |
| `ExecutionPlanService.cs` | A1, A2, A3 | No-op → migrate reads → remove field |
| `ForwardProcessorBase.cs` | A2 | Remove ResolveFromVariablePoolAsync |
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
| `suiteExecution.ts` | A5 | Remove 6 functions |
| `GlobalVariableModal.tsx` | A5 | Make read-only |
| `DynamicExecutionPlanDrawer.tsx` | A5 | Remove editing + VariablePool |
| `suite.d.ts` | A5 | Remove VariablePool field |
| `VariablePanel.tsx` | A5 | Add isSkipCasesChecked |
| `VariablePassingTests.cs` | A6 | Rewrite |

### Deleted

| File | Phase |
|------|-------|
| `VariablePoolService.cs` | A3 |
| `IVariablePoolService.cs` | A3 |

---

*End of Document — Status: Review*
