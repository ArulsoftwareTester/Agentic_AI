using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Util;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;  // P-Fix-UnlockCascadeCache: RouteCacheManager

namespace YiSha.Business.AIMCPPlaywright
{
    public class BatchLockProcessor : IBatchLockProcessor
    {
        private readonly LockTestCaseQueryService _lockTestCaseQueryService;
        private readonly TestCaseBLL _testCaseBll;
        private readonly System.Func<TestCaseRunResultService> _runResultServiceFactory;

        public BatchLockProcessor() : this(null, null, null) { }

        /// <summary>测试用：允许注入 mock service</summary>
        internal BatchLockProcessor(
            LockTestCaseQueryService lockTestCaseQueryService,
            TestCaseBLL testCaseBll,
            System.Func<TestCaseRunResultService> runResultServiceFactory)
        {
            _lockTestCaseQueryService = lockTestCaseQueryService ?? new LockTestCaseQueryService();
            _testCaseBll = testCaseBll ?? new TestCaseBLL();
            _runResultServiceFactory = runResultServiceFactory ?? (() => new TestCaseRunResultService());
        }

        public async Task<TData> LockAllAsync(long testCaseId, long suiteId, string environmentId)
        {
            var result = new TData();
            try
            {
                var lockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });

                if (lockRecords == null || !lockRecords.Any())
                {
                    result.Tag = 0;
                    result.Message = $"No lock records found for TestCaseId={testCaseId}. Run the test case first to generate lock records.";
                    return result;
                }

                await ConsolidateAsync(testCaseId, true, suiteId);

                result.Tag = 1;
                LogHelper.Info($"[LockAudit] LockAllAsync completed: TestCaseId={testCaseId}, SuiteId={suiteId}");
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error($"LockAllAsync failed: TestCaseId={testCaseId}, SuiteId={suiteId}", ex);
            }
            return result;
        }

        public async Task<TData> UnlockAllAsync(long testCaseId, string environmentId, long suiteId = 0)
        {
            var result = new TData();
            var startedAt = DateTime.UtcNow;
            try
            {
                await _lockTestCaseQueryService.DeleteLockedQuery(testCaseId, environmentId, suiteId);
                var deleteElapsedMs = (DateTime.UtcNow - startedAt).TotalMilliseconds;

                await ConsolidateAsync(testCaseId, false, suiteId);
                var consolidateElapsedMs = (DateTime.UtcNow - startedAt).TotalMilliseconds - deleteElapsedMs;

                /* P-Fix-UnlockCascadeCache: evict LLM route cache entries tagged with this TestCaseId.
                 * Without this, the next run may reuse a stale (possibly wrong) cached routing
                 * decision — e.g., "toggle" step was cached as "structured_intent_executor" but
                 * the user just modified/edited the case so the routing may need to change.
                 * See TestCaseController.UnlockTestCaseQuery / FullUnlockTestCaseAsync call sites. */
                var evicted = RouteCacheManager.ClearCacheByTestCase(testCaseId);
                LogHelper.Info($"[LockAudit] UnlockAllAsync cascade-clear route cache: TestCaseId={testCaseId}, SuiteId={suiteId}, evicted={evicted}");

                result.Tag = 1;
                LogHelper.Info(
                    $"[LockTiming] UnlockAllAsync completed: TestCaseId={testCaseId}, SuiteId={suiteId}, " +
                    $"deleteMs={deleteElapsedMs:F0}, consolidateMs={consolidateElapsedMs:F0}, " +
                    $"totalMs={(DateTime.UtcNow - startedAt).TotalMilliseconds:F0}");
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error($"UnlockAllAsync failed: TestCaseId={testCaseId}, SuiteId={suiteId}", ex);
            }
            return result;
        }

        public async Task<TData> LockFromRunResultsAsync(string runGuid, long suiteId = 0)
        {
            var result = new TData();
            var startedAt = DateTime.UtcNow;
            try
            {
                var runResultService = new TestCaseRunResultService();
                var runResultList = await runResultService.GetList(new TestCaseRunResultListParam { RunGuid = runGuid });
                if (runResultList == null || !runResultList.Any())
                {
                    result.Tag = 0;
                    result.Message = $"No run results found for RunGuid={runGuid}. Please run the test case first.";
                    LogHelper.Warn($"[LockAudit] LockFromRunResults: No records for RunGuid={runGuid}");
                    return result;
                }

                var testCaseId = runResultList.First().TestCaseId;

                // P0-Perf: 一次加载现有锁 → 批量删非 StepLock → 内存字典供 WriteLockRecord 复用（消除 N+1 GetList）
                var existingLockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });
                await _lockTestCaseQueryService.DeleteNonStepLocksAsync(testCaseId, suiteId);
                var existingByStepNo = (existingLockRecords ?? new List<LockTestCaseQueryEntity>())
                    .Where(l => l.IsStepLock)
                    .GroupBy(l => l.StepNo)
                    .ToDictionary(g => g.Key, g => g.First());

                var testStepCompleteEncoded = await GetTestStepCompleteEncodedAsync(testCaseId, suiteId);
                var actionToStepNoMap = ScriptHelper.BuildActionToStepNoMap(testStepCompleteEncoded);

                /* P-Fix-DnaNoLock: DNA steps must not be locked (spec v1.3).
                 * See AutoLockPassedStepsAsync for rationale. */
                // Spec: unify-harness-update-flow-and-promote-intenthint Decision 4 —
                // IntentHints is the single source of truth. Empty IntentHints → empty
                // DNA set (graceful degradation: DNA steps get locked like normal steps
                // and are re-evaluated at execution time via DNA registry checkpoint).
                // No fallback to TSC-based BuildDnaStepNosMap (deleted per spec).
                var intentHintsJson = await GetIntentHintsJsonAsync(testCaseId);
                var dnaStepNos = ScriptHelper.BuildDnaStepNosMapFromIntentHints(intentHintsJson);

                var auxiliarySteps = runResultList
                    .Where(r => StepClassificationHelper.IsAuxiliaryStep(r.TestSteps))
                    .OrderBy(r => r.BaseCreateTime)
                    .ToList();

                var businessSteps = runResultList
                    .Where(r => !StepClassificationHelper.IsAuxiliaryStep(r.TestSteps))
                    .OrderBy(r => r.BaseCreateTime)
                    .ToList();

                var lockRecordsToSave = new List<LockTestCaseQueryEntity>(
                    auxiliarySteps.Count + businessSteps.Count);
                foreach (var auxStep in auxiliarySteps)
                {
                    int auxStepNo = StepClassificationHelper.ClassifyStepNo(auxStep.TestSteps);
                    // Aux (start/end) stay IsStepLock=false — they are not counted toward
                    // full-lock by GetStepLockStatus (IsStepLock=1 only).
                    lockRecordsToSave.Add(BuildLockRecord(auxStep, auxStepNo, false, suiteId, null));
                }

                foreach (var step in businessSteps)
                {
                    int stepNo = ScriptHelper.ResolveStepNo(step.TestSteps, actionToStepNoMap);

                    /* P-Fix-DnaNoLock: skip DNA steps — not lockable. */
                    if (dnaStepNos.Contains(stepNo))
                    {
                        LogHelper.Info($"[LockFromRunResults] SKIP (DNA step, not lockable): StepNo={stepNo}, TestSteps={step.TestSteps}");
                        continue;
                    }

                    // P-Fix-LockScriptPersist: Lock Script must write IsStepLock=true.
                    // Previously false → ConsolidateAsync set IsLockQuery=true, but
                    // GetStepLockStatus (WHERE IsStepLock=1) computed false and auto-fixed
                    // IsLockQuery back to false → Unlock Script flipped back to Lock Script
                    // after refresh. Evidence: "Cached=True, Computed=False. Auto-fixing cache."
                    existingByStepNo.TryGetValue(stepNo, out var existingRecord);
                    lockRecordsToSave.Add(BuildLockRecord(step, stepNo, true, suiteId, existingRecord));
                }

                await _lockTestCaseQueryService.SaveFormsAsync(lockRecordsToSave);
                var saveElapsedMs = (DateTime.UtcNow - startedAt).TotalMilliseconds;
                LogHelper.Info(
                    $"[LockAudit] LockFromRunResults: Copied {runResultList.Count} records (aux={auxiliarySteps.Count}, biz={businessSteps.Count}) " +
                    $"for TestCaseId={testCaseId}, SuiteId={suiteId}, saveMs={saveElapsedMs:F0}");

                await ConsolidateAsync(testCaseId, true, suiteId);
                LogHelper.Info(
                    $"[LockTiming] LockFromRunResults completed: TestCaseId={testCaseId}, SuiteId={suiteId}, " +
                    $"persistMs={saveElapsedMs:F0}, consolidateMs={(DateTime.UtcNow - startedAt).TotalMilliseconds - saveElapsedMs:F0}, " +
                    $"totalMs={(DateTime.UtcNow - startedAt).TotalMilliseconds:F0}");

                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error($"LockFromRunResults failed: RunGuid={runGuid}", ex);
            }
            return result;
        }

        /// <summary>
        /// P-Fix-AutoStepLockIncremental: Lock a single step immediately after it passes.
        /// Replaces batch-lock-after-run-end (ClosedLoopService L230) with per-step incremental locking.
        ///
        /// Call site: OrchestratorStepExecutor.ExecuteSingleStepAsync, after SaveRunResult succeeds
        /// with status="success" or "warning".
        ///
        /// Mitigations:
        ///   R1 — skip healed steps (handled by AutoLockHealedStepsAsync trial-period path)
        ///   R4 — accept both "success" and "warning" resultStatus (L1 verify warning still passes)
        ///   R6 — check AutoStepLock flag (no-op when user disabled auto-lock)
        ///   R7 — skip auxiliary steps (handled by EnsureEndStepInLockAsync in batch path)
        /// </summary>
        public async Task AutoLockPassedStepsAsync(string runGuid, long testCaseId, long suiteId)
        {
            try
            {
                /* P-Fix-RevertToBatchLock: Batch-lock all PASSED business steps at run end.
                 * Replaces per-step AutoLockSingleStepAsync (2026-07-16) which caused SQL
                 * connection pool starvation (5 roundtrips × N steps competing with main flow).
                 *
                 * User requirement (2026-07-20):
                 *   "渐进锁我要的是结果，并不是要 run 一步锁一步"
                 *   "如果 run 时 autosteplock=false，run 完打开 autosteplock=true，
                 *    哗哗地告诉 step1, step2 ... step10 locked"
                 *
                 * Caller (ClosedLoopService.FinalizeAsync) MUST check AutoStepLock=true
                 * before invoking. This method assumes the flag is already verified. */

                /* R6: Re-check AutoStepLock flag (defensive — caller may forget) */
                var testCaseEntity = await _testCaseBll.GetEntity(testCaseId);
                if (testCaseEntity?.Data == null || !testCaseEntity.Data.AutoStepLock)
                {
                    LogHelper.Info($"AutoLockPassedSteps SKIP: TestCaseId={testCaseId}, AutoStepLock={testCaseEntity?.Data?.AutoStepLock} (disabled)");
                    return;
                }

                /* 1 query: get all RunResult records for this run */
                var runResultService = _runResultServiceFactory();
                var runResultList = await runResultService.GetList(
                    new TestCaseRunResultListParam { RunGuid = runGuid });
                if (runResultList == null || !runResultList.Any())
                {
                    LogHelper.Warn($"AutoLockPassedSteps: No run results found for RunGuid={runGuid}");
                    return;
                }

                /* 1 query: get TestStepComplete for step number resolution */
                var testStepCompleteEncoded = await GetTestStepCompleteEncodedAsync(testCaseId, suiteId);
                var actionToStepNoMap = ScriptHelper.BuildActionToStepNoMap(testStepCompleteEncoded);

                /* P-Fix-DnaNoLock (spec v1.3): DNA steps (intent_hint.dna_id present)
                 * must NOT be auto-locked. DNA is a declarative localization contract
                 * that must be re-evaluated at execution time via the DNA registry
                 * (Phase 4 LLM Router → structured_intent_executor → DNA checkpoint).
                 * Locking a DNA step would pin a stale Playwright script and bypass
                 * the DNA checkpoint, defeating the purpose of the DNA registry.
                 * Evidence: runGuid=a5ca3432 Step1 (project switch) was auto-locked
                 * by old lock script → Phase 3 LockedScript hijacked execution →
                 * DNA checkpoint never reached → stale selector used. */
                // Spec: unify-harness-update-flow-and-promote-intenthint Decision 4 —
                // IntentHints is the single source of truth (testCaseEntity already
                // loaded above for AutoStepLock check). Empty IntentHints → empty DNA
                // set (graceful degradation: DNA steps get locked like normal steps
                // and are re-evaluated at execution time via DNA registry checkpoint).
                // No fallback to TSC-based BuildDnaStepNosMap (deleted per spec).
                var intentHintsJson = testCaseEntity?.Data?.IntentHints;
                var dnaStepNos = ScriptHelper.BuildDnaStepNosMapFromIntentHints(intentHintsJson);

                /* 1 query: existing lock records (for idempotency check) */
                var existingLockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });
                var lockedStepNos = new HashSet<int>(
                    (existingLockRecords ?? new List<LockTestCaseQueryEntity>())
                        .Where(l => l.IsStepLock && l.StepNo > 0)
                        .Select(l => l.StepNo));

                /* 1 query: variable mapping (shared across all steps in this suite) */
                var variableMapping = await BuildVariableMappingAsync(suiteId);

                /* Filter: only passed business steps (R4 + R7 + R1) */
                var passedBusinessSteps = runResultList
                    .Where(r => !StepClassificationHelper.IsAuxiliaryStep(r.TestSteps ?? string.Empty))
                    .Where(r => IsPassedRunResult(r)) /* R4: only lock passed */
                    .Where(r =>
                    {
                        /* R1: skip healed steps (handled by AutoLockHealedStepsAsync) */
                        int stepNo = ScriptHelper.ResolveStepNo(r.TestSteps, actionToStepNoMap);
                        return !ClosedLoopService.IsHealedStep(runGuid, stepNo);
                    })
                    .OrderBy(r => r.BaseCreateTime)
                    .ToList();

                int lockedCount = 0;
                int skippedCount = 0;
                foreach (var step in passedBusinessSteps)
                {
                    int stepNo = ScriptHelper.ResolveStepNo(step.TestSteps, actionToStepNoMap);

                    /* P-Fix-DnaNoLock: skip DNA steps — they must re-evaluate via
                     * DNA registry at execution time, not be pinned by lock script. */
                    if (dnaStepNos.Contains(stepNo))
                    {
                        LogHelper.Info($"AutoLockPassedSteps SKIP (DNA step, not lockable): StepNo={stepNo}, TestSteps={step.TestSteps}");
                        skippedCount++;
                        continue;
                    }

                    /* Idempotent: skip already-locked steps */
                    if (lockedStepNos.Contains(stepNo))
                    {
                        LogHelper.Info($"AutoLockPassedSteps SKIP (already locked): StepNo={stepNo}, TestSteps={step.TestSteps}");
                        skippedCount++;
                        continue;
                    }

                    /* Write lock record (LockVersion=0 = immediately locked) */
                    await WriteLockRecordAsync(step, stepNo, true, suiteId, variableMapping, lockVersion: 0);
                    lockedStepNos.Add(stepNo); /* track to avoid duplicate within same batch */
                    lockedCount++;
                    LogHelper.Info($"AutoLockPassedSteps LOCKED: StepNo={stepNo}, TestCaseId={testCaseId}, TestSteps={step.TestSteps}");
                }

                LogHelper.Info(
                    $"[AutoLockPassedSteps] runGuid={runGuid}, TestCaseId={testCaseId}, " +
                    $"locked={lockedCount}, skipped(already)={skippedCount}, " +
                    $"passedBusiness={passedBusinessSteps.Count}, totalRunResults={runResultList.Count}");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"AutoLockPassedSteps failed: runGuid={runGuid}, TestCaseId={testCaseId}", ex);
            }
        }

        /// <summary>
        /// R4 helper: check whether a RunResult has status="passed" in its ActualResult JSON.
        /// ActualResult is Base64-encoded JSON; we decode and search for "status":"passed".
        /// </summary>
        private static bool IsPassedRunResult(TestCaseRunResultEntity r)
        {
            if (string.IsNullOrEmpty(r.ActualResult)) return false;
            try
            {
                var decoded = SecurityHelper.Base64Decoded(r.ActualResult);
                return decoded.Replace(" ", "")
                    .Contains("\"status\":\"passed\"", StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                /* Decoding failed — treat as not-passed (conservative) */
                return false;
            }
        }

        public async Task AutoLockSingleStepAsync(string runGuid, int stepNo, string testSteps,
            long testCaseId, long suiteId, string resultStatus)
        {
            try
            {
                /* R4: Only lock on success/warning; skip failed/error */
                if (resultStatus != "success" && resultStatus != "warning")
                {
                    LogHelper.Info($"AutoLockSingleStep SKIP: runGuid={runGuid}, StepNo={stepNo}, resultStatus={resultStatus} (not success/warning)");
                    return;
                }

                /* R6: Respect AutoStepLock flag */
                var testCaseEntity = await _testCaseBll.GetEntity(testCaseId);
                if (testCaseEntity?.Data == null || !testCaseEntity.Data.AutoStepLock)
                {
                    LogHelper.Info($"AutoLockSingleStep SKIP: TestCaseId={testCaseId}, AutoStepLock={testCaseEntity?.Data?.AutoStepLock} (disabled)");
                    return;
                }

                /* R7: Skip auxiliary steps (start/end/login) — they are not business steps */
                if (StepClassificationHelper.IsAuxiliaryStep(testSteps))
                {
                    LogHelper.Info($"AutoLockSingleStep SKIP: runGuid={runGuid}, StepNo={stepNo}, auxiliary step '{testSteps}'");
                    return;
                }

                /* R1: Skip healed steps — they must go through AutoLockHealedStepsAsync trial-period
                 * path (LockVersion=1 → 2). Locking them here immediately would write LockVersion=0
                 * and break the trial-period promotion logic. */
                if (ClosedLoopService.IsHealedStep(runGuid, stepNo))
                {
                    LogHelper.Info($"AutoLockSingleStep SKIP: runGuid={runGuid}, StepNo={stepNo} is healed step, leave to AutoLockHealedStepsAsync");
                    return;
                }

                LogHelper.Info($"AutoLockSingleStep START: runGuid={runGuid}, StepNo={stepNo}, TestCaseId={testCaseId}");

                /* Reuse the same query path (RunResult by RunGuid) to find the just-saved RunResult */
                var runResultService = _runResultServiceFactory();
                var runResultList = await runResultService.GetList(new TestCaseRunResultListParam { RunGuid = runGuid });
                if (runResultList == null || !runResultList.Any())
                {
                    LogHelper.Warn($"AutoLockSingleStep: No run results found for RunGuid={runGuid}");
                    return;
                }

                /* Find the RunResult matching this stepNo.
                 * TestSteps format is "N.action" (e.g., "5.Click create"), so match by prefix.
                 * ClassifyStepNo only handles auxiliary steps (start/end/login) — it returns 0
                 * for business steps, so we use string prefix matching here. */
                var stepRunResult = runResultList.FirstOrDefault(r =>
                {
                    if (string.IsNullOrEmpty(r.TestSteps)) return false;
                    /* Match "N." or "N:" or "N)" prefix (case-insensitive) */
                    var match = System.Text.RegularExpressions.Regex.Match(
                        r.TestSteps, @"^\s*(\d+)\s*[.:：)]");
                    return match.Success && int.Parse(match.Groups[1].Value) == stepNo;
                });

                if (stepRunResult == null)
                {
                    LogHelper.Warn($"AutoLockSingleStep: No RunResult found for StepNo={stepNo} in RunGuid={runGuid}");
                    return;
                }

                /* Check existing lock — skip if already locked (idempotent) */
                var existingLockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });
                var alreadyLocked = existingLockRecords?.Any(l => l.IsStepLock && l.StepNo == stepNo) ?? false;
                if (alreadyLocked)
                {
                    LogHelper.Info($"AutoLockSingleStep SKIP: StepNo={stepNo} already locked");
                    return;
                }

                /* Build variable mapping (for placeholder preservation, same as batch path) */
                var variableMapping = await BuildVariableMappingAsync(suiteId);

                /* Write the lock record (LockVersion=0 = immediately locked, not a trial) */
                await WriteLockRecordAsync(stepRunResult, stepNo, true, suiteId, variableMapping, lockVersion: 0);

                LogHelper.Info($"AutoLockSingleStep SUCCESS: locked StepNo={stepNo} for TestCaseId={testCaseId}, RunGuid={runGuid}");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"AutoLockSingleStep failed: runGuid={runGuid}, StepNo={stepNo}, TestCaseId={testCaseId}", ex);
            }
        }

        public async Task ConsolidateAsync(long testCaseId, bool? targetState = null, long suiteId = 0)
        {
            var lockRecords = await _lockTestCaseQueryService.GetList(
                new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });

            bool shouldBeLockQuery;
            if (targetState.HasValue)
            {
                shouldBeLockQuery = targetState.Value;
            }
            else
            {
                var allLockRecords = lockRecords?.ToList() ?? new List<LockTestCaseQueryEntity>();
                var lockedStepCount = allLockRecords.Count(r => r.IsStepLock);

                int actualTestStepCount = 0;
                try
                {
                    var runHistoryBLL = new TestCaseRunHistoryEntityBLL();
                    var runHistoryList = await runHistoryBLL.GetList(
                        suiteId > 0
                            ? new TestCaseRunHistoryParam { TestCaseId = testCaseId, SuiteId = suiteId }
                            : new TestCaseRunHistoryParam { TestCaseId = testCaseId });
                    var latestRunHistory = runHistoryList?.Data?
                        .Where(h => h.RunStatus == TestCaseRunStatus.Finished)
                        .OrderByDescending(h => h.EndRunTime ?? h.BaseModifyTime)
                        .FirstOrDefault();

                    if (latestRunHistory != null && !string.IsNullOrEmpty(latestRunHistory.RunGuid))
                    {
                        var testCaseRunResultBLL = new TestCaseRunResultBLL();
                        var runResultList = await testCaseRunResultBLL.GetList(
                            new TestCaseRunResultListParam { RunGuid = latestRunHistory.RunGuid });
                        if (runResultList?.Data != null)
                        {
                            actualTestStepCount = runResultList.Data
                                .Count(r => !string.IsNullOrEmpty(r.TestScript) &&
                                            !StepClassificationHelper.IsAuxiliaryStep(r.TestSteps ?? string.Empty));
                        }
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"ConsolidateAsync: Failed to get run results for TestCaseId={testCaseId}: {ex.Message}");
                }

                if (actualTestStepCount == 0)
                {
                    actualTestStepCount = allLockRecords.Count(r =>
                        !string.IsNullOrEmpty(r.TestSteps) &&
                        !StepClassificationHelper.IsAuxiliaryStep(r.TestSteps) &&
                        r.TestSteps != "WriteBack");
                }

                shouldBeLockQuery = actualTestStepCount > 0 && lockedStepCount >= actualTestStepCount;
            }

            /* Tier A: TestCase.IsLockQuery 废弃 — 不再回写 Case 级字段；以 RunHistory.IsLockQuery 为准。 */
            var testCaseRunHistoryBLL = new TestCaseRunHistoryEntityBLL();
            if (suiteId > 0)
            {
                await testCaseRunHistoryBLL.UpdateIsLockQueryBySuiteAsync(testCaseId, suiteId, shouldBeLockQuery);
            }
            else
            {
                /* suiteId=0：删 Case / FullUnlock 等全量清理路径，仍批量清所有 Suite 的 RunHistory 标记 */
                await testCaseRunHistoryBLL.UpdateIsLockQueryByTestCaseIdAsync(testCaseId, shouldBeLockQuery);
            }

            LogHelper.Info($"[LockAudit] Consolidated IsLockQuery={shouldBeLockQuery} for TestCaseId={testCaseId}, SuiteId={suiteId}, TargetState={targetState}");
        }

        public async Task<TData> ClearLocksAfterWriteBackAsync(long testCaseId)
        {
            var result = new TData();
            try
            {
                var allLockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId });

                if (allLockRecords != null)
                {
                    foreach (var lockRecord in allLockRecords)
                    {
                        if (lockRecord.TestSteps == "WriteBack" && lockRecord.StepNo == -9999)
                            continue;
                        await _lockTestCaseQueryService.DeleteForm(lockRecord.Id.ToString());
                    }
                }

                await ConsolidateAsync(testCaseId);

                result.Tag = 1;
                LogHelper.Info($"[LockAudit] ClearLocksAfterWriteBackAsync completed: TestCaseId={testCaseId}");
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error($"ClearLocksAfterWriteBackAsync failed: TestCaseId={testCaseId}", ex);
            }
            return result;
        }

        public async Task<TData> CleanupForRunFromStartAsync(long testCaseId, long suiteId, string environmentId)
        {
            var result = new TData();
            try
            {
                await _lockTestCaseQueryService.DeleteLockedQuery(testCaseId, environmentId, suiteId);

                await ConsolidateAsync(testCaseId, false, suiteId);

                /* P-Fix-UnlockCascadeCache: same rationale as UnlockAllAsync — Run From Start
                 * invalidates all previously-cached routing decisions for this case. */
                var evicted = RouteCacheManager.ClearCacheByTestCase(testCaseId);
                LogHelper.Info($"[LockAudit] CleanupForRunFromStartAsync cascade-clear route cache: TestCaseId={testCaseId}, evicted={evicted}");

                result.Tag = 1;
                LogHelper.Info($"[LockAudit] CleanupForRunFromStartAsync completed: TestCaseId={testCaseId}, SuiteId={suiteId}");
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error($"CleanupForRunFromStartAsync failed: TestCaseId={testCaseId}, SuiteId={suiteId}", ex);
            }
            return result;
        }

        private async Task WriteLockRecordAsync(
            TestCaseRunResultEntity source,
            int stepNo,
            bool isStepLock,
            long suiteId,
            Dictionary<string, string> variableMapping,
            int lockVersion = 0,
            Dictionary<int, LockTestCaseQueryEntity> existingByStepNo = null)
        {
            /* P-Fix-GenPhasePreserve: 查 Lock 表是否已有该 stepNo 的记录（Upsert 语义）。
             * 规则（用户明确要求）：
             *   1. 如果 Lock 表已有该 step 且 GenPhase_TestScript 非空 → 保留原值，不覆盖
             *   2. 如果新生成的 GenPhase_TestScript 为 null/empty → 也不覆盖（保留原值，即使原值为空）
             *   3. 如果 Lock 表无记录 → 正常 Insert
             *   4. 如果 Lock 表有记录但 GenPhase_TestScript 为空，且新值非空 → 用新值
             * 数据来源：当下 run 的 RunResult（source），不用历史 RunResult。
             * 已有记录时走 Update（保留 Id 和 LockVersion 以通过乐观锁检查），否则走 Insert。
             *
             * P0-Perf: existingByStepNo 由调用方一次加载后传入，避免每步 GetList。 */
            LockTestCaseQueryEntity existingRecord = null;
            try
            {
                if (existingByStepNo != null)
                {
                    existingByStepNo.TryGetValue(stepNo, out existingRecord);
                }
                else
                {
                    var existingLockRecords = await _lockTestCaseQueryService.GetList(
                        new LockTestCaseQueryListParam { TestCaseId = source.TestCaseId, SuiteId = suiteId });
                    existingRecord = existingLockRecords?.FirstOrDefault(l => l.StepNo == stepNo);
                }
            }
            catch (Exception exQuery)
            {
                LogHelper.Error($"WriteLockRecordAsync: Failed to query existing lock records for TestCaseId={source.TestCaseId}, StepNo={stepNo}: {exQuery.Message}", exQuery);
            }

            var lockEntity = BuildLockRecord(source, stepNo, isStepLock, suiteId, existingRecord, lockVersion);
            await _lockTestCaseQueryService.SaveForm(lockEntity);

            if (existingByStepNo != null)
            {
                existingByStepNo[stepNo] = lockEntity;
            }
        }

        /// <summary>
        /// 创建或更新锁记录时的统一映射，确保批量 Lock 与单步 AutoLock 保持相同的
        /// GenPhase 保留、脚本清理和乐观锁语义。
        /// </summary>
        private static LockTestCaseQueryEntity BuildLockRecord(
            TestCaseRunResultEntity source,
            int stepNo,
            bool isStepLock,
            long suiteId,
            LockTestCaseQueryEntity existingRecord,
            int lockVersion = 0)
        {
            string finalGenPhaseTestScript;
            if (existingRecord != null && !string.IsNullOrEmpty(existingRecord.GenPhase_TestScript))
            {
                finalGenPhaseTestScript = existingRecord.GenPhase_TestScript;
            }
            else if (existingRecord != null && string.IsNullOrEmpty(source.GenPhase_TestScript))
            {
                finalGenPhaseTestScript = existingRecord.GenPhase_TestScript;
            }
            else
            {
                finalGenPhaseTestScript = !string.IsNullOrEmpty(source.GenPhase_TestScript)
                    ? ScriptHelper.StripDebugLogs(source.GenPhase_TestScript)
                    : source.GenPhase_TestScript;
            }

            var lockEntity = new LockTestCaseQueryEntity
            {
                TestCaseId = source.TestCaseId,
                EnvironmentId = source.EnvironmentId,
                RunGuid = source.RunGuid,
                // P-Fix-LockLogicalRunGuid: 复制 source 的 LogicalRunGuid，使 Lock 表与 RunHistory/RunResult
                // 在同一逻辑身份上对齐，未来可通过 LogicalRunGuid 跨 run 查 Lock 记录。
                LogicalRunGuid = source.LogicalRunGuid,
                Scheme = source.Scheme,
                TestCase = source.TestCase,
                Certificate = source.Certificate,
                TestSteps = source.TestSteps,
                ExpectResult = source.ExpectResult,
                TestScript = !string.IsNullOrEmpty(source.TestScript)
                    ? ScriptHelper.StripDebugLogs(ScriptHelper.ReplaceHost(source.TestScript))
                    : source.TestScript,
                ActualResult = source.ActualResult,
                MCPToolCallName = source.MCPToolCallName,
                MCPToolCallInput = source.MCPToolCallInput,
                UseMCPToolCall = source.UseMCPToolCall,
                DomeFileUrl = source.DomeFileUrl,
                ScreenShortUrl = source.ScreenShortUrl,
                GenPhase_TestScript = finalGenPhaseTestScript,
                IsStepLock = isStepLock,
                StepNo = stepNo,
                LockVersion = existingRecord?.LockVersion ?? lockVersion,
                SuiteId = suiteId
            };

            if (existingRecord != null)
            {
                lockEntity.Id = existingRecord.Id;
            }
            return lockEntity;
        }

        private async Task EnsureEndStepInLockAsync(long testCaseId, long suiteId, List<TestCaseRunResultEntity> allSteps, Dictionary<string, string> variableMapping)
        {
            var endStep = allSteps.FirstOrDefault(r =>
                !string.IsNullOrEmpty(r.TestSteps) &&
                r.TestSteps.TrimStart().StartsWith("end", StringComparison.OrdinalIgnoreCase));

            if (endStep == null) return;

            var existingLockRecords = await _lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam
            {
                TestCaseId = testCaseId,
                SuiteId = suiteId
            });

            bool hasEndInLock = existingLockRecords?.Any(l =>
                !l.IsStepLock &&
                !string.IsNullOrEmpty(l.TestSteps) &&
                l.TestSteps.TrimStart().StartsWith("end", StringComparison.OrdinalIgnoreCase)) ?? false;

            if (!hasEndInLock)
            {
                int endStepNo = StepClassificationHelper.ClassifyStepNo(endStep.TestSteps);
                await WriteLockRecordAsync(endStep, endStepNo, false, suiteId, variableMapping);
                LogHelper.Info($"EnsureEndStepInLockAsync: 补写 end 步骤到 LockTestCaseQueryEntity, StepNo={endStepNo}");
            }
        }

        private async Task<Dictionary<string, string>> BuildVariableMappingAsync(long suiteId)
        {
            var variableMapping = new Dictionary<string, string>();
            if (suiteId <= 0) return variableMapping;

            try
            {
                var testCaseVariableService = new TestCaseVariableService();
                var outVariables = await testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out);
                foreach (var variable in outVariables)
                {
                    if (string.IsNullOrEmpty(variable.UserVarName)) continue;
                    string value = !string.IsNullOrEmpty(variable.ResolvedValue)
                        ? variable.ResolvedValue
                        : variable.OriginalValue;
                    if (!string.IsNullOrEmpty(value) && !variableMapping.ContainsKey(variable.UserVarName))
                    {
                        variableMapping[variable.UserVarName] = value;
                    }
                }
                LogHelper.Info($"BuildVariableMappingAsync: Built variable mapping with {variableMapping.Count} Out variables for SuiteId={suiteId}");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"BuildVariableMappingAsync: Failed for SuiteId={suiteId}: {ex.Message}", ex);
            }
            return variableMapping;
        }

        /// <summary>
        /// Spec: unify-harness-update-flow-and-promote-intenthint Decision 4 — fetch
        /// IntentHints JSON (the single source of truth for IntentHint data) for a TestCase.
        /// Returns null when the case is not found, DB query fails, or IntentHints is
        /// NULL/empty. Callers use <see cref="ScriptHelper.BuildDnaStepNosMapFromIntentHints"/>
        /// which tolerates null/empty input by returning an empty set (graceful degradation).
        /// </summary>
        private async Task<string> GetIntentHintsJsonAsync(long testCaseId)
        {
            try
            {
                var testCaseEntity = await _testCaseBll.GetEntity(testCaseId);
                return testCaseEntity?.Data?.IntentHints;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"GetIntentHintsJsonAsync failed: TestCaseId={testCaseId}: {ex.Message}", ex);
                return null;
            }
        }

        private async Task<string> GetTestStepCompleteEncodedAsync(long testCaseId, long suiteId)
        {
            try
            {
                // Read TSC from TestCase (Phase A migration)
                var tc = await _testCaseBll.GetEntity(testCaseId);
                return tc?.Data?.TestStepComplete ?? string.Empty;
            }
            catch
            {
                return string.Empty;
            }
        }

        private string PreserveVariablePlaceholdersInGenPhaseTestScript(string genPhaseTestScript, Dictionary<string, string> variableMapping)
        {
            if (string.IsNullOrEmpty(genPhaseTestScript) || variableMapping == null || !variableMapping.Any())
            {
                return genPhaseTestScript;
            }

            try
            {
                string decoded = SecurityHelper.Base64Decoded(genPhaseTestScript);
                var testCaseService = new TestCaseService();
                string replaced = testCaseService.ReplaceActualValuesWithVariableNames(decoded, variableMapping);
                string result = SecurityHelper.Base64Encoded(replaced);
                result = ScriptHelper.ReplaceHost(result);
                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"PreserveVariablePlaceholdersInGenPhaseTestScript failed: {ex.Message}", ex);
                return genPhaseTestScript;
            }
        }

        /// <summary>
        /// P3: 锁存"修复脚本"步骤 — 经过 AutoHealScript/DefaultRetry 自愈成功的步骤，
        /// 其修复后的脚本应被锁存，避免下次重复走自愈链。
        ///
        /// 防误报策略（试用期）：
        /// - 同 stepNo 在 LockTestCaseQueryEntity 中记录"自愈成功次数"（LockVersion 字段累加）
        /// - 当 LockVersion >= 2 时，正式写入锁定记录（IsStepLock=true），覆盖原 failed 脚本
        /// - 第 1 次自愈成功只更新 LockVersion，不写正式 lock 记录
        ///
        /// 这样可以避免网络波动等"偶然成功"被锁存为不稳定脚本。
        /// </summary>
        public async Task AutoLockHealedStepsAsync(long testCaseId, long suiteId, string runGuid,
            string testStepCompleteEncoded, List<int> healedStepNos)
        {
            if (healedStepNos == null || healedStepNos.Count == 0)
            {
                LogHelper.Info($"[AutoLockHealed] SKIP: no healed steps for TestCaseId={testCaseId}, RunGuid={runGuid}");
                return;
            }

            try
            {
                LogHelper.Info(
                    $"[AutoLockHealed] START: TestCaseId={testCaseId}, RunGuid={runGuid}, " +
                    $"healedStepNos=[{string.Join(",", healedStepNos)}]");

                var testCaseEntity = await _testCaseBll.GetEntity(testCaseId);
                if (testCaseEntity.Data == null || !testCaseEntity.Data.AutoStepLock)
                {
                    LogHelper.Info(
                        $"[AutoLockHealed] SKIP: TestCaseId={testCaseId} AutoStepLock=false (auto-lock disabled)");
                    return;
                }

                Dictionary<string, string> variableMapping = await BuildVariableMappingAsync(suiteId);
                var actionToStepNoMap = ScriptHelper.BuildActionToStepNoMap(testStepCompleteEncoded);

                var runResultService = _runResultServiceFactory();
                var runResultList = await runResultService.GetList(
                    new TestCaseRunResultListParam { RunGuid = runGuid });
                if (runResultList == null || !runResultList.Any())
                {
                    LogHelper.Warn($"[AutoLockHealed] No run results for RunGuid={runGuid}");
                    return;
                }

                var allSteps = runResultList.OrderBy(r => r.BaseCreateTime).ToList();
                var existingLockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });

                /* 试用期计数器：用 LockVersion 字段累加自愈成功次数
                 * 已锁定步骤（IsStepLock=true）跳过；只对未锁定的"修复中"步骤累计 */
                var healedPendingRecords = existingLockRecords?
                    .Where(l => l.IsStepLock && healedStepNos.Contains(l.StepNo))
                    .ToDictionary(l => l.StepNo) ?? new Dictionary<int, LockTestCaseQueryEntity>();

                int promotedCount = 0;
                int incrementedCount = 0;

                foreach (var stepNo in healedStepNos)
                {
                    if (stepNo <= 0) continue;

                    /* If this step is already locked (by AutoLockSingleStepAsync per-step lock),
                     * skip the trial-period accumulation. */
                    if (healedPendingRecords.ContainsKey(stepNo))
                    {
                        LogHelper.Info($"[AutoLockHealed] StepNo={stepNo} 已锁定，跳过试用期累计");
                        continue;
                    }

                    /* 找到本次自愈成功的 RunResult 记录 */
                    var healedRunResult = allSteps.FirstOrDefault(r =>
                    {
                        int resolvedNo = ScriptHelper.ResolveStepNo(r.TestSteps, actionToStepNoMap);
                        return resolvedNo == stepNo;
                    });
                    if (healedRunResult == null)
                    {
                        LogHelper.Warn($"[AutoLockHealed] StepNo={stepNo} 找不到对应的 RunResult，跳过");
                        continue;
                    }

                    /* 查找现有"试用期"记录（IsStepLock=false + LockVersion>0 + 同 StepNo） */
                    var trialRecord = existingLockRecords?.FirstOrDefault(l =>
                        !l.IsStepLock && l.StepNo == stepNo && l.LockVersion > 0);

                    if (trialRecord == null)
                    {
                        /* 第 1 次自愈成功：写入试用期记录（IsStepLock=false, LockVersion=1） */
                        await WriteHealedTrialRecordAsync(healedRunResult, stepNo, suiteId, variableMapping, trialVersion: 1);
                        incrementedCount++;
                        LogHelper.Info(
                            $"[AutoLockHealed] StepNo={stepNo} 第 1 次自愈成功，写入试用期记录 " +
                            $"(LockVersion=1, 需 2 次连续成功才正式锁存)");
                    }
                    else
                    {
                        /* 第 2 次自愈成功：试用期通过 → 升级为正式锁定（IsStepLock=true, LockVersion=2）
                         * C2-Fix: 直接在 WriteLockRecordAsync 内部 Insert 时写入 LockVersion=2，
                         * 避免写入后再 Update 触发 SaveForm 乐观锁冲突（currentEntity.LockVersion=0 != entity.LockVersion=2 必抛异常）。 */
                        await _lockTestCaseQueryService.DeleteForm(trialRecord.Id.ToString());
                        await WriteLockRecordAsync(healedRunResult, stepNo, true, suiteId, variableMapping, lockVersion: 2);
                        promotedCount++;
                        LogHelper.Info(
                            $"[AutoLockHealed] StepNo={stepNo} 第 2 次自愈成功，试用期通过 → 正式锁存 (LockVersion=2)");
                    }
                }

                LogHelper.Info(
                    $"[AutoLockHealed] END: TestCaseId={testCaseId}, RunGuid={runGuid}, " +
                    $"promoted={promotedCount}, trialIncremented={incrementedCount}");
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[AutoLockHealed] failed: TestCaseId={testCaseId}, RunGuid={runGuid}", ex);
            }
        }

        /// <summary>
        /// 写入"试用期"锁存记录（IsStepLock=false, LockVersion=trialVersion）。
        /// 字段内容与正式锁定相同，仅 IsStepLock=false + LockVersion=trialVersion 区分。
        /// </summary>
        private async Task WriteHealedTrialRecordAsync(
            TestCaseRunResultEntity source, int stepNo, long suiteId,
            Dictionary<string, string> variableMapping, int trialVersion)
        {
            var lockEntity = new LockTestCaseQueryEntity
            {
                TestCaseId = source.TestCaseId,
                EnvironmentId = source.EnvironmentId,
                RunGuid = source.RunGuid,
                // P-Fix-LockLogicalRunGuid: 复制 source 的 LogicalRunGuid（与 WriteLockRecordAsync 对齐）
                LogicalRunGuid = source.LogicalRunGuid,
                Scheme = source.Scheme,
                TestCase = source.TestCase,
                Certificate = source.Certificate,
                TestSteps = source.TestSteps,
                ExpectResult = source.ExpectResult,
                TestScript = !string.IsNullOrEmpty(source.TestScript)
                    ? ScriptHelper.StripDebugLogs(ScriptHelper.ReplaceHost(source.TestScript))
                    : source.TestScript,
                ActualResult = source.ActualResult,
                MCPToolCallName = source.MCPToolCallName,
                MCPToolCallInput = source.MCPToolCallInput,
                UseMCPToolCall = source.UseMCPToolCall,
                DomeFileUrl = source.DomeFileUrl,
                ScreenShortUrl = source.ScreenShortUrl,
                GenPhase_TestScript = !string.IsNullOrEmpty(source.GenPhase_TestScript)
                    ? ScriptHelper.StripDebugLogs(source.GenPhase_TestScript)
                    : source.GenPhase_TestScript,
                IsStepLock = false,           /* 试用期：未正式锁定 */
                StepNo = stepNo,
                LockVersion = trialVersion,   /* 试用期版本号 */
                SuiteId = suiteId
            };
            await _lockTestCaseQueryService.SaveForm(lockEntity);
        }

        /// <summary>
        /// Validate that RunResult.TestSteps action verb is consistent with MCPToolCallInput intent action.
        /// Defense against RunResult internal misalignment (TestSteps=click but MCPToolCallInput=select intent).
        ///
        /// Logic:
        ///   1. Extract action verb from TestSteps (click/select/fill/navigate/verify)
        ///   2. Parse MCPToolCallInput JSON to extract intent.action
        ///   3. If both have action verbs and they differ → misaligned → return false
        ///   4. If MCPToolCallInput is empty or unparseable → return true (no intent to compare, allow lock)
        /// </summary>
        private static bool IsRunResultActionConsistent(string testSteps, string mcpToolCallInput)
        {
            if (string.IsNullOrEmpty(mcpToolCallInput)) return true;

            try
            {
                /* Parse MCPToolCallInput: {"intent":"{\"action\":\"click\",...}"} or {"intent":{"action":"click",...}} */
                var outer = Newtonsoft.Json.Linq.JObject.Parse(mcpToolCallInput);
                var intentToken = outer["intent"];
                if (intentToken == null) return true;

                string intentAction = null;
                if (intentToken.Type == Newtonsoft.Json.Linq.JTokenType.String)
                {
                    var inner = Newtonsoft.Json.Linq.JObject.Parse((string)intentToken);
                    intentAction = inner["action"]?.ToString();
                }
                else if (intentToken.Type == Newtonsoft.Json.Linq.JTokenType.Object)
                {
                    intentAction = ((Newtonsoft.Json.Linq.JObject)intentToken)["action"]?.ToString();
                }

                if (string.IsNullOrEmpty(intentAction)) return true;

                /* Extract action verb from TestSteps (case-insensitive) */
                // P-Fix-CJKKeywords: 中英文双语 — 点击/选择/填写/输入/导航/跳转/验证/检查
                string stepsLower = testSteps.ToLowerInvariant();
                bool stepsHasClick = stepsLower.Contains("click") || stepsLower.Contains("点击");
                bool stepsHasSelect = stepsLower.Contains("select") || stepsLower.Contains("选择");
                bool stepsHasFill = stepsLower.Contains("fill") || stepsLower.Contains("input")
                    || stepsLower.Contains("填写") || stepsLower.Contains("输入");
                bool stepsHasNavigate = stepsLower.Contains("navigate") || stepsLower.Contains("go to")
                    || stepsLower.Contains("导航") || stepsLower.Contains("跳转");
                bool stepsHasVerify = stepsLower.Contains("verify") || stepsLower.Contains("check")
                    || stepsLower.Contains("验证") || stepsLower.Contains("检查");

                string intentActionLower = intentAction.ToLowerInvariant();

                /* Check consistency: if TestSteps says click but intent says select → misaligned */
                if (stepsHasClick && intentActionLower == "select") return false;
                if (stepsHasSelect && intentActionLower == "click") return false;
                if (stepsHasFill && intentActionLower != "fill" && intentActionLower != "input" && intentActionLower != "type") return false;
                if (stepsHasNavigate && intentActionLower != "navigate" && intentActionLower != "click") return false;
                if (stepsHasVerify && intentActionLower != "verify" && intentActionLower != "assert") return false;

                return true;
            }
            catch
            {
                /* JSON parse failure → can't validate, allow lock (avoid false negatives) */
                return true;
            }
        }
    }
}
