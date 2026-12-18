# Tasks — Six-Scenario Failure Remediation

## Phase 1: P0 Critical Fixes (Fix 1~5)

### Fix 1: RunGuid Unification + IsRunFromStart Flag

- [ ] Task 1.1: Add `IsRunFromStart` field to `TestCaseHistoryEntity`
  - [ ] SubTask 1.1.1: Add `public bool IsRunFromStart { get; set; } = false;` after `RunGuid` property
  - [ ] SubTask 1.1.2: Add `public string RunBatchGuid { get; set; }` after `IsRunFromStart` (shared with Fix 4)
  - [ ] SubTask 1.1.3: Create EF Migration or manual ALTER TABLE (Q9 decision needed)

- [ ] Task 1.2: Add `IsRunFromStart` to `EnqueueTestCaseRequest`
  - [ ] SubTask 1.2.1: Add `public bool IsRunFromStart { get; set; }` property
  - [ ] SubTask 1.2.2: Add `public string RunBatchGuid { get; set; }` property (shared with Fix 4)

- [ ] Task 1.3: Forward `IsRunFromStart` in `CreateNewRunHistoryAsync`
  - [ ] SubTask 1.3.1: Add `runHistoryEntity.IsRunFromStart = request.IsRunFromStart`
  - [ ] SubTask 1.3.2: Remove `if (!string.IsNullOrEmpty(request.RunGuid)) runHistoryEntity.RunGuid = request.RunGuid;` block
  - [ ] SubTask 1.3.3: Save `RunBatchGuid` to entity (shared with Fix 4)

- [ ] Task 1.4: Propagate `IsRunFromStart` in `UpdateExistingRunHistoryAsync`
  - [ ] SubTask 1.4.1: Add `if (request.IsRunFromStart) item.IsRunFromStart = true;`
  - [ ] SubTask 1.4.2: Propagate `RunBatchGuid` (shared with Fix 4)

- [ ] Task 1.5: Replace magic value in Controller S1
  - [ ] SubTask 1.5.1: Replace `RunGuid = StepClassificationHelper.RUN_FROM_START_SIGNAL` with `IsRunFromStart = true` at L2387

- [ ] Task 1.6: Replace magic value in Job
  - [ ] SubTask 1.6.1: Replace `context.RunHistory.RunGuid == StepClassificationHelper.RUN_FROM_START_SIGNAL` with `context.RunHistory.IsRunFromStart` at L229

- [ ] Task 1.7: Mark `RUN_FROM_START_SIGNAL` as `[Obsolete]`
  - [ ] SubTask 1.7.1: Add `[Obsolete("Use IsRunFromStart flag instead")]` attribute

### Fix 2: S3 Batch Out-Variable Uniqueness Check

- [ ] Task 2.1: Insert validation call before `SaveVariableContractsBatchAsync`
  - [ ] SubTask 2.1.1: Add `ValidateSuiteOutVariableUniquenessAsync(suiteIdLong)` call at L1962
  - [ ] SubTask 2.1.2: Add early return with `Tag=0` + Message if check fails

### Fix 3: screenName Format (Q1 Confirmed — No Code Change)

- [x] Task 3.1: Confirmed — all Dify workflows use string format. Dify team fixed `RunLockedTestCase`. No action.

### Fix 4: PreExec RunBatchGuid Scoping

- [ ] Task 4.1: Entity field (completed in Task 1.1.2)

- [ ] Task 4.2: Request property (completed in Task 1.2.2)

- [ ] Task 4.3: Enqueue service save (completed in Tasks 1.3.3 + 1.4.2)

- [ ] Task 4.4: Pass `RunBatchGuid` in S1 Controller
  - [ ] SubTask 4.4.1: Add `RunBatchGuid = runBatchGuid` to S1's `EnqueueTestCaseRequest` at L2283

- [ ] Task 4.5: Pass `RunBatchGuid` in S3 Controller
  - [ ] SubTask 4.5.1: Add `string runBatchGuid` parameter to `CreateOrUpdateRunHistoryBatchAsync` signature
  - [ ] SubTask 4.5.2: Add `RunBatchGuid = runBatchGuid` to each enqueue request in the method
  - [ ] SubTask 4.5.3: Update caller at L1918 to pass `runBatchGuid`

- [ ] Task 4.6: Filter in-variables by `RunBatchGuid` in Job
  - [ ] SubTask 4.6.1: Add `.Where(v => v.LastRunBatchGuid == runHistory.RunBatchGuid)` at L740

- [ ] Task 4.7: Filter out-variables by `RunBatchGuid` in Job
  - [ ] SubTask 4.7.1: Add `.Where(v => v.LastRunBatchGuid == runHistory.RunBatchGuid)` at L851

- [ ] Task 4.8: Filter lock variables by `RunBatchGuid` in LockVariableReplacementService
  - [ ] SubTask 4.8.1: Add `.Where(v => v.LastRunBatchGuid == runHistory.RunBatchGuid)` at L114

