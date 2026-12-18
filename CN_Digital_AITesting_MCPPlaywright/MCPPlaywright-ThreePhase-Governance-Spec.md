# MCPPlaywright Three-Phase Governance Spec

> Version: 1.0 | Date: 2026-05-19 | Status: Review
> Parent: [MCPPlaywright-Master-Spec.md](./MCPPlaywright-Master-Spec.md) — Wave 2
> Prerequisite: [MCPPlaywright-VariablePool-Removal-Spec.md](./MCPPlaywright-VariablePool-Removal-Spec.md) — Wave 1 complete

---

## 1. Context & Problem

### 1.1 Current State

After Wave 1 (VariablePool removal), **14 of 32** architecture violations remain (plus **2 improvements**: S-01 cache tuning, V-25 compliance annotation). These violations are about **phase boundary enforcement** — the three-phase architecture (Edit → PreExec → Exec → PostExec) has clear data-flow rules, but the code still violates them.

### 1.2 Why Change

The remaining violations fall into 5 themes:

| Theme | Violations | Root Cause |
|-------|-----------|------------|
| PostExec writes ResolvedValue | V-01, V-02, V-04, V-05, V-17 | PostExec overwrites PreExec's values |
| Cross-phase writers | V-13 | Callback/Execution/DeterministicMapping write ResolvedValue |
| Template isolation | V-14, V-15 | RunFromStart overwrites TestCaseEntity.TestStepComplete |
| Exec pipeline complexity | V-08, V-24 | Exec still uses BuiltinVariableManager, SimplifiedExecutionProcessor not created |
| Cache & compliance | S-01 | DependencyResolverService cache stale |
| Improvement (not violation) | V-25 | GenPhase_TestScript lacks compliance annotation (read-only, no boundary violation) |

### 1.3 Target State

```
Phase 0 (Edit):   Only stores contracts. No value computation.
Phase 1 (PreExec): ONLY writer of ResolvedValue + LastRunGuid.
Phase 2 (Exec):   Pure consumer. Reads ResolvedValue, no writes.
Phase 3 (PostExec): Read-only for variables. Records results only.
```

---

## 2. Call Site Inventory

### 2.1 PostExec ResolvedValue Writers

| # | File | Line | Method | Violation | What It Does |
|---|------|------|--------|-----------|-------------|
| PW-01 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | L860-920 | `SaveStepLevelOutVariables` | V-01 | Writes `ResolvedValue = valueStr` |
| PW-02 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | L930-950 | Auto-create Out variables | V-02 | Creates new variable + writes ResolvedValue |
| PW-03 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | L142,283,364 | `InvalidateOutVariableResolvedValueAsync` | V-04 | Clears ResolvedValue + LastRunGuid |
| PW-04 | `PostTestCaseToAIAgentJob.cs` | L144,212,267,280,311 | `InvalidateOutVariableResolvedValueOnFailureAsync` | V-05 | Clears ResolvedValue on failure |
| PW-05 | `TestCaseVariableService.cs` | L618-651 | `InvalidateOutVariableResolvedValueAsync` | V-17 | SQL: SET ResolvedValue=NULL |

### 2.2 Cross-Phase Writers

| # | File | Line | Method | Violation |
|---|------|------|--------|-----------|
| CW-01 | `VariableResolvedValueService.cs` | L34-77 | `SetResolvedValueFromCallbackAsync` | V-13 |
| CW-02 | `VariableResolvedValueService.cs` | L94-115 | `SetResolvedValueFromExecutionAsync` | V-13 |
| CW-03 | `VariableResolvedValueService.cs` | L150-170 | `SetResolvedValueFromDeterministicMappingAsync` | V-13 |

### 2.3 Template Isolation Violations

| # | File | Line | Method | Violation |
|---|------|------|--------|-----------|
| TI-01 | `TestCaseEnqueueService.cs` | L265-280, L326-345 | `UpdateTestCaseEntitySteps` path | V-14 |
| TI-02 | `TestCaseController.cs` | L2425 | `UpdateTestCaseEntitySteps = true` | V-15 |

### 2.4 Exec Pipeline Complexity

| # | File | Line | Usage | Violation |
|---|------|------|-------|-----------|
| EP-01 | `ForwardProcessorBase.cs` | L64-68 | `BuiltinVariableManager` in Exec | V-08 |
| EP-02 | (Does not exist) | — | `SimplifiedExecutionProcessor` not created | V-24 |

### 2.5 Cache & Compliance

