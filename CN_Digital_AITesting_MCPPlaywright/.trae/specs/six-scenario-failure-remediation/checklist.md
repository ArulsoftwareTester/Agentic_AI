# Checklist — Six-Scenario Failure Remediation

## Phase 1: P0 Critical Fixes

### Fix 1: RunGuid Unification + IsRunFromStart Flag
- [ ] `TestCaseHistoryEntity` has `bool IsRunFromStart` field (default false)
- [ ] `EnqueueTestCaseRequest` has `bool IsRunFromStart` property
- [ ] `CreateNewRunHistoryAsync` sets `IsRunFromStart` on entity
- [ ] `CreateNewRunHistoryAsync` no longer forwards `RunGuid` from request
- [ ] `UpdateExistingRunHistoryAsync` propagates `IsRunFromStart`
- [ ] Controller S1 sets `IsRunFromStart = true` instead of `RunGuid = "-1"` (L2387)
- [ ] Job uses `context.RunHistory.IsRunFromStart` instead of `RunGuid == "-1"` (L229)
- [ ] `RUN_FROM_START_SIGNAL` marked `[Obsolete]` in `StepClassificationHelper.cs`
- [ ] S1 RunFromStart: `IsRunFromStart=true` in DB, standardization triggers correctly
- [ ] S2 RunFromStandard: `IsRunFromStart=false`, RunGuid set after SaveForm
- [ ] S5 PartLock: RunGuid consistent across trace records

### Fix 2: S3 Batch Out-Variable Uniqueness Check
- [ ] `ValidateSuiteOutVariableUniquenessAsync` called before `SaveVariableContractsBatchAsync` (L1962)
- [ ] Duplicate Out variable names → `Tag=0` + error message
- [ ] Unique Out variables → proceeds normally

### Fix 3: screenName Format
- [x] Q1 confirmed: all Dify workflows use string format (`"Single"` / `"Batch"`)
- [x] Dify team fixed `RunLockedTestCase` workflow
- [x] No code change required

### Fix 4: PreExec RunBatchGuid Scoping
- [ ] `TestCaseHistoryEntity` has `string RunBatchGuid` field
- [ ] `EnqueueTestCaseRequest` has `string RunBatchGuid` property
- [ ] `CreateNewRunHistoryAsync` saves `RunBatchGuid` to entity
- [ ] `UpdateExistingRunHistoryAsync` propagates `RunBatchGuid`
- [ ] Controller S1 passes `RunBatchGuid = runBatchGuid` in enqueue request
- [ ] Controller S3 passes `RunBatchGuid = runBatchGuid` in `CreateOrUpdateRunHistoryBatchAsync`
- [ ] Job in-variable filter: `.Where(v => v.LastRunBatchGuid == runHistory.RunBatchGuid)` at L740
- [ ] Job out-variable filter: `.Where(v => v.LastRunBatchGuid == runHistory.RunBatchGuid)` at L851
- [ ] `LockVariableReplacementService` filter: `.Where(v => v.LastRunBatchGuid == runHistory.RunBatchGuid)` at L114
- [ ] Concurrent S3+S1: Case B from batch reads Case A's variable with correct RunBatchGuid
- [ ] Solo S1: variable resolution works normally (no regression)
- [ ] S4 LockRoute: variable filter matches current run's batch

### Fix 5: Running Case Guard
- [ ] Active-run query added in `EnqueueTestCaseAsync`
- [ ] Click "run" on running case → `Tag=0`, `DebugInfo` explains why
- [ ] Click "run" on finished case → proceeds normally
- [ ] S6 Monitor: no regression (API retained, scenario deprecated)

---

## Phase 2: P1 Lock Hardening & Robustness

### Fix 4(P2): Lock Route Variable Validation
- [ ] `ValidateReplacedVariablesAsync` method added to `LockVariableReplacementService`
- [ ] Method decodes Base64 scripts and checks for unresolved placeholders
- [ ] Returns `LockValidationResult` with `IsValid`, `ErrorMessage`, `Warnings`
- [ ] Validation called after `ReplaceVariablesInLockScriptsAsync` in Job LockRoute branch
- [ ] On validation failure: RunStatus=Finished, RunResult=Failure, PostResult with error, SaveForm, return
- [ ] ExecutionTrace updated with `validated: true`
- [ ] S4 with valid locked variables → validation passes → Dify submission proceeds
- [ ] S4 with unresolved placeholders → validation fails → marked Failed before Dify
- [ ] S4 with stale credentials → validation detects → fail-fast (no 400 from Dify)
- [ ] S4 validation exception → gracefully returns `IsValid=false` with exception message

### Fix 5(P2): Standardization Failure Propagation
- [ ] `StandardizeIfNeededAsync` return type changed from `void` to `bool`
- [ ] Error branch returns `false`, success end returns `true`
- [ ] Call site at L1954 captures return value and returns `Tag=0` on failure
- [ ] Job S1 backup restore: empty backup detected and logged as error
- [ ] S3 with one case failing standardization → entire batch returns `Tag=0`
- [ ] S3 with all cases standardized → proceeds normally (no regression)
- [ ] S1 standardization failure with empty backup → logs error, no silent continue
- [ ] S1 standardization failure with valid backup → backup restored successfully

### Fix 6(P2): lockedStepScript Base64 Normalization
- [ ] `SecurityHelper.IsBase64String` check added before `step["lockedStepScript"]` assignment at L1170
- [ ] Plaintext scripts → encoded with `SecurityHelper.Base64Encoded`
- [ ] Already-Base64 scripts → unchanged (no double-encoding)
- [ ] Encoding logged with step_no and TestCaseId
- [ ] S5 with plaintext TestScript → normalized to base64 before injection
- [ ] S5 with already-base64 TestScript → unchanged
- [ ] S2 (no locked steps) → `PopulateLockedStepScriptsAsync` not called (no regression)

---

## Phase 3: P2 Architecture Debt Reduction (Future)

### P3.1: Priority Semantics
- [ ] Q4 confirmed: Priority=1000 semantics documented
- [ ] Priority aligned across S1/S2/S3 or rationale documented

### P3.2: S1 Single Standardization
- [ ] Q5 analyzed: can Controller-layer standardization be removed?
- [ ] If yes: redundant Dify call removed, save 15-30s

### P3.3: CleanCurrentRunning
- [ ] Q7 confirmed: CleanCurrentRunning semantics documented
- [ ] Applied consistently across all scenarios

### P3.4: Topology Sort
- [ ] Warning logged when `DependencyResolverService` sort fails
- [ ] Optional: block execution with clear error

### P3.5: Configurable Timeout
- [ ] 30s timeout extracted to config key
- [ ] Different defaults per scenario (Lock/AI/Batch)

### P3.6: Batch EnvironmentId
- [ ] Per-case EnvironmentId compatibility validated in batch
- [ ] Warning or block when cases use different environments

### P3.7: Cross-Batch Concurrent Guard
- [ ] Running Guard extended to detect S3+S3 concurrent on same Case
- [ ] Second batch run blocked or queued