### Fix 5: Running Case Guard (NEW)

- [ ] Task 5.1: Add active-run query in `EnqueueTestCaseAsync`
  - [ ] SubTask 5.1.1: Query `TestCaseRunHistoryEntity` for active runs (RunStatus != Finished) on same TestCaseId
  - [ ] SubTask 5.1.2: If active run found → return `TData { Tag=0, DebugInfo="当前case正在运行，请稍后再试" }`
  - [ ] SubTask 5.1.3: Log guard trigger with TestCaseId and active RunGuid

---

## Phase 2: P1 Lock Hardening & Robustness (Fix 4~6)

### Fix 4(P2): Lock Route Variable Validation

- [ ] Task 6.1: Add `ValidateReplacedVariablesAsync` to `LockVariableReplacementService`
  - [ ] SubTask 6.1.1: Query lock records for current TestCaseId + SuiteId
  - [ ] SubTask 6.1.2: Decode Base64 test scripts
  - [ ] SubTask 6.1.3: Check for unresolved placeholders (`{...}` patterns)
  - [ ] SubTask 6.1.4: Return `LockValidationResult` with `IsValid`, `ErrorMessage`, `Warnings`

- [ ] Task 6.2: Insert validation in Job LockRoute branch
  - [ ] SubTask 6.2.1: Call `ValidateReplacedVariablesAsync` after `ReplaceVariablesInLockScriptsAsync` at L701-720
  - [ ] SubTask 6.2.2: On failure → set RunStatus=Finished, RunResult=Failure, PostResult with error message, SaveForm, return
  - [ ] SubTask 6.2.3: Update ExecutionTrace with `validated: true`

### Fix 5(P2): Standardization Failure Propagation

- [ ] Task 7.1: Modify `StandardizeIfNeededAsync` return type
  - [ ] SubTask 7.1.1: Change signature from `void` to `bool` at L2061
  - [ ] SubTask 7.1.2: Add `return false` at error branch (where `LogHelper.Error` is)
  - [ ] SubTask 7.1.3: Add `return true` at success end

- [ ] Task 7.2: Insert failure check at call site
  - [ ] SubTask 7.2.1: Capture return value at L1954: `var standardizeOk = await StandardizeIfNeededAsync(...)`
  - [ ] SubTask 7.2.2: Add `if (!standardizeOk) return new TData<RunResultVO> { Tag=0, Message="..." }`

- [ ] Task 7.3: Add empty backup guard in Job
  - [ ] SubTask 7.3.1: After backup restore (L528-536), add empty check
  - [ ] SubTask 7.3.2: If backup was empty → log error and return false

### Fix 6(P2): lockedStepScript Base64 Normalization

- [ ] Task 8.1: Add Base64 check before injection
  - [ ] SubTask 8.1.1: Import `SecurityHelper.IsBase64String` and `SecurityHelper.Base64Encoded`
  - [ ] SubTask 8.1.2: At L1170-1178, check `!SecurityHelper.IsBase64String(lockedScript) && !string.IsNullOrEmpty(lockedScript)`
  - [ ] SubTask 8.1.3: If plaintext → encode with `SecurityHelper.Base64Encoded(lockedScript)` and log
  - [ ] SubTask 8.1.4: If already Base64 → skip (no double-encoding)

---

## Phase 3: P2 Architecture Debt Reduction (Future)

### P3.1: Priority Semantics Alignment

- [ ] Task 9.1: Clarify Priority=1000 semantics with team (Q4)
- [ ] Task 9.2: Apply consistent Priority across S1/S2/S3/S6 or document rationale

### P3.2: S1 Single Standardization

- [ ] Task 10.1: Analyze if Controller-layer standardization can be removed for S1 (Q5)
- [ ] Task 10.2: If yes, remove redundant Dify call, saving 15-30s per S1 run

### P3.3: CleanCurrentRunning Consistency

- [ ] Task 11.1: Clarify CleanCurrentRunning semantics with team (Q7)
- [ ] Task 11.2: Apply consistently across all scenarios

### P3.4: Topology Sort Failure Warning

- [ ] Task 12.1: Add warning log when `DependencyResolverService` sort fails (FP-03)
- [ ] Task 12.2: Optionally block execution with clear error message

### P3.5: Configurable Dify Timeout

- [ ] Task 13.1: Extract 30s timeout to config key (FP-15)
- [ ] Task 13.2: Set different defaults per scenario (Lock: 30s, AI: 60s, Batch: 120s)

### P3.6: Batch EnvironmentId Validation

- [ ] Task 14.1: Validate per-case EnvironmentId compatibility in batch (FP-17)
- [ ] Task 14.2: Warn or block when cases in batch use different environments

### P3.7: Cross-Batch Concurrent Guard

- [ ] Task 15.1: Extend Running Guard to detect S3+S3 concurrent on same Case
- [ ] Task 15.2: Block second batch run or queue for sequential execution