| # | File | Line | Issue | Violation |
|---|------|------|-------|-----------|
| CC-01 | `DependencyResolverService.cs` | L81-181 | Cache not invalidated on contract save | S-01 |
| CC-02 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | L182-186, L470-593 | GenPhase_TestScript lacks compliance annotation (read-only ResolvedValue → PostExec field, not a violation) | 💡 V-25 |

---

## 3. Phased Migration Plan

### Phase P2-B1: PostExec ResolvedValue Write Removal (P0)

**Goal**: Remove all PostExec writes to `TestCaseVariableEntity.ResolvedValue` and `LastRunGuid`. PreExec is the sole writer.

**Changes**:

| Task | File | Change | Rollback |
|------|------|--------|----------|
| B1.1 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Remove `ResolvedValue = valueStr` in `SaveStepLevelOutVariables` | Re-add line |
| B1.2 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Remove auto-create Out variables block | Re-add block |
| B1.3 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Remove `InvalidateOutVariableResolvedValueAsync` calls | Re-add calls |
| B1.4 | `PostTestCaseToAIAgentJob.cs` | Remove `InvalidateOutVariableResolvedValueOnFailureAsync` calls (5 locations) | Re-add calls |
| B1.5 | `TestCaseVariableService.cs` | Remove `InvalidateOutVariableResolvedValueAsync` method | Re-add method |
| B1.6 | `VariableResolvedValueService.cs` | Remove `SetResolvedValueFromCallbackAsync` | Re-add method |
| B1.7 | `VariableResolvedValueService.cs` | Remove `SetResolvedValueFromExecutionAsync` | Re-add method |
| B1.8 | `VariableResolvedValueService.cs` | Remove `SetResolvedValueFromDeterministicMappingAsync` | Re-add method |

**Verification**:
- [ ] `SaveStepLevelOutVariables` does not write `TestCaseVariableEntity.ResolvedValue`
- [ ] `SaveStepLevelOutVariables` does not auto-create Out variables
- [ ] `InvalidateOutVariableResolvedValueAsync` removed from `UpdateTestCaseRunResultToBatchDetailJob`
- [ ] `InvalidateOutVariableResolvedValueOnFailureAsync` removed from `PostTestCaseToAIAgentJob`
- [ ] `InvalidateOutVariableResolvedValueAsync` method removed from `TestCaseVariableService`
- [ ] `SetResolvedValueFromCallbackAsync` removed
- [ ] `SetResolvedValueFromExecutionAsync` removed
- [ ] `SetResolvedValueFromDeterministicMappingAsync` removed
- [ ] RunFromStart works end-to-end (PreExec re-resolves all variables)
- [ ] BatchRun works end-to-end

**Rollback**: Each task is a single-method or single-line revert. All changes are in 4 files with clear line numbers.

**RunFromStart Impact**: ✅ None. PreExec ALWAYS re-resolves all variables at the start of each run. Stale ResolvedValue is overwritten, not relied upon.

**Why this is safe**:
- Case A fails → ResolvedValue remains → Case B runs → PreExec re-resolves → fresh values ✅
- Case A fails → re-run Case A → PreExec re-resolves → fresh values ✅
- Self-referencing Out variable (e.g., `{token}={token}`) → PreExec resolves in correct order ✅

---

### Phase P2-B2: Template Isolation (P0)

**Goal**: Remove `UpdateTestCaseEntitySteps` parameter. RunFromStart writes to RunHistory only, never to TestCaseEntity.

**Changes**:

| Task | File | Change | Rollback |
|------|------|--------|----------|
| B2.1 | `TestCaseEnqueueService.cs` | Remove `UpdateTestCaseEntitySteps` parameter from `EnqueueTestCaseRequest` | Revert 1 commit |
| B2.2 | `TestCaseEnqueueService.cs` | Remove `if (request.UpdateTestCaseEntitySteps)` block | Revert 1 commit |
| B2.3 | `TestCaseController.cs` | Remove `UpdateTestCaseEntitySteps = true` from RunFromStart | Revert 1 commit |

**Verification**:
- [ ] `UpdateTestCaseEntitySteps` parameter removed from `EnqueueTestCaseRequest`
- [ ] `TestCaseController.RunFromStart` no longer passes `UpdateTestCaseEntitySteps = true`
- [ ] RunFromStart creates RunHistory with standardized steps
- [ ] Job reads steps from RunHistory, not TestCaseEntity
- [ ] TestCaseEntity.TestStepComplete unchanged after RunFromStart

**Rollback**: Revert single commit. `UpdateTestCaseEntitySteps=false` is the new default, `=true` was the old behavior.

