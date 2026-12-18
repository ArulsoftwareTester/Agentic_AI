using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    internal class OrchestratorResultService
    {
        private readonly TestCaseRunResultBLL _runResultBll;
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBll;
        private readonly TestCaseCurrentRunningBLL _currentRunningBll;
        private readonly ExecutionTraceBLL _executionTraceBll;
        private readonly DebugInfoBLL _debugBll;
        private readonly ClosedLoopService _closedLoopService;

        /* Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
         * 同一次 run 内 SaveRunResult 会被多步调用，缓存 LogicalRunGuid 避免重复查 RunHistory。
         * Key=RunGuid, Value=LogicalRunGuid。Run 结束时由 FinalizeRunStatus 清理。 */
        private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, string> _logicalRunGuidCache
            = new System.Collections.Concurrent.ConcurrentDictionary<string, string>();

        /* P-Phase2FailFast: track cases where Phase2 failed (session not established),
         * so MarkRecordingStatusAsync can skip Recording (no session to record).
         * Spec: session-lifecycle-root-cause-fix/spec.md Change 2.
         * Key=RunGuid, Value=true (always true when present).
         * Set by CaseExecutionOrchestrator when Phase2_Login throws or when the
         * post-Phase2 session verification fails. Cleared in the finally block of
         * ExecuteCaseAsync.
         * This mirrors the ClosedLoopService._healedStepNosByRunGuid pattern. */
        private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, bool> _phase2FailedByRunGuid
            = new System.Collections.Concurrent.ConcurrentDictionary<string, bool>();

        /* Task 2 SubTask 2.7: Lock for serializing writes to
         * failure_classification_report.json. Multiple case runs (each in its
         * own thread) can fail concurrently and write to the same per-project
         * file. The Read-Modify-Write pattern is not thread-safe without a
         * lock — concurrent writes would race and lose entries.
         * SemaphoreSlim(1,1) allows async-friendly serialization. */
        private static readonly SemaphoreSlim _failureReportLock = new SemaphoreSlim(1, 1);

        /// <summary>
        /// Mark the given runGuid as having a Phase2 failure. Called by
        /// CaseExecutionOrchestrator when Phase2_Login throws or when the
        /// post-Phase2 session verification fails.
        /// After this call, MarkRecordingStatusAsync will skip Recording for
        /// this runGuid (no session exists to record).
        /// </summary>
        public static void MarkPhase2Failed(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return;
            _phase2FailedByRunGuid.TryAdd(runGuid, true);
        }

        /// <summary>
        /// Check whether the given runGuid has a Phase2 failure marker.
        /// Used by MarkRecordingStatusAsync to decide whether to skip Recording.
        /// </summary>
        public static bool IsPhase2Failed(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return false;
            return _phase2FailedByRunGuid.TryGetValue(runGuid, out var failed) && failed;
        }

        /// <summary>
        /// Clear the Phase2 failure marker for the given runGuid. Called by
        /// CaseExecutionOrchestrator in the finally block of ExecuteCaseAsync
        /// to prevent dictionary growth across runs.
        /// </summary>
        public static void ClearPhase2Failed(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return;
            _phase2FailedByRunGuid.TryRemove(runGuid, out _);
        }

        public OrchestratorResultService(
            TestCaseRunResultBLL runResultBll,
            TestCaseRunHistoryEntityBLL runHistoryBll,
            TestCaseCurrentRunningBLL currentRunningBll,
            ExecutionTraceBLL executionTraceBll,
            DebugInfoBLL debugBll)
        {
            _runResultBll = runResultBll;
            _runHistoryBll = runHistoryBll;
            _currentRunningBll = currentRunningBll;
            _executionTraceBll = executionTraceBll;
            _debugBll = debugBll;
            _closedLoopService = new ClosedLoopService();
        }

        private static int? ParseNumberedStepNo(string testSteps)
        {
            if (string.IsNullOrWhiteSpace(testSteps)) return null;
            var text = testSteps.TrimStart();
            var digitCount = 0;
            while (digitCount < text.Length && char.IsDigit(text[digitCount]))
                digitCount++;
            if (digitCount == 0 || digitCount >= text.Length)
                return null;

            var separator = text[digitCount];
            if (separator != '.' && separator != ')' && separator != ':' && separator != '：')
                return null;
            return int.TryParse(text.Substring(0, digitCount), out var stepNo)
                ? stepNo : null;
        }
        public virtual async Task SaveRunResult(
            string runGuid, string scheme, string testCase, string certificate,
            string testSteps, string expectResult, string testScript,
            string actualResult, string domeFileUrl, string screenshotUrl,
            long testCaseId, long environmentId, long suiteId = 0,
            string mcpToolCallName = "", int useMcpToolCall = 0, string mcpToolCallInput = "",
            string genPhaseTestScript = null,
            bool isLockedStep = false,
            bool matchExistingByStepNumber = false)
        {
            try
            {
                /* Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
                 * 通过 runGuid 反查 RunHistory 拿 LogicalRunGuid，写入 RunResult。
                 * 同一次 run 内多次 SaveRunResult 调用复用同一 LogicalRunGuid（缓存）。 */
                var logicalRunGuid = await ResolveLogicalRunGuidAsync(runGuid);

                /* P-Fix-LockReuseRunResult: locked step 复用历史 RunResult 记录（update 而非 insert）。
                 * 原因：locked step 的 GenPhase_TestScript 在 lock 时已固化，不应被本次 run 覆盖。
                 * 实现：通过 LogicalRunGuid + TestSteps 定位历史 RunResult 记录，
                 *   - 找到：设置 entity.Id = 历史 Id（SaveForm 走 Update 分支），
                 *           GenPhase_TestScript 用历史值（保留原值不变），
                 *           其他执行类字段（RunGuid/ActualResult/TestScript/ScreenShot 等）update 为本次值。
                 *   - 未找到（首次 lock 或历史被清理）：fallback 走 insert 新记录，
                 *           GenPhase_TestScript 用传入值（locked step 传入 null）。
                 * 用户语义："就是这条记录在 run result 里面不用变的，新的 runguid 会 update 进来到对应的 runguid 字段"。 */
                TestCaseRunResultEntity existingEntity = null;
                if (isLockedStep && !string.IsNullOrEmpty(logicalRunGuid))
                {
                    try
                    {
                        var historyList = await _runResultBll.GetList(new TestCaseRunResultListParam
                        {
                            LogicalRunGuid = logicalRunGuid,
                            TestCaseId = testCaseId
                        });
                        existingEntity = historyList.Data?
                            .Where(r => r.TestSteps == testSteps)
                            .OrderByDescending(r => r.Id)
                            .FirstOrDefault();
                        if (existingEntity != null)
                        {
                            LogHelper.Info(
                                $"[ResultService] runGuid={runGuid}, LogicalRunGuid={logicalRunGuid}, " +
                                $"StepNo={testSteps}: reuse historical RunResult Id={existingEntity.Id}, " +
                                $"GenPhase_TestScript preserved (len={existingEntity.GenPhase_TestScript?.Length ?? 0})");
                        }
                        else
                        {
                            LogHelper.Warn(
                                $"[ResultService] runGuid={runGuid}, LogicalRunGuid={logicalRunGuid}, " +
                                $"TestSteps='{testSteps}': locked step but no historical RunResult found, fallback to insert");
                        }
                    }
                    catch (Exception histEx)
                    {
                        LogHelper.Error(
                            $"[ResultService] runGuid={runGuid}, query historical RunResult failed: {histEx.Message}, fallback to insert");
                    }
                }
                else if (!string.IsNullOrEmpty(runGuid))
                {
                    /* P-Fix-UpdateOnDuplicate: 非 locked step 时，检查同 RunGuid + TestSteps 的已有记录。
                     * 场景：verify step 先由 VerifyEngine 写入 passed 记录，
                     * 然后 L1Verify/PageVerify 检测到失败时再次调用 SaveRunResult。
                     * 如果不 update 而是 insert 新记录，前端会看到两条同 step 的记录，
                     * 取到 passed 的那条导致显示错误。
                     * 修复：找到已有记录时走 update 分支，把 ActualResult 改为最新值。 */
                    try
                    {
                        var existingList = await _runResultBll.GetList(new TestCaseRunResultListParam
                        {
                            RunGuid = runGuid,
                            TestCaseId = testCaseId
                        });
                        var requestedStepNo = matchExistingByStepNumber
                            ? ParseNumberedStepNo(testSteps) : null;
                        existingEntity = existingList.Data?
                            .Where(r => r.TestSteps == testSteps
                                || (requestedStepNo.HasValue
                                    && ParseNumberedStepNo(r.TestSteps) == requestedStepNo))
                            .OrderByDescending(r => r.Id)
                            .FirstOrDefault();
                        if (existingEntity != null)
                        {
                            LogHelper.Info(
                                $"[ResultService] runGuid={runGuid}, StepNo={testSteps}: " +
                                $"update existing RunResult Id={existingEntity.Id} (avoid duplicate insert)");
                        }
                    }
                    catch (Exception dupEx)
                    {
                        LogHelper.Warn(
                            $"[ResultService] runGuid={runGuid}, query existing RunResult failed: {dupEx.Message}, fallback to insert");
                    }
                }

                var entity = new TestCaseRunResultEntity
                {
                    RunGuid = runGuid,
                    LogicalRunGuid = logicalRunGuid,
                    Scheme = scheme,
                    Certificate = certificate,
                    TestCase = testCase,
                    TestScript = testScript,
                    TestSteps = testSteps,
                    ExpectResult = expectResult,
                    ActualResult = actualResult,
                    DomeFileUrl = domeFileUrl,
                    ScreenShortUrl = screenshotUrl,
                    EnvironmentId = environmentId,
                    TestCaseId = testCaseId,
                    SuiteId = suiteId,
                    /* MCP 工具调用信息 (对应 Dify YAML 中的 MCPToolCallName/UseMCPToolCall/MCPToolCallInput) */
                    MCPToolCallName = mcpToolCallName,
                    UseMCPToolCall = useMcpToolCall,
                    MCPToolCallInput = mcpToolCallInput,
                    /* P-Fix-LockReuseRunResult: locked step 复用历史 GenPhase_TestScript；
                     * 非 locked step 或未找到历史记录时用传入值。 */
                    GenPhase_TestScript = existingEntity?.GenPhase_TestScript ?? genPhaseTestScript
                };

                /* P-Fix-LockReuseRunResult: 找到历史记录时设置 Id，SaveForm 走 Update 分支。 */
                if (existingEntity != null)
                {
                    entity.Id = existingEntity.Id;
                }

                await _runResultBll.SaveForm(entity);

                /* P-ClosedLoopAwaitFix (Spec: closed-loop-session-release-decoupling Change 2):
                 * Await TryCloseLoopAsync directly instead of fire-and-forget Task.Run.
                 * Reason: fire-and-forget created a race condition where ClosedLoopService
                 * released session in the background while Orchestrator continued to next
                 * step → "Session does not exist" error. Await ensures RunStatus=Finished
                 * is committed before Orchestrator step loop checks it.
                 * Performance: TryCloseLoopAsync returns in <1ms for non-terminal steps
                 * (only 2 string comparisons), so no throughput impact. */
                try
                {
                    await _closedLoopService.TryCloseLoopAsync(
                        runGuid, testSteps, actualResult, testCaseId, environmentId);
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"[ResultService] runGuid={runGuid}, closed-loop failed: {ex.Message}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[ResultService] runGuid={runGuid}, failed to save run result: {ex.Message}");
            }
        }

        /// <summary>
        /// B5 fix: Mark RunStatus = Recording BEFORE SaveRunResult is called.
        /// Reason: SaveRunResult now awaits TryCloseLoopAsync (P-ClosedLoopAwaitFix),
        /// which will set RunStatus=Finished if the step failed. If we don't mark
        /// Recording first, ClosedLoop would mark Finished → recording panel disappears.
        /// Sequence: MarkRecording → SaveRunResult → await TryCloseLoopAsync (sees Recording, skips FinalizeAsync).
        /// </summary>
        public async Task MarkRecordingStatusAsync(string runGuid)
        {
            /* P-Phase2FailFast: if Phase2 failed (session not established), skip
             * Recording entirely. There is no browser session to record — the
             * recorder cannot capture steps on a non-existent page. Allowing
             * Recording here would put the case into Recording state with no
             * way to actually record, blocking the ClosedLoop from finalizing.
             * Spec: session-lifecycle-root-cause-fix/spec.md Change 2. */
            if (IsPhase2Failed(runGuid))
            {
                LogHelper.Info(
                    $"[ResultService] runGuid={runGuid}, skipping Recording status " +
                    $"(Phase2 failed, no session to record)");
                return;
            }

            var runHistory = await _runHistoryBll.GetEntityByRunGuid(runGuid);
            if (runHistory?.Data == null
                || runHistory.Data.RunStatus == TestCaseRunStatus.Finished
                || runHistory.Data.RunStatus == TestCaseRunStatus.Recording)
                return;

            runHistory.Data.RunStatus = TestCaseRunStatus.Recording;
            await _runHistoryBll.SaveForm(runHistory.Data);
            LogHelper.Info(
                $"[ResultService] runGuid={runGuid}, marked RunStatus=Recording (recording triggered before save failed result)");
        }

        /// <summary>
        /// Reset RunStatus from Recording back to Running after recording completes
        /// (normal stop, timeout, or Force Stop). This is the symmetric counterpart of
        /// <see cref="MarkRecordingStatusAsync"/>. Without this reset, ClosedLoopService's
        /// B5 fix (<c>RunStatus == Recording</c> → return early) would skip AutoLock.
        /// Spec: three-run-isolation/spec.md REQ-F4.
        /// </summary>
        public async Task ResetRecordingStatusAsync(string runGuid)
        {
            var runHistory = await _runHistoryBll.GetEntityByRunGuid(runGuid);
            if (runHistory?.Data == null
                || runHistory.Data.RunStatus != TestCaseRunStatus.Recording)
                return;

            runHistory.Data.RunStatus = TestCaseRunStatus.Running;
            // P-Fix-StartRunTimeEpoch0 (2026-08-31): every persistence that flips RunStatus to
            // Running must also carry a real StartRunTime. Legacy rows may still hold the epoch
            // sentinel (1970-01-01) or null — repair both; never overwrite a real start time.
            if (!runHistory.Data.StartRunTime.HasValue
                || runHistory.Data.StartRunTime == GlobalConstant.DefaultTime)
            {
                runHistory.Data.StartRunTime = DateTime.Now;
            }
            await _runHistoryBll.SaveForm(runHistory.Data);
            LogHelper.Info(
                $"[ResultService] runGuid={runGuid}, reset RunStatus from Recording to Running (recording ended)");
        }

        /// <summary>
        /// 通过 RunGuid 反查 RunHistory 获取 LogicalRunGuid，带进程内缓存。
        /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
        /// </summary>
        private async Task<string> ResolveLogicalRunGuidAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
                return null;

            if (_logicalRunGuidCache.TryGetValue(runGuid, out var cached))
                return cached;

            try
            {
                var runHistory = await _runHistoryBll.GetEntityByRunGuid(runGuid);
                var logical = runHistory?.Data?.LogicalRunGuid;
                if (!string.IsNullOrEmpty(logical))
                {
                    _logicalRunGuidCache.TryAdd(runGuid, logical);
                    return logical;
                }
                // RunHistory 没有 LogicalRunGuid（旧数据），回填一个新值并保存
                if (runHistory?.Data != null)
                {
                    logical = Guid.NewGuid().ToString();
                    runHistory.Data.LogicalRunGuid = logical;
                    await _runHistoryBll.SaveForm(runHistory.Data);
                    _logicalRunGuidCache.TryAdd(runGuid, logical);
                    LogHelper.Info($"[ResultService] Backfilled LogicalRunGuid for RunHistory: runGuid={runGuid}, logicalRunGuid={logical}");
                    return logical;
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[ResultService] ResolveLogicalRunGuidAsync failed: runGuid={runGuid}, {ex.Message}");
            }
            return null;
        }

        public virtual async Task FinalizeRunStatus(
            string runGuid,
            TData<TestCaseRunHistoryEntity> runHistoryEntity,
            long testCaseId,
            long environmentId,
            long suiteId,
            int expectedStepCount,
            List<StepExecutionResult> allStepResults)
        {
            try
            {
                var runResultList = await _runResultBll.GetList(
                    new TestCaseRunResultListParam { RunGuid = runGuid });

                if (runResultList?.Data == null || runResultList.Data.Count == 0)
                    return;

                var results = runResultList.Data;

                bool isFinish = results.Any(t =>
                    !string.IsNullOrEmpty(t.TestSteps) &&
                    t.TestSteps.TrimStart().StartsWith("end", StringComparison.OrdinalIgnoreCase));

                if (!isFinish) return;

                var failCount = results.Count(t =>
                {
                    try
                    {
                        var decoded = SecurityHelper.Base64Decoded(t.ActualResult ?? "");
                        return !decoded.Contains("\"status\":\"passed\"")
                            && !decoded.Contains("\"status\": \"passed\"");
                    }
                    catch { return true; }
                });

                var auxiliaryStepCount = StepClassificationHelper.CountAuxiliarySteps(
                    results.Select(r => r.TestSteps ?? string.Empty));

                bool isSuccess = !results.Any(t =>
                {
                    if (StepClassificationHelper.IsAuxiliaryStep(t.TestSteps ?? string.Empty))
                        return false;
                    try
                    {
                        var decoded = SecurityHelper.Base64Decoded(t.ActualResult ?? "");
                        return !decoded.Contains("\"status\":\"passed\"")
                            && !decoded.Contains("\"status\": \"passed\"");
                    }
                    catch { return true; }
                });

                if (isSuccess)
                {
                    var actualTestStepCount = results.Count(t =>
                        !StepClassificationHelper.IsAuxiliaryStep(t.TestSteps ?? string.Empty));
                    if (actualTestStepCount < expectedStepCount)
                        isSuccess = false;
                }

                foreach (var r in allStepResults)
                {
                    if (r.Status == "failed")
                    {
                        isSuccess = false;
                        break;
                    }
                }

                if (runHistoryEntity?.Data != null)
                {
                    if (runHistoryEntity.Data.RunStatus == TestCaseRunStatus.Finished)
                    {
                        LogHelper.Info(
                            $"[ResultService] runGuid={runGuid}, already finalized by ClosedLoopService, skipping");
                        return;
                    }
                    if (runHistoryEntity.Data.RunResult == TestCaseRunResult.Cancelled)
                    {
                        LogHelper.Info(
                            $"[ResultService] runGuid={runGuid}, run already cancelled, skipping FinalizeRunStatus override");
                        return;
                    }
                    runHistoryEntity.Data.RunStatus = TestCaseRunStatus.Finished;
                    runHistoryEntity.Data.RunResult = isSuccess
                        ? TestCaseRunResult.Success : TestCaseRunResult.Failure;
                    runHistoryEntity.Data.EndRunTime = DateTime.Now;

                    /* P-Fix-StalePostResult: a succeeded run must not keep the PreExec
                     * error text written by an earlier transient attempt on the same
                     * RunHistory row (AutoJob outer catch writes it before the retry
                     * succeeds). Evidence: concurrent batch 2026-08-30 13:0x — case
                     * ...351360 finalized Success but PostResult still showed
                     * "PreExec error: ...". This is the PRIMARY success writer for
                     * normally-executed cases; the UpdateTestCaseRunResultToBatchDetailJob
                     * cleanup never fires here because that job skips already-finalized
                     * rows. Clear only the known stale prefix so richer messages survive. */
                    if (isSuccess
                        && !string.IsNullOrEmpty(runHistoryEntity.Data.PostResult)
                        && runHistoryEntity.Data.PostResult.StartsWith("PreExec error", StringComparison.OrdinalIgnoreCase))
                    {
                        runHistoryEntity.Data.PostResult = null;
                    }

                    /* P-Fix-StaleFailureAnalysis: a succeeded run must not keep failure
                     * diagnosis fields written mid-run. When a step fails transiently
                     * (e.g. verify mismatch before StepVariables resolution, then the
                     * retry passes), InvokeAutoAiSuggestionAsync already wrote
                     * IssueSummary/AiSuggestion via WriteAnalysisToDbAsync. Final
                     * Success with a residual "I found the problem — Step N failed"
                     * summary misleads triage (DB evidence: batch 2026-08-30 16:26,
                     * 3 Success rows carrying Step4 Value-mismatch summaries). */
                    if (isSuccess)
                    {
                        FailureAnalysisBLL.ClearStaleFailureAnalysis(runHistoryEntity.Data);
                    }

                    /* Task 2: IntentDirect-failure → diagnostic-SOP closed loop.
                     * Spec: restore-llm-fallback-with-throttling-and-incremental-harness
                     *
                     * When the case fails AND the diagnostic closed-loop feature flag
                     * is enabled, transition RunStatus to FailedDiagnosticPending
                     * (instead of Finished) so DiagnosticWorker can pick it up.
                     *
                     * FailedDiagnosticPending is a TERMINAL post-execution state:
                     *   - Browser session already released (Phase4 ran before this)
                     *   - CurrentRunning already deleted (step below)
                     *   - AutoJob query (RunStatus == Running) does NOT pick it up
                     *   - ClosedLoopService.FinalizeAsync skips it (terminal guard)
                     *
                     * DiagnosticWorker scans FailedDiagnosticPending every 60s,
                     * calls FailureAnalysisBLL.GetAiSuggestionAsync, stores the
                     * result as DiagnosticReport JSON, then transitions to
                     * FailedDiagnosticReady (awaiting user review).
                     *
                     * Feature flag default OFF (legacy behavior: failure → Finished).
                     * Set ENABLE_DIAGNOSTIC_CLOSED_LOOP=1 to enable Task 2 closed loop.
                     */
                    if (!isSuccess && DiagnosticClosedLoopConfig.IsEnabled())
                    {
                        runHistoryEntity.Data.RunStatus = TestCaseRunStatus.FailedDiagnosticPending;
                        LogHelper.Info(
                            $"[IntentDirectFallback] runGuid={runGuid}, case failed → " +
                            $"RunStatus=FailedDiagnosticPending (DiagnosticWorker will pick up)");
                    }

                    /* P-Fix-PatternA-ClosedLoop: When execution fails via ClosedLoop path (not WriteFailedEndAndCleanup),
                     * PostResult must be set with the first failed step's details so BuildFailureMessage can surface it.
                     * Without this, PostResult remains empty -> front-end shows "Unknown failure - no detailed error
                     * information available" instead of the actual error. */
                    if (!isSuccess)
                    {
                        try
                        {
                            var firstFailedStep = allStepResults.FirstOrDefault(r => r.Status == "failed");
                            if (firstFailedStep != null)
                            {
                                var stepDesc = results.FirstOrDefault(r =>
                                    !string.IsNullOrEmpty(r.TestSteps))?.TestSteps ?? "";
                                if (stepDesc.Length > 150) stepDesc = stepDesc.Substring(0, 150);
                                var reason = firstFailedStep.Reason ?? "";
                                if (reason.Length > 300) reason = reason.Substring(0, 300);
                                runHistoryEntity.Data.PostResult =
                                    $"Step {firstFailedStep.StepNo} failed: {stepDesc} | {reason}";
                            }
                            else
                            {
                                runHistoryEntity.Data.PostResult = "One or more steps did not pass";
                            }
                        }
                        catch (Exception postEx)
                        {
                            LogHelper.Warn(
                                $"[ResultService] runGuid={runGuid}, failed to set PostResult: {postEx.Message}");
                        }
                    }

                    /* Phase 2.3: classify failure message for routing to fix target
                     * (env check / data refresh / harness review / default retry).
                     * On success PostResult may be empty → NONE. */
                    runHistoryEntity.Data.FailureCategory = FailureClassifier.ToDisplayString(
                        FailureClassifier.Classify(runHistoryEntity.Data.PostResult));

                    await _runHistoryBll.SaveForm(runHistoryEntity.Data);

                    /* Task 2 SubTask 2.7: Write runtime failure classification
                     * report (notes/{project}/harness/failure_classification_report.json)
                     * so the harness-side reader (FailureAnalysisBLL.GetHarnessClassificationAsync)
                     * and the offline harness pipeline can consume runtime failure
                     * categories. Only written when the case failed — successful
                     * runs have no failure to classify. Non-blocking: failure to
                     * write the report does not affect the run's RunStatus. */
                    if (!isSuccess)
                    {
                        try
                        {
                            var firstFailedStep = allStepResults.FirstOrDefault(r => r.Status == "failed");
                            int failedStepNo = firstFailedStep?.StepNo ?? 0;
                            await WriteFailureClassificationReport(
                                runGuid, runHistoryEntity, testCaseId,
                                failedStepNo, runHistoryEntity.Data.PostResult,
                                runHistoryEntity.Data.FailureCategory);
                        }
                        catch (Exception reportEx)
                        {
                            LogHelper.Warn(
                                $"[ResultService] runGuid={runGuid}, failure_classification_report " +
                                $"write failed (non-blocking): {reportEx.Message}");
                        }
                    }

                    LogHelper.Info(
                        $"[ResultService] runGuid={runGuid}, Closed-loop: RunStatus=Finished, RunResult={(isSuccess ? "Success" : "Failure")}");
                }

                try
                {
                    await _currentRunningBll.DeleteByTestCaseId(testCaseId, environmentId.ToString());
                    LogHelper.Info(
                        $"[ResultService] runGuid={runGuid}, Closed-loop: deleted CurrentRunning record");
                }
                catch (Exception crEx)
                {
                    LogHelper.Warn(
                        $"[ResultService] runGuid={runGuid}, failed to delete CurrentRunning: {crEx.Message}");
                }

                await _executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "ClosedLoop_Finalize", isSuccess ? "Success" : "Failure",
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        isSuccess,
                        expectedStepCount,
                        failCount,
                        auxiliaryStepCount,
                        actualResults = allStepResults.Select(r => new { r.StepNo, r.Status })
                    }));

                // Step-level DebugInfo is already written by StepExecutor (with action, MCP tool, etc.)
                // No need to write duplicate entries here

                // P-AutoResolve: auto-resolve stale CapabilityGaps after a successful run.
                // If this test case passed, any open gap that was last seen BEFORE this run
                // started is likely fixed — the error did not recur. Only failure-related
                // gap types (2=BuilderFailure, 5=FailureClassification, 7=DryRunFailure)
                // are auto-resolved; CoverageGap and OntologyGap need manual verification.
                if (isSuccess)
                {
                    try
                    {
                        long projectId = runHistoryEntity?.Data?.ProjectId ?? 0;
                        DateTime runStartTime = runHistoryEntity?.Data?.StartRunTime ?? DateTime.Now;
                        if (projectId > 0)
                        {
                            var projectBll = new ProjectBLL();
                            var projectEntity = await projectBll.GetEntity(projectId);
                            string projectName = projectEntity?.Data?.Name;
                            if (!string.IsNullOrEmpty(projectName))
                            {
                                var capGapBll = new CapabilityGapBLL();
                                var autoResult = await capGapBll.AutoResolveGapsAfterSuccessfulRunAsync(
                                    projectName, runStartTime, runGuid);
                                LogHelper.Info(
                                    $"[ResultService] runGuid={runGuid}, auto-resolve: {autoResult.Message}");
                            }
                        }
                    }
                    catch (Exception arEx)
                    {
                        LogHelper.Warn(
                            $"[ResultService] runGuid={runGuid}, auto-resolve failed (non-blocking): {arEx.Message}");
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[ResultService] runGuid={runGuid}, FinalizeRunStatus failed: {ex.Message}");
            }
            finally
            {
                // Spec: Option C — run 结束时清理 LogicalRunGuid 缓存，避免内存泄漏
                _logicalRunGuidCache.TryRemove(runGuid, out _);
            }
        }

        public virtual async Task WriteFailedEndAndCleanup(
            string runGuid,
            TData<TestCaseRunHistoryEntity> runHistoryEntity,
            string scheme, string testCase, string certificate,
            long testCaseId, long environmentId, long suiteId,
            string errorMessage, string debugTitle)
        {
            try
            {
                await SaveRunResult(runGuid, scheme, testCase, certificate,
                    "end", "", "",
                    SecurityHelper.Base64Encoded(
                        JsonConvert.SerializeObject(new { status = "failed", error = errorMessage })),
                    "", "", testCaseId, environmentId, suiteId);

                if (runHistoryEntity?.Data != null)
                {
                    if (runHistoryEntity.Data.RunResult == TestCaseRunResult.Cancelled)
                    {
                        LogHelper.Info(
                            $"[ResultService] runGuid={runGuid}, run already cancelled, skipping WriteFailedEndAndCleanup override");
                        return;
                    }
                    runHistoryEntity.Data.RunStatus = TestCaseRunStatus.Finished;
                    runHistoryEntity.Data.RunResult = TestCaseRunResult.Failure;
                    runHistoryEntity.Data.EndRunTime = DateTime.Now;
                    /* P-Fix-PatternA: Write errorMessage to PostResult so BuildFailureMessage can surface it.
                     * Without this, PostResult remains empty → front-end shows "Unknown failure - no
                     * detailed error information available" instead of the actual error. */
                    runHistoryEntity.Data.PostResult = errorMessage;
                    /* Phase 2.3: classify failure message for routing to fix target
                     * (env check / data refresh / harness review / default retry).
                     *
                     * P2-LoginFailShortCircuit: respect a pre-set FailureCategory (e.g.,
                     * "LoginFailed" stamped by CaseExecutionOrchestrator.BeginRunAsync for
                     * Phase2 failures). The sentinel distinguishes "case never reached
                     * execution" from the FailureClassifier's ENV/TEST_DATA/EXEC buckets.
                     * Spec: batch-run-zero-pass-rate-fix Task 2. */
                    if (string.IsNullOrEmpty(runHistoryEntity.Data.FailureCategory))
                    {
                        runHistoryEntity.Data.FailureCategory = FailureClassifier.ToDisplayString(
                            FailureClassifier.Classify(errorMessage));
                    }

                    await _runHistoryBll.SaveForm(runHistoryEntity.Data);

                    /* Task 2 SubTask 2.7: Write runtime failure classification
                     * report (notes/{project}/harness/failure_classification_report.json).
                     * WriteFailedEndAndCleanup handles early failures (standardize
                     * failure, env not found, Phase2 login failure, etc.) where
                     * there is no specific failed step. failedStep=0 indicates
                     * a whole-case failure (not tied to a specific step). */
                    try
                    {
                        await WriteFailureClassificationReport(
                            runGuid, runHistoryEntity, testCaseId,
                            0, errorMessage,
                            runHistoryEntity.Data.FailureCategory);
                    }
                    catch (Exception reportEx)
                    {
                        LogHelper.Warn(
                            $"[ResultService] runGuid={runGuid}, failure_classification_report " +
                            $"write failed (non-blocking): {reportEx.Message}");
                    }
                }

                try
                {
                    await _currentRunningBll.DeleteByTestCaseId(testCaseId, environmentId.ToString());
                }
                catch { }

                _ = Task.Run(async () =>
                {
                    try
                    {
                        await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                        {
                            DebugInfoCollector.ExecutionFailed(
                                debugTitle,
                                testCaseId, testCase, null, null, errorMessage,
                                "Check logs for details")
                        }, runGuid);
                    }
                    catch { }
                });
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[ResultService] runGuid={runGuid}, WriteFailedEndAndCleanup failed: {ex.Message}");
            }
            finally
            {
                // P-Fix-CacheLeak: 失败路径走 WriteFailedEndAndCleanup 不进 FinalizeRunStatus，
                // 必须在此清理缓存，与 FinalizeRunStatus 的 finally 对称，避免每次失败的 run 泄漏一项。
                _logicalRunGuidCache.TryRemove(runGuid, out _);
            }
        }

        /// <summary>
        /// Task 2 SubTask 2.7: Write a runtime failure classification entry to
        /// notes/{project}/harness/failure_classification_report.json.
        ///
        /// Called from <see cref="WriteFailedEndAndCleanup"/> (early failures:
        /// standardize failure, env not found, Phase2 login failure, etc.)
        /// and <see cref="FinalizeRunStatus"/> (execution failures: step
        /// TimeoutError, step_execution_error, etc.). Bridges runtime failure
        /// categories (FailureClassifier.Classify → ENV / TEST_DATA / EXEC /
        /// HARNESS) back to the harness so the harness-side reader
        /// (FailureAnalysisBLL.GetHarnessClassificationAsync) and the offline
        /// harness pipeline can consume them.
        ///
        /// Report file format (JSON array, one entry per failed case):
        /// <code>
        /// [{
        ///   "case_id": "1001",
        ///   "run_guid": "abc-123",
        ///   "failure_category": "EXEC",
        ///   "root_cause": "Step 3 failed: ...",
        ///   "failed_step": 3,
        ///   "error_message": "TimeoutError: ...",
        ///   "run_batch_guid": "batch-xyz",
        ///   "recorded_at": "2026-08-17T..."
        /// }]
        /// </code>
        ///
        /// Idempotency: if an entry with the same run_guid already exists
        /// (e.g. from a prior write in the same run), it is replaced — this
        /// prevents duplicate entries when WriteFailedEndAndCleanup and
        /// FinalizeRunStatus both fire for the same runGuid.
        ///
        /// Non-blocking: any IO or parse failure is logged as a warning and
        /// swallowed. The run's RunStatus is already persisted; this report
        /// is supplementary (for the harness to consume offline).
        ///
        /// Path resolution: mirrors FailureAnalysisBLL.CmpRepoRoot — env-var
        /// override (HARNESS_SCRIPTS_DIR) first, then a relative path walked
        /// up from AppContext.BaseDirectory to the sibling
        /// CN_Digital_AITesting_MCPPlaywrightCMP repo. Project slug is
        /// resolved via ProjectBLL.GetEntity + CapabilityGapBLL.NormalizeProjectName
        /// (same as FailureAnalysisBLL.ResolveProjectNameAsync).
        /// </summary>
        /// <param name="runGuid">RunGuid of the failed run.</param>
        /// <param name="runHistoryEntity">RunHistory entity (TData wrapper).
        /// Must contain ProjectId (for project slug resolution) and
        /// RunBatchGuid (recorded for diagnostics). May be null — method
        /// returns early.</param>
        /// <param name="testCaseId">TestCaseId for the case_id field.</param>
        /// <param name="failedStep">1-based step number where the case failed.
        /// 0 indicates a whole-case failure (e.g. standardize failure, env
        /// not found) — not tied to a specific step.</param>
        /// <param name="errorMessage">Raw error message from the run.
        /// Truncated to 1000 chars for the error_message field and 500 chars
        /// for the root_cause field (to keep the report file small).</param>
        /// <param name="failureCategory">Pre-computed FailureCategory string
        /// (from FailureClassifier.ToDisplayString). When null/empty, the
        /// method re-classifies from errorMessage.</param>
        public virtual async Task WriteFailureClassificationReport(
            string runGuid,
            TData<TestCaseRunHistoryEntity> runHistoryEntity,
            long testCaseId,
            int failedStep,
            string errorMessage,
            string failureCategory = null)
        {
            // Spec: consistency-e2e-closure Task 4 SubTask 4.1 — entry log so the
            // E2E batch run can confirm WriteFailureClassificationReport is
            // actually triggered by the runtime (not just compiled in).
            // Without this log, "binary contains the symbol" would be the
            // only evidence — the same kind of self-deception this spec closes.
            LogHelper.Info(
                $"[ResultService] WriteFailureClassificationReport ENTRY — runGuid={runGuid}, " +
                $"testCaseId={testCaseId}, failedStep={failedStep}, " +
                $"failureCategory={failureCategory ?? "(will re-classify)"}, " +
                $"runHistoryId={runHistoryEntity?.Data?.Id ?? 0}");
            try
            {
                if (runHistoryEntity?.Data == null) return;
                var runHistory = runHistoryEntity.Data;

                // Resolve project slug (e.g. "testing_coworker") for the
                // notes/{project}/harness/ path. "unknown" or empty → skip
                // (can't write without knowing the project directory).
                string projectSlug = "unknown";
                long projectId = runHistory.ProjectId;
                if (projectId > 0)
                {
                    try
                    {
                        var projectBll = new ProjectBLL();
                        var projectEntity = await projectBll.GetEntity(projectId);
                        if (!string.IsNullOrEmpty(projectEntity?.Data?.Name))
                        {
                            projectSlug = CapabilityGapBLL.NormalizeProjectName(projectEntity.Data.Name);
                        }
                    }
                    catch (Exception projEx)
                    {
                        LogHelper.Warn(
                            $"[ResultService] WriteFailureClassificationReport: project resolve " +
                            $"failed (projectId={projectId}): {projEx.Message}");
                    }
                }
                if (string.IsNullOrEmpty(projectSlug) || projectSlug == "unknown")
                {
                    LogHelper.Debug(
                        $"[ResultService] runGuid={runGuid}, skipping failure_classification_report " +
                        $"write — project slug could not be resolved (projectId={projectId})");
                    return;
                }

                // Build path: <CmpRepoRoot>/notes/{project}/harness/failure_classification_report.json
                string cmpRepoRoot = Environment.GetEnvironmentVariable("HARNESS_SCRIPTS_DIR")
                    ?? Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..",
                        "..", "..", "CN_Digital_AITesting_MCPPlaywrightCMP"));
                string reportDir = Path.Combine(cmpRepoRoot, "notes", projectSlug, "harness");
                string reportPath = Path.Combine(reportDir, "failure_classification_report.json");

                // Determine failure category (re-classify if not provided)
                string category = failureCategory;
                if (string.IsNullOrEmpty(category))
                {
                    category = runHistory.FailureCategory;
                }
                if (string.IsNullOrEmpty(category))
                {
                    category = FailureClassifier.ToDisplayString(
                        FailureClassifier.Classify(errorMessage));
                }
                if (string.IsNullOrEmpty(category)) category = "EXEC";

                // Truncate error message to keep report file small
                string rootCause = TruncateForReport(errorMessage, 500);
                string errorMsgTrunc = TruncateForReport(errorMessage, 1000);

                // Build new entry as a Dictionary so we can serialize with
                // snake_case keys directly (no need for a DTO class).
                var newEntry = new Dictionary<string, object>
                {
                    ["case_id"] = testCaseId.ToString(),
                    ["run_guid"] = runGuid ?? "",
                    ["failure_category"] = category,
                    ["root_cause"] = rootCause ?? "",
                    ["failed_step"] = failedStep,
                    ["error_message"] = errorMsgTrunc ?? "",
                    ["run_batch_guid"] = runHistory.RunBatchGuid ?? "",
                    ["recorded_at"] = DateTime.UtcNow.ToString("O"),
                };

                // Read-modify-write under a lock to serialize concurrent
                // writes from different case runs.
                await _failureReportLock.WaitAsync();
                try
                {
                    // Read existing entries (or start fresh)
                    var entries = new List<Dictionary<string, object>>();
                    if (File.Exists(reportPath))
                    {
                        try
                        {
                            string existingJson = await File.ReadAllTextAsync(reportPath);
                            var existing = JsonConvert.DeserializeObject<List<Dictionary<string, object>>>(existingJson);
                            if (existing != null) entries = existing;
                        }
                        catch (Exception readEx)
                        {
                            // Malformed JSON — start fresh (don't lose new entry)
                            LogHelper.Warn(
                                $"[ResultService] failure_classification_report read failed " +
                                $"(path={reportPath}): {readEx.Message} — starting fresh");
                            entries = new List<Dictionary<string, object>>();
                        }
                    }

                    // Idempotency: remove any existing entry with the same run_guid
                    // (prevents duplicates when WriteFailedEndAndCleanup and
                    // FinalizeRunStatus both fire for the same runGuid).
                    entries.RemoveAll(e =>
                    {
                        var rg = e.TryGetValue("run_guid", out var v) ? v?.ToString() : null;
                        return !string.IsNullOrEmpty(rg) && rg == runGuid;
                    });

                    entries.Add(newEntry);

                    // Write file (create directory if missing)
                    Directory.CreateDirectory(reportDir);
                    string outputJson = JsonConvert.SerializeObject(entries, Formatting.Indented);
                    await File.WriteAllTextAsync(reportPath, outputJson, System.Text.Encoding.UTF8);

                    LogHelper.Info(
                        $"[ResultService] runGuid={runGuid}, wrote failure_classification_report.json " +
                        $"(path={reportPath}, case_id={testCaseId}, category={category}, " +
                        $"failed_step={failedStep}, total_entries={entries.Count})");
                }
                finally
                {
                    _failureReportLock.Release();
                }
            }
            catch (Exception ex)
            {
                // Non-blocking: the run's RunStatus is already persisted.
                // This report is supplementary (for harness consumption).
                LogHelper.Warn(
                    $"[ResultService] runGuid={runGuid}, WriteFailureClassificationReport " +
                    $"failed (non-blocking): {ex.Message}");
            }
        }

        /// <summary>
        /// Truncate a string to maxLength. Returns null when input is null.
        /// Used by WriteFailureClassificationReport to keep the report file
        /// small (error_message is capped at 1000 chars, root_cause at 500).
        /// </summary>
        private static string TruncateForReport(string s, int maxLength)
        {
            if (s == null) return null;
            if (s.Length <= maxLength) return s;
            return s.Substring(0, maxLength);
        }

        /// <summary>
        /// Build actionable suggestion from step failure reason.
        /// </summary>
        private static string BuildStepSuggestion(string reason)
        {
            if (string.IsNullOrEmpty(reason)) return "Check the step action and generated script";

            // Frontend validation: extract the field and value
            if (reason.Contains("Frontend validation failed", StringComparison.OrdinalIgnoreCase))
            {
                // e.g. "Frontend validation failed for 'Job Post Title': Existing name, please enter a unique name."
                var colonIdx = reason.IndexOf(':');
                if (colonIdx > 0)
                {
                    var fieldPart = reason.Substring(0, colonIdx).Trim();
                    var errorPart = reason.Substring(colonIdx + 1).Trim();
                    return $"{fieldPart}: {errorPart}. Use a unique value with a variable like {{timestamp}} or {{random}} to avoid duplicates.";
                }
            }

            // Timeout
            if (reason.Contains("timeout", StringComparison.OrdinalIgnoreCase))
                return "The operation timed out. Check if the page loaded correctly and the target element is visible.";

            // Element not found
            if (reason.Contains("not found", StringComparison.OrdinalIgnoreCase) ||
                reason.Contains("no element", StringComparison.OrdinalIgnoreCase))
                return "The target element was not found. Verify the page state and locator strategy.";

            // Session lost
            if (reason.Contains("session", StringComparison.OrdinalIgnoreCase) &&
                reason.Contains("not exist", StringComparison.OrdinalIgnoreCase))
                return "Browser session was lost. This may be caused by a page navigation or timeout. Consider re-login.";

            return reason;
        }
    }
}