**RunFromStart Impact**: ✅ None. RunFromStart creates a NEW RunHistory each time. The standardized steps are stored in `TestCaseRunHistoryEntity.TestStepComplete`. When the Job picks up the RunHistory, it reads steps from there — NOT from TestCaseEntity.

**Data flow after change**:
```
RunFromStart → standardize steps → write to RunHistory.TestStepComplete
                                    (NOT to TestCaseEntity.TestStepComplete)
Job picks up RunHistory → reads TestStepComplete from RunHistory → executes
```

---

### Phase P2-B3: Exec Pipeline Simplification (P0)

**Goal**: Create `SimplifiedExecutionProcessor` that only does `{UserVarName}` → `ResolvedValue` string replacement. No BuiltinVariableManager, no dynamic resolution.

**Changes**:

| Task | File | Change | Rollback |
|------|------|--------|----------|
| B3.1 | New file: `SimplifiedExecutionProcessor.cs` | Create processor with pure string replacement | Delete file |
| B3.2 | `PostTestCaseToAIAgentJob.cs` | Integrate SimplifiedExecutionProcessor into execution pipeline | Switch factory method |
| B3.3 | `ForwardProcessorBase.cs` | Mark `ResolveFromVariablePoolAsync` as `[Obsolete]` (if not already removed in Wave 1) | No removal |
| B3.4 | `RunFromStandardProcessor.cs` | Mark as `[Obsolete]` | No removal |
| B3.5 | `LockModeProcessor.cs` | Mark as `[Obsolete]` | No removal |
| B3.6 | `RunFromStartProcessor.cs` | Mark as `[Obsolete]` | No removal |

**SimplifiedExecutionProcessor Design**:

```csharp
public class SimplifiedExecutionProcessor
{
    public string ReplaceVariables(string content, Dictionary<string, string> resolvedValueMap)
    {
        if (string.IsNullOrEmpty(content) || resolvedValueMap == null)
            return content;

        foreach (var kvp in resolvedValueMap.OrderByDescending(x => x.Key.Length))
        {
            content = content.Replace($"{{{kvp.Key}}}", kvp.Value ?? string.Empty);
        }
        return content;
    }
}
```

**Key differences from ForwardProcessorBase**:
- No `BuiltinVariableManager` (builtin resolved in PreExec)
- No `VariablePoolService` (removed in Wave 1)
- No `ResolveFromVariablePoolAsync` (removed in Wave 1)
- No replacement order logic (UserFirstThenBuiltin / BuiltinFirstThenUser)
- Pure `{UserVarName}` → `ResolvedValue` string replacement

**Verification**:
- [ ] `SimplifiedExecutionProcessor` created with pure string replacement
- [ ] No `BuiltinVariableManager` usage
- [ ] No `VariablePoolService` usage
- [ ] Old processors marked `[Obsolete]` but still functional
- [ ] Factory method can switch between new and old processors
- [ ] RunFromStandard with `{datetime}` variable → PreExec resolves → Exec replaces ✅
- [ ] RunFromStart with composite variables → PreExec resolves → Exec replaces ✅

**Rollback**: Switch factory method back to old processors. Old processors are preserved as `[Obsolete]` but functional.

**RunFromStart Impact**: ✅ None. Old path preserved as fallback.

---

### Phase P2-B4: Cache & Compliance (P2)

**Goal**: Ensure DependencyResolverService cache consistency (S-01 improvement) and add GenPhase_TestScript compliance annotation (V-25 improvement).

**Changes**:

| Task | File | Change | Rollback |
|------|------|--------|----------|
| B4.1 | `TestCaseVariableService.cs` | Add `DependencyResolverService.InvalidateCache(suiteId)` in `SaveVariableContractsFromStepsAsync` | Remove 1 line |
| B4.2 | `PreprocessService.cs` | Ensure PreExec calls `ResolveDependencies` with `useCache: false` | Remove 1 param |
| B4.3 | `UpdateTestCaseRunResultToBatchDetailJob.cs` | Add compliance annotation to `GenerateGenPhaseTestScript` | Remove comment |

**Compliance Annotation for GenPhase_TestScript**:

```csharp
// PostExec-compliant: reads ResolvedValue (read-only), writes GenPhase_TestScript (PostExec-owned field).
// GenPhase_TestScript is a reverse replacement result (concrete value → {UserVarName}),
// NOT variable resolution. Does NOT use VariablePoolService. Does NOT write ResolvedValue.
```

**Verification**:
- [ ] `DependencyResolverService` cache invalidated on contract save
- [ ] PreExec calls `ResolveDependencies` with `useCache: false`
- [ ] `GenerateGenPhaseTestScript` has compliance annotation
- [ ] `GenerateGenPhaseTestScript` does not use VariablePoolService

**Rollback**: Remove 1 line / 1 param / 1 comment. All single-point reverts.

**RunFromStart Impact**: ✅ None. Cache tuning and annotations only.

---

## 4. Execution Order & Dependencies

```
P2-B1 (PostExec Writes) ─── remove all ResolvedValue writes in PostExec
     │
     ├──→ P2-B2 (Template Isolation) ─── can start after B1.1-B1.3
     │         │
     │         └──→ P2-B3 (Exec Simplification) ─── depends on B1 complete
     │                   │
     │                   └──→ P2-B4 (Cache & Compliance) ─── independent, can run anytime
     │
     └──→ P2-B4 (Cache & Compliance) ─── independent, can run in parallel with B1
```

- B1 must start first (most critical violations)
- B2 can start after B1.1-B1.3 (doesn't depend on B1.4-B1.8)
- B3 depends on B1 complete (SimplifiedExecutionProcessor assumes PostExec is clean)
- B4 is independent (can run anytime, lowest priority)

---

## 5. Risk Matrix

| Phase | Risk | Why Safe | Rollback | Complexity |
|-------|------|----------|----------|------------|
| P2-B1 | Stale ResolvedValue after execution failure | PreExec re-resolves all variables at start of each run | Re-add lines/methods | 🟢 Simple |
| P2-B2 | RunFromStart fails because steps not in TestCaseEntity | Job reads from RunHistory, not TestCaseEntity | Revert 1 commit | 🟢 Simple |
| P2-B3 | New processor misses edge cases | Old processors preserved as `[Obsolete]` fallback | Switch factory method | 🟡 Medium |
| P2-B4 | Cache invalidation causes extra DB reads | Performance improvement, not correctness fix | Remove 1 line | 🟢 Simple |

---

## 6. Verification Checklist

### P2-B1 Verification
- [ ] `SaveStepLevelOutVariables` does not write `ResolvedValue`
- [ ] `SaveStepLevelOutVariables` does not auto-create Out variables
- [ ] `InvalidateOutVariableResolvedValueAsync` removed from PostExec pipeline
- [ ] `InvalidateOutVariableResolvedValueOnFailureAsync` removed from PostTestCaseToAIAgentJob
- [ ] `InvalidateOutVariableResolvedValueAsync` method removed from TestCaseVariableService
- [ ] `SetResolvedValueFromCallbackAsync` removed
- [ ] `SetResolvedValueFromExecutionAsync` removed
- [ ] `SetResolvedValueFromDeterministicMappingAsync` removed
- [ ] RunFromStart works end-to-end
- [ ] BatchRun works end-to-end

### P2-B2 Verification
- [ ] `UpdateTestCaseEntitySteps` parameter removed
- [ ] RunFromStart creates RunHistory with standardized steps
- [ ] Job reads from RunHistory
- [ ] TestCaseEntity.TestStepComplete unchanged

### P2-B3 Verification
- [ ] `SimplifiedExecutionProcessor` created
- [ ] No BuiltinVariableManager usage
- [ ] No VariablePoolService usage
- [ ] Old processors marked `[Obsolete]`
- [ ] Factory method switchable

### P2-B4 Verification
- [ ] Cache invalidated on contract save
- [ ] PreExec uses `useCache: false`
- [ ] GenPhase_TestScript has compliance annotation
- [ ] GenPhase_TestScript does not use VariablePoolService

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `UpdateTestCaseRunResultToBatchDetailJob.cs` | B1, B4 | Remove ResolvedValue writes + add annotation |
| `PostTestCaseToAIAgentJob.cs` | B1, B3 | Remove invalidate calls + integrate new processor |
| `TestCaseVariableService.cs` | B1, B4 | Remove method + add cache invalidation |
| `VariableResolvedValueService.cs` | B1 | Remove 3 cross-phase writers |
| `TestCaseEnqueueService.cs` | B2 | Remove UpdateTestCaseEntitySteps |
| `TestCaseController.cs` | B2 | Remove UpdateTestCaseEntitySteps = true |
| `PreprocessService.cs` | B4 | Ensure useCache: false |
| `ForwardProcessorBase.cs` | B3 | Mark [Obsolete] |
| `RunFromStandardProcessor.cs` | B3 | Mark [Obsolete] |
| `LockModeProcessor.cs` | B3 | Mark [Obsolete] |
| `RunFromStartProcessor.cs` | B3 | Mark [Obsolete] |

### Created

| File | Phase |
|------|-------|
| `SimplifiedExecutionProcessor.cs` | B3 |

---

*End of Document — Status: Review*
