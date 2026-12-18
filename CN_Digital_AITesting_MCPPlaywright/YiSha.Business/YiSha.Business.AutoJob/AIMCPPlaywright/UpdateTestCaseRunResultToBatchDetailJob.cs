using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    public class UpdateTestCaseRunResultToBatchDetailJob : IJobTask
    {
        private readonly IConfiguration _configuration;

        TestCaseCurrentRunningBLL testCaseCurrentRunningBLL = new TestCaseCurrentRunningBLL();
        TestCaseRunResultBLL testCaseRunResultBLL = new TestCaseRunResultBLL();
        TestCaseBLL testCaseBLL = new TestCaseBLL();
        TestCaseRunHistoryEntityBLL testCaseRunHistoryEntityBLL = new();
        AIWorkFlowBLL aiWorkFlowBLL = new AIWorkFlowBLL();
        MCPToolTestCaseStepRelationshipBLL mCPToolTestCaseStepRelationshipBLL = new();
        private MCPServerBLL mCPServerBLL = new();
        private MCPToolBLL mCPToolBLL = new();
        private readonly IBatchLockProcessor _batchLockProcessor = new BatchLockProcessor();
        private readonly ILockStatusProvider _lockStatusProvider = new LockStatusProvider(new TestCaseBLL(), new TestCaseRunResultBLL());
        private readonly ExecutionTraceBLL _executionTraceBLL = new ExecutionTraceBLL();
        private readonly DownstreamTriggerService _downstreamTriggerService = new DownstreamTriggerService();

        public UpdateTestCaseRunResultToBatchDetailJob(IConfiguration configuration = null)
        {
            _configuration = configuration;
        }

        public async Task<TData> Start()
        {
            try
            {
                TData obj = new TData();
                var runningList = await testCaseCurrentRunningBLL.GetList(new TestCaseCurrentRunningListParam());
                if (runningList != null && runningList.Data != null && runningList.Data.Count > 0)
                {
                    foreach (var item in runningList.Data)
                    {
                        try
                        {
                            var testCaseRunHistoryResult = await testCaseRunHistoryEntityBLL.GetEntityByRunGuid(item.RunGuid);
                            var testCaseRunHistoryEntity = testCaseRunHistoryResult?.Data;
                            if (testCaseRunHistoryEntity == null)
                            {
                                continue;
                            }
                            var copilotProgress = await GetCopilotProgressStateAsync(item.RunGuid);
                            var copilotIsActive = copilotProgress.IsFresh(DateTime.Now);
                            if (copilotIsActive && copilotProgress.LastActivityTime.HasValue)
                            {
                                await testCaseRunHistoryEntityBLL.UpdateLastStepTimeAsync(
                                    item.RunGuid, copilotProgress.LastActivityTime.Value);
                            }
                            var runResultList = await testCaseRunResultBLL.GetList(new TestCaseRunResultListParam { RunGuid = item.RunGuid });
                            bool IsFinish = false;
                            bool IsSuccess = false;
                            if (runResultList != null && runResultList.Data != null && runResultList.Data.Count > 0)
                            {
                                /* P-Fix-WorkflowHeartbeat (2026-08-31): the workflow/harness
                                 * execution path records step progress as TestCaseRunResultEntity
                                 * rows but never updates the RunHistory LastStepTime heartbeat
                                 * (only OrchestratorStepExecutor does, on the direct-run path).
                                 * Derive the heartbeat from the latest RunResult row so BOTH
                                 * execution paths maintain the same progress signal for zombie
                                 * detection (CleanGhostRunningAsync) and completion timestamps.
                                 * UpdateLastStepTimeAsync's Finished guard makes this a no-op on
                                 * terminal rows. */
                                var latestStepTime = runResultList.Data
                                    .Where(t => t.BaseCreateTime.HasValue)
                                    .Select(t => t.BaseCreateTime.Value)
                                    .DefaultIfEmpty(DateTime.MinValue)
                                    .Max();
                                if (latestStepTime > DateTime.MinValue)
                                {
                                    await testCaseRunHistoryEntityBLL.UpdateLastStepTimeAsync(item.RunGuid, latestStepTime);
                                }

                                IsFinish = runResultList.Data.Any(t => t.TestSteps.ToLower().StartsWith("end"));

                                bool staleRunResult = copilotProgress.IsFullCase
                                    ? runResultList.Data
                                        .Where(t => t.BaseCreateTime.HasValue)
                                        .Select(t => t.BaseCreateTime.Value)
                                        .DefaultIfEmpty(DateTime.MinValue)
                                        .Max().AddMinutes(10) < DateTime.Now
                                    : runResultList.Data.Last().BaseCreateTime.Value.AddMinutes(10) < DateTime.Now;
                                if (copilotProgress.IsFullCase)
                                {
                                    // Phase3_AllSteps is the reconciliation barrier: every Copilot
                                    // verdict has been written as a normal RunResult row. Until then,
                                    // a fresh Copilot heartbeat owns completion and the stale row
                                    // timer must not close the run under the active SDK session.
                                    IsFinish = copilotProgress.IsReconciled
                                        || (!copilotIsActive && (IsFinish || staleRunResult));
                                }
                                else if (staleRunResult)
                                {
                                    IsFinish = true;
                                }
                            }
                            else
                            {
                                if (item.BaseCreateTime.HasValue
                                    && item.BaseCreateTime.Value.AddMinutes(5) < DateTime.Now
                                    && !copilotIsActive)
                                {
                                    // Distinguish never-started (StartRunTime=null, scheduler never picked up)
                                    // from real zombie (StartRunTime set but execution hung).
                                    // Never-started cases must NOT be counted as Failure — they did not actually
                                    // run and fail; they were starved by AutoJob concurrency limits.
                                    var zombieOutcome = ClassifyZombieOutcome(testCaseRunHistoryEntity.StartRunTime, testCaseRunHistoryEntity.TestCaseId);
                                    IsFinish = true;
                                    IsSuccess = false;
                                    LogHelper.Warn($"CurrentRunning zombie detected: TestCaseId={item.TestCaseId}, RunGuid={item.RunGuid}, stuck for >5min with zero RunResult records. → {zombieOutcome.OutcomeLabel}.");
                                }
                            }

                            if (IsFinish)
                            {
                                var closedLoopTiming = Stopwatch.StartNew();
                                LogHelper.Info(
                                    $"[ClosedLoopTiming] runGuid={item.RunGuid}, end-step detected; " +
                                    $"TestCaseId={item.TestCaseId}, RunResultRecords={runResultList?.Data?.Count ?? 0}");
                                if (runResultList?.Data == null || runResultList.Data.Count == 0)
                                {
                                    if (testCaseRunHistoryEntity.RunResult != TestCaseRunResult.Cancelled)
                                    {
                                        // Never-started → Blocked (not Failure): the case was enqueued but the
                                        // scheduler never started execution (e.g. AutoJob concurrency slot never
                                        // freed up). Counting these as Failure would unfairly tank the pass rate
                                        // and mislead root-cause analysis. Aligns with PostTestCaseToAIAgentJob's
                                        // MarkStaleNoStartAsBlockedAsync which also uses Blocked for NoStart timeout.
                                        var zombieOutcome = ClassifyZombieOutcome(testCaseRunHistoryEntity.StartRunTime, testCaseRunHistoryEntity.TestCaseId);
                                        testCaseRunHistoryEntity.RunResult = zombieOutcome.Result;
                                        testCaseRunHistoryEntity.RunStatus = TestCaseRunStatus.Finished;
                                        testCaseRunHistoryEntity.EndRunTime = DateTime.Now;
                                        // F2: fill only when PostResult is empty — never clobber an existing
                                        // richer message. Failure outcomes now also carry an explanation.
                                        if (!string.IsNullOrEmpty(zombieOutcome.PostResult) && string.IsNullOrEmpty(testCaseRunHistoryEntity.PostResult))
                                        {
                                            testCaseRunHistoryEntity.PostResult = zombieOutcome.PostResult;
                                        }
                                    }
                                    await testCaseRunHistoryEntityBLL.SaveForm(testCaseRunHistoryEntity);
                                    LogHelper.Info(
                                        $"[ClosedLoopTiming] runGuid={item.RunGuid}, zombie RunHistory status write " +
                                        $"completed in {closedLoopTiming.ElapsedMilliseconds}ms");
                                    await testCaseCurrentRunningBLL.DeleteForm(item.Id.ToString());

                                    // F3 fail-fast: zombie finalized as Blocked/Failure (a FAILED terminal
                                    // state) — cascade-block its downstream dependents immediately instead
                                    // of letting them wait for the 60min Deferred timeout.
                                    if (testCaseRunHistoryEntity.RunResult == TestCaseRunResult.Failure
                                        || testCaseRunHistoryEntity.RunResult == TestCaseRunResult.Blocked)
                                    {
                                        try
                                        {
                                            await _downstreamTriggerService.OnUpstreamFailedAsync(
                                                testCaseRunHistoryEntity.TestCaseId,
                                                testCaseRunHistoryEntity.RunBatchGuid,
                                                testCaseRunHistoryEntity.TestName,
                                                testCaseRunHistoryEntity.PostResult);
                                        }
                                        catch (Exception cascadeEx)
                                        {
                                            LogHelper.Error($"[DownstreamTrigger] Zombie finalize cascade failed for TestCaseId={testCaseRunHistoryEntity.TestCaseId}: {cascadeEx.Message}");
                                        }
                                    }

                                    string outcome = testCaseRunHistoryEntity.StartRunTime.HasValue ? "Failure" : "Blocked";
                                    LogHelper.Info($"Zombie cleanup: TestCaseId={item.TestCaseId}, RunGuid={item.RunGuid}, marked Finished/{outcome} and deleted CurrentRunning");
                                    continue;
                                }

                                bool alreadyFinalized = testCaseRunHistoryEntity.RunStatus == TestCaseRunStatus.Finished;

                                if (!alreadyFinalized)
                                {
                                    var startentity = runResultList.Data.FirstOrDefault(t => t.TestSteps.ToLower().StartsWith("start"));
                                    int teststep = 0;
                                    if (startentity != null)
                                    {
                                        teststep = startentity.TestSteps.Substring(startentity.TestSteps.IndexOf(":") + 1).Trim().ParseToInt();
                                    }

                                    int totalDefinedSteps = teststep;
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                                    if (!string.IsNullOrEmpty(testCaseRunHistoryEntity.TestStepComplete))
                                    {
                                        try
                                        {
                                            // Phase B: use TscVariableAdapter to decode + strip variable contract fields.
                                            var decodedSteps = TscVariableAdapter.DecodeAndStripVariables(testCaseRunHistoryEntity.TestStepComplete);
#pragma warning restore CS0618
                                            if (decodedSteps != null && decodedSteps.Count > 0)
                                            {
                                                totalDefinedSteps = decodedSteps.Count;
                                            }
                                        }
                                        catch (Exception ex)
                                        {
                                            LogHelper.Warn($"Failed to parse TestStepComplete for step counting, TestCaseId={testCaseRunHistoryEntity.TestCaseId}, using start:N fallback. Error: {ex.Message}");
                                        }
                                    }

                                    if (copilotProgress.HasFrozenStepList && copilotProgress.CaseStepNumbers.Count > 0)
                                    {
                                        totalDefinedSteps = copilotProgress.CaseStepNumbers.Count;
                                    }

                                    /* P-Fix-RowComposition: delegate outcome judgment to the pure helper
                                     * (unit-testable, no DB dependency). It counts bookkeeping rows
                                     * dynamically instead of the legacy fixed +4 that assumed a Login
                                     * result row always exists. */
                                    IEnumerable<(string TestSteps, string ActualResult)> rowsForOutcome =
                                        runResultList.Data.Select(t => (t.TestSteps, t.ActualResult));
                                    if (copilotProgress.HasFrozenStepList && copilotProgress.CaseStepNumbers.Count > 0)
                                    {
                                        var authoredStepNumbers = new HashSet<int>(copilotProgress.CaseStepNumbers);
                                        rowsForOutcome = runResultList.Data
                                            .Select(row => new { Row = row, StepNo = ParseAuthoredStepNumber(row.TestSteps) })
                                            .Where(item => item.StepNo.HasValue && authoredStepNumbers.Contains(item.StepNo.Value))
                                            .GroupBy(item => item.StepNo.Value)
                                            .Select(group => group
                                                .OrderBy(item => item.Row.BaseCreateTime ?? DateTime.MinValue)
                                                .Last().Row)
                                            .Select(row => (row.TestSteps, row.ActualResult));
                                    }
                                    var (judgedSuccess, stepsComplete, failCountOut) = EvaluateFinalOutcome(
                                        rowsForOutcome, totalDefinedSteps);
                                    int FailCount = failCountOut;
                                    IsSuccess = judgedSuccess && stepsComplete;

                                    if (IsSuccess)
                                    {
                                        if (testCaseRunHistoryEntity.RunResult != TestCaseRunResult.Cancelled)
                                        {
                                            testCaseRunHistoryEntity.RunResult = TestCaseRunResult.Success;
                                        }
                                        // P-Fix-StalePostResult: a succeeded run must not keep the PreExec
                                        // error text written by an earlier transient attempt on the same
                                        // RunHistory row — DB evidence shows Success rows carrying
                                        // "PreExec error: ..." which misleads triage. Clear only the known
                                        // stale prefix so any richer success message is preserved.
                                        if (!string.IsNullOrEmpty(testCaseRunHistoryEntity.PostResult)
                                            && testCaseRunHistoryEntity.PostResult.StartsWith("PreExec error", StringComparison.OrdinalIgnoreCase))
                                        {
                                            testCaseRunHistoryEntity.PostResult = null;
                                        }
                                        // P-Fix-StaleFailureAnalysis: mirror the OrchestratorResultService
                                        // cleanup — a succeeded run must not keep failure diagnosis fields
                                        // (IssueSummary/AiSuggestion/FailureCategory/ProblemCategory) written
                                        // by mid-run transient step failures. See OrchestratorResultService
                                        // P-Fix-StaleFailureAnalysis comment for the DB evidence.
                                        YiSha.Business.AIMCPPlaywright.FailureAnalysisBLL.ClearStaleFailureAnalysis(testCaseRunHistoryEntity);
                                    }
                                    else
                                    {
                                        if (testCaseRunHistoryEntity.RunResult != TestCaseRunResult.Cancelled)
                                        {
                                            testCaseRunHistoryEntity.RunResult = TestCaseRunResult.Failure;
                                        }
                                    }

                                    if (testCaseRunHistoryEntity.RunResult == TestCaseRunResult.Failure)
                                    {
                                        // F2: never persist a Failure with an empty PostResult — DB evidence
                                        // shows 64 Finished+Failure rows with NULL/empty PostResult (38 with no
                                        // trace at all), which makes failure triage impossible. Fill only when
                                        // empty so an existing richer message is preserved.
                                        if (string.IsNullOrEmpty(testCaseRunHistoryEntity.PostResult))
                                        {
                                            testCaseRunHistoryEntity.PostResult = $"finalize: failed after {FailCount} attempts";
                                        }
                                        var debugEntry = YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.ExecutionFailed(
                                            reason: $"Test case execution failed. FailCount={FailCount}, TestCaseId={testCaseRunHistoryEntity.TestCaseId}",
                                            testCaseId: testCaseRunHistoryEntity.TestCaseId,
                                            suggestion: "Check the test case steps and variable configuration."
                                        );
                                        var capturedSuiteId = testCaseRunHistoryEntity.SuiteId;
                                        var capturedRunGuid = testCaseRunHistoryEntity.RunGuid;
                                        _ = System.Threading.Tasks.Task.Run(async () =>
                                        {
                                            try
                                            {
                                                var debugBll = new YiSha.Business.AIMCPPlaywright.DebugInfoBLL();
                                                await debugBll.SaveDebugInfoAsync(capturedSuiteId, new List<YiSha.Entity.AIMCPPlaywright.DebugInfoEntry> { debugEntry }, capturedRunGuid);
                                            }
                                            catch (System.Exception ex) { YiSha.Util.LogHelper.Error($"DebugInfo save failed for execution failure: {ex.Message}"); }
                                        });
                                    }

                                    if (testCaseRunHistoryEntity.SuiteId > 0)
                                    {
                                        try
                                        {
                                            TestCaseEnqueueService.CleanupOldMetadata();
                                        }
                                        catch (Exception exPool)
                                        {
                                            LogHelper.Error($"Failed to process Out variables after execution: TestCaseId={testCaseRunHistoryEntity.TestCaseId}, SuiteId={testCaseRunHistoryEntity.SuiteId}, Error={exPool.Message}");
                                        }
                                    }

                                    testCaseRunHistoryEntity.RunStatus = TestCaseRunStatus.Finished;

                                    if (testCaseRunHistoryEntity.IsMonitor)
                                    {
                                        testCaseRunHistoryEntity.IsMonitor = false;
                                    }
                                    testCaseRunHistoryEntity.EndRunTime = DateTime.Now;
                                    var statusWriteTiming = Stopwatch.StartNew();
                                    await testCaseRunHistoryEntityBLL.SaveForm(testCaseRunHistoryEntity);
                                    LogHelper.Info(
                                        $"[ClosedLoopTiming] runGuid={item.RunGuid}, RunHistory status write " +
                                        $"completed in {statusWriteTiming.ElapsedMilliseconds}ms; " +
                                        $"end-step to persisted={closedLoopTiming.ElapsedMilliseconds}ms");

                                    // F3 fail-fast: THIS job finalized the case as Failure — cascade-block
                                    // its downstream dependents. The orchestrator path normally triggers
                                    // the cascade from PostTestCaseToAIAgentJob, but that path never runs
                                    // (or crashed) when finalization happens here.
                                    if (testCaseRunHistoryEntity.RunResult == TestCaseRunResult.Failure)
                                    {
                                        try
                                        {
                                            await _downstreamTriggerService.OnUpstreamFailedAsync(
                                                testCaseRunHistoryEntity.TestCaseId,
                                                testCaseRunHistoryEntity.RunBatchGuid,
                                                testCaseRunHistoryEntity.TestName,
                                                testCaseRunHistoryEntity.PostResult);
                                        }
                                        catch (Exception cascadeEx)
                                        {
                                            LogHelper.Error($"[DownstreamTrigger] Finalize cascade failed for TestCaseId={testCaseRunHistoryEntity.TestCaseId}: {cascadeEx.Message}");
                                        }
                                    }
                                }
                                else
                                {
                                    LogHelper.Info($"Job: TestCaseId={item.TestCaseId}, RunGuid={item.RunGuid} already finalized by OrchestratorResultService (RunResult={testCaseRunHistoryEntity.RunResult}), skipping RunResult calculation, running PostExec only");
                                }

                                var removeRunningTiming = Stopwatch.StartNew();
                                await testCaseCurrentRunningBLL.DeleteForm(item.Id.ToString());
                                LogHelper.Info(
                                    $"[ClosedLoopTiming] runGuid={item.RunGuid}, CurrentRunning removal " +
                                    $"completed in {removeRunningTiming.ElapsedMilliseconds}ms; " +
                                    $"end-step to removal={closedLoopTiming.ElapsedMilliseconds}ms");

                                try
                                {
                                    var postExecTiming = Stopwatch.StartNew();
                                    //失败的测试用例让AI根据测试结果分析失败原因，并保存在IssueSummary字段中
                                    if (testCaseRunHistoryEntity.RunResult == TestCaseRunResult.Failure)
                                    {
                                        var capturedRunHistoryId = testCaseRunHistoryEntity.Id;
                                        _ = System.Threading.Tasks.Task.Run(async () =>
                                        {
                                            try
                                            {
                                                var failureAnalysisBLL = new FailureAnalysisBLL();
                                                await failureAnalysisBLL.TriggerAnalysisAsync(capturedRunHistoryId.Value);
                                            }
                                            catch (Exception exAnalysis)
                                            {
                                                LogHelper.Error($"Fire-and-forget AI failure analysis failed for RunHistoryId={capturedRunHistoryId}: {exAnalysis.Message}");
                                            }
                                        });
                                    }

                                    // PostExec 管线：从 LockTestCaseQuery 补充 MCP 信息到运行结果
                                    await PostExec_RestoreMCPInfoFromLock(testCaseRunHistoryEntity, runResultList);

                                    // PostExec 管线：为锁定步骤生成缺失的 TestCaseRunResultEntity 记录
                                    await PostExec_GenerateLockedStepResults(testCaseRunHistoryEntity, runResultList);

                                    await PostExec_AutoLockSteps(testCaseRunHistoryEntity, runResultList);

                                    await PostExec_DetectFailurePattern(testCaseRunHistoryEntity);

                                    //增加或更新MCPToolTestCaseStepRelationshipEntity表
                                    //删除已存在的关系
                                    MCPToolTestCaseStepRelationshipListParam mCPToolTestCaseStepRelationshipListParam = new() { EnvironmentId = item.EnvironmentId, TestCaseId = item.TestCaseId };
                                    TData<List<MCPToolTestCaseStepRelationshipEntity>> mCPToolTestCaseStepRelationshipEntityData = await mCPToolTestCaseStepRelationshipBLL.GetList(mCPToolTestCaseStepRelationshipListParam);
                                    if (mCPToolTestCaseStepRelationshipEntityData.Data.Count > 0)
                                    {
                                        List<string> idList = [.. mCPToolTestCaseStepRelationshipEntityData.Data.Select(s => s.Id.ToString())];
                                        string ids = string.Join(",", idList);
                                        //删除出已有的setp关系
                                        await mCPToolTestCaseStepRelationshipBLL.DeleteForm(ids);
                                    }
                                    foreach (var testCaseRunResult in runResultList.Data)
                                    {
                                        //测试步骤包含调用MCPTool的记录才增加关系
                                        if (!string.IsNullOrEmpty(testCaseRunResult.MCPToolCallName))
                                        {
                                            await AddOrUpdateMCPToolTestCaseStepRelationshipEntity(item, testCaseRunResult);
                                        }
                                    }
                                    await testCaseRunHistoryEntityBLL.SaveForm(testCaseRunHistoryEntity);
                                    LogHelper.Info(
                                        $"[ClosedLoopTiming] runGuid={item.RunGuid}, PostExec pipeline " +
                                        $"completed in {postExecTiming.ElapsedMilliseconds}ms; " +
                                        $"ClosedLoop total={closedLoopTiming.ElapsedMilliseconds}ms");
                                }
                                catch (Exception exPostExec)
                                {
                                    LogHelper.Error($"Post-exec pipeline failed for TestCaseId={testCaseRunHistoryEntity.TestCaseId}: {exPostExec.Message}", exPostExec);
                                    var postExecDebugEntry = YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.System(
                                        exPostExec,
                                        $"PostExecPipelineFailed for TestCaseId={testCaseRunHistoryEntity.TestCaseId}",
                                        testCaseId: testCaseRunHistoryEntity.TestCaseId);
                                    var capturedPostExecSuiteId = testCaseRunHistoryEntity.SuiteId;
                                    var capturedPostExecRunGuid = testCaseRunHistoryEntity.RunGuid;
                                    _ = System.Threading.Tasks.Task.Run(async () =>
                                    {
                                        try
                                        {
                                            var debugBll = new YiSha.Business.AIMCPPlaywright.DebugInfoBLL();
                                            await debugBll.SaveDebugInfoAsync(capturedPostExecSuiteId, new List<YiSha.Entity.AIMCPPlaywright.DebugInfoEntry> { postExecDebugEntry }, capturedPostExecRunGuid);
                                        }
                                        catch (Exception exDebug)
                                        {
                                            LogHelper.Error($"DebugInfo save failed for PostExecPipelineFailed: {exDebug.Message}");
                                        }
                                    });
                                }
                            }
                        }
                        catch (Exception exCase)
                        {
                            LogHelper.Error($"UpdateTestCaseRunResultToBatchDetailJob failed for TestCaseId={item.TestCaseId}: {exCase.Message}");
                        }
                    }
                }
                else
                {
                    obj.Message = "没找到正在运行的testcase";
                }


                try
                {
                    var currentRunningList = await testCaseCurrentRunningBLL.GetList(new TestCaseCurrentRunningListParam());
                    if (currentRunningList.Data != null)
                    {
                        foreach (var cr in currentRunningList.Data)
                        {
                            if (cr.BaseCreateTime.HasValue && cr.BaseCreateTime.Value.AddMinutes(5) < DateTime.Now)
                            {
                                var copilotProgress = await GetCopilotProgressStateAsync(cr.RunGuid);
                                if (copilotProgress.IsFresh(DateTime.Now))
                                {
                                    if (copilotProgress.LastActivityTime.HasValue)
                                    {
                                        await testCaseRunHistoryEntityBLL.UpdateLastStepTimeAsync(
                                            cr.RunGuid, copilotProgress.LastActivityTime.Value);
                                    }
                                    LogHelper.Info(
                                        $"[CopilotProgress] stale-row cleanup deferred for active full-case runGuid={cr.RunGuid}; " +
                                        $"lastActivity={copilotProgress.LastActivityTime:O}");
                                    continue;
                                }

                                var runResults = await testCaseRunResultBLL.GetList(new TestCaseRunResultListParam
                                {
                                    RunGuid = cr.RunGuid
                                });
                                if (runResults.Data == null || !runResults.Data.Any())
                                {
                                    var runHistory = await testCaseRunHistoryEntityBLL.GetEntityByRunGuid(cr.RunGuid);
                                    if (runHistory != null && runHistory.Data != null)
                                    {
                                        if (runHistory.Data.RunResult != TestCaseRunResult.Cancelled)
                                        {
                                            // Same never-started vs real-zombie classification as the main
                                            // loop above: never-started → Blocked, started-but-hung → Failure.
                                            var zombieOutcome = ClassifyZombieOutcome(runHistory.Data.StartRunTime, runHistory.Data.TestCaseId);
                                            runHistory.Data.RunStatus = TestCaseRunStatus.Finished;
                                            runHistory.Data.RunResult = zombieOutcome.Result;
                                            runHistory.Data.EndRunTime = DateTime.Now;
                                            // F2: fill only when PostResult is empty — never clobber an existing
                                            // richer message. Failure outcomes now also carry an explanation.
                                            if (!string.IsNullOrEmpty(zombieOutcome.PostResult) && string.IsNullOrEmpty(runHistory.Data.PostResult))
                                            {
                                                runHistory.Data.PostResult = zombieOutcome.PostResult;
                                            }
                                        }
                                        await testCaseRunHistoryEntityBLL.SaveForm(runHistory.Data);

                                        try
                                        {
                                            await _executionTraceBLL.WriteTraceAsync(
                                                cr.RunGuid, cr.SuiteId, cr.TestCaseId,
                                                "PostExec_ZombieDetection", "Failed",
                                                startTime: cr.BaseCreateTime, endTime: DateTime.Now,
                                                errorMessage: $"Zombie running: BaseCreateTime={cr.BaseCreateTime}, no RunResult after 5min, neverStarted={(!runHistory.Data.StartRunTime.HasValue)}",
                                                suggestion: runHistory.Data.StartRunTime.HasValue
                                                    ? "Check if the Dify workflow is stuck or the Playwright executor is unresponsive"
                                                    : "Case was never started — check AutoJob concurrency limits and scheduler health");
                                        }
                                        catch (Exception traceEx)
                                        {
                                            LogHelper.Error($"ExecutionTrace write failed for PostExec_ZombieDetection: {traceEx.Message}");
                                        }

                                        var capturedZombieSuiteId = cr.SuiteId;
                                        var capturedZombieRunGuid = cr.RunGuid;
                                        var capturedZombieTestCaseId = cr.TestCaseId;
                                        _ = Task.Run(async () =>
                                        {
                                            try
                                            {
                                                var debugBll = new DebugInfoBLL();
                                                await debugBll.SaveDebugInfoAsync(capturedZombieSuiteId, new List<DebugInfoEntry>
                                                {
                                                    DebugInfoCollector.ExecutionFailed(
                                                        "Zombie running: no RunResult after 5min",
                                                        capturedZombieTestCaseId, "",
                                                        null, $"BaseCreateTime={cr.BaseCreateTime}", null,
                                                        "Check if the Dify workflow is stuck or the Playwright executor is unresponsive")
                                                }, capturedZombieRunGuid);
                                            }
                                            catch (Exception exDebug)
                                            {
                                                LogHelper.Error($"DebugInfo save failed for PostExec_ZombieDetection: {exDebug.Message}");
                                            }
                                        });
                                    }
                                    await testCaseCurrentRunningBLL.DeleteByTestCaseId(cr.TestCaseId, cr.EnvironmentId.ToString());
                                    string fallbackOutcome = runHistory?.Data?.StartRunTime.HasValue == true ? "Failure" : "Blocked";
                                    LogHelper.Info($"僵尸Running清理: TestCaseId={cr.TestCaseId} 无RunResult超过5分钟，标记为Finished+{fallbackOutcome}");
                                }
                            }
                        }
                    }
                }
                catch (Exception exZombie)
                {
                    LogHelper.Error($"僵尸Running检测失败: {exZombie.Message}", exZombie);
                }

                try
                {
                    var resultOrphanList = await testCaseRunHistoryEntityBLL.GetList(new TestCaseRunHistoryParam());
                    if (resultOrphanList.Data != null)
                    {
                        var orphans = resultOrphanList.Data.Where(h =>
                            h.RunStatus == TestCaseRunStatus.Finished &&
                            h.RunResult == TestCaseRunResult.NotRun).ToList();

                        foreach (var orphan in orphans)
                        {
                            var orphanResults = await testCaseRunResultBLL.GetList(new TestCaseRunResultListParam { RunGuid = orphan.RunGuid });
                            if (orphanResults.Data != null && orphanResults.Data.Count > 0)
                            {
                                var failCount = orphanResults.Data.Count(t =>
                                {
                                    // Normalize spaces before matching — must stay consistent with
                                    // the main finalize path, otherwise ActualResults like
                                    // {"status": "passed"} (with space) get misjudged as failures.
                                    try { return !SecurityHelper.Base64Decoded(t.ActualResult ?? "").Replace(" ", "").Contains("\"status\":\"passed\""); }
                                    catch { return true; }
                                });
                                var auxCount = StepClassificationHelper.CountAuxiliarySteps(
                                    orphanResults.Data.Select(r => r.TestSteps ?? string.Empty));
                                if (orphan.RunResult != TestCaseRunResult.Cancelled)
                                {
                                    orphan.RunResult = failCount == auxCount ? TestCaseRunResult.Success : TestCaseRunResult.Failure;
                                }
                            }
                            else
                            {
                                if (orphan.RunResult != TestCaseRunResult.Cancelled)
                                {
                                    orphan.RunResult = TestCaseRunResult.Failure;
                                }
                            }
                            // F2: orphan recovery must never leave PostResult empty — the row was
                            // Finished+NotRun with no explanation of how it got finalized.
                            if (orphan.RunResult == TestCaseRunResult.Failure && string.IsNullOrEmpty(orphan.PostResult))
                            {
                                orphan.PostResult = "orphan recovery: run finished without result recorded";
                            }
                            await testCaseRunHistoryEntityBLL.SaveForm(orphan);
                            LogHelper.Info($"ResultOrphan recovery: TestCaseId={orphan.TestCaseId} RunResult set to {orphan.RunResult}");

                            // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                            // Orphan recovery finalized this case as Failure — cascade-block
                            // its Deferred dependents immediately instead of the 60min
                            // ForceReleaseStaleDeferred kill.
                            if (orphan.RunResult == TestCaseRunResult.Failure)
                            {
                                try
                                {
                                    await _downstreamTriggerService.OnUpstreamFailedAsync(
                                        orphan.TestCaseId,
                                        orphan.RunBatchGuid,
                                        orphan.TestName,
                                        orphan.PostResult);
                                }
                                catch (Exception cascadeEx)
                                {
                                    LogHelper.Error($"[DownstreamTrigger] Orphan-recovery cascade failed for TestCaseId={orphan.TestCaseId}: {cascadeEx.Message}");
                                }
                            }

                            var capturedOrphanSuiteId = orphan.SuiteId;
                            var capturedOrphanRunGuid = orphan.RunGuid;
                            var capturedOrphanTestCaseId = orphan.TestCaseId;
                            var capturedOrphanRunResult = orphan.RunResult;
                            _ = System.Threading.Tasks.Task.Run(async () =>
                            {
                                try
                                {
                                    var debugBll = new DebugInfoBLL();
                                    await debugBll.SaveDebugInfoAsync(capturedOrphanSuiteId, new List<DebugInfoEntry>
                                    {
                                        DebugInfoCollector.ExecutionFailed(
                                            $"ResultOrphanRecovery: RunResult was NotRun(0) while RunStatus was Finished. Set to {capturedOrphanRunResult}",
                                            capturedOrphanTestCaseId, orphan.TestName ?? "",
                                            null, null, null,
                                            "This indicates a previous crash during status update. The result has been automatically recovered.")
                                    }, capturedOrphanRunGuid);
                                }
                                catch (Exception exDebug)
                                {
                                    LogHelper.Error($"DebugInfo save failed for ResultOrphanRecovery: {exDebug.Message}");
                                }
                            });
                        }
                    }
                }
                catch (Exception exOrphan)
                {
                    LogHelper.Error($"ResultOrphan detection failed: {exOrphan.Message}", exOrphan);
                }

                obj.Tag = 1;
                return obj;
            }
            catch (Exception ex)
            {
                Console.WriteLine(ex.ToString());
                LogHelper.Error($"UpdateTestCaseRunResultToBatchDetailJob error: {ex.Message}");
                return new TData { Tag = 0, Message = "An error occurred: " + ex.Message };
            }
        }
        /// <summary>
        /// 增加或更新MCPToolTestCaseStepRelationshipEntity表
        /// </summary>
        /// <param name="testCaseRunResultEntity"></param>
        /// <returns></returns>
        public async Task AddOrUpdateMCPToolTestCaseStepRelationshipEntity(TestCaseCurrentRunningEntity testCaseCurrentRunningEntity, TestCaseRunResultEntity testCaseRunResultEntity)
        {
            (long?, int?) mcpIdAndVersion = await GetMcpToolIdAndVersion(testCaseCurrentRunningEntity, testCaseRunResultEntity);
            //增加出已有的setp关系
            MCPToolTestCaseStepRelationshipEntity mCPToolTestCaseStepRelationshipEntity = new()
            {
                EnvironmentId = testCaseRunResultEntity.EnvironmentId,
                TestCaseId = testCaseRunResultEntity.TestCaseId,
                TestCaseStepId = testCaseRunResultEntity.Id.Value,
                MCPCallName = testCaseRunResultEntity.MCPToolCallName,
                MCPToolId = mcpIdAndVersion.Item1.Value,
                Version = mcpIdAndVersion.Item2?.ToString()
            };
            await mCPToolTestCaseStepRelationshipBLL.SaveForm(mCPToolTestCaseStepRelationshipEntity);
        }
        /// <summary>
        /// 根据环境和McpTool名称获取McpId
        /// </summary>
        /// <param name="testCaseCurrentRunningEntity"></param>
        /// <param name="testCaseRunResultEntity"></param>
        /// <returns></returns>
        public async Task<(long?, int?)> GetMcpToolIdAndVersion(TestCaseCurrentRunningEntity testCaseCurrentRunningEntity, TestCaseRunResultEntity testCaseRunResultEntity)
        {
            (long?, int?) result;
            long? mcpToolId = -666;
            int? version = null;
            TData<List<MCPServerEntity>> mCPServerEntityData = await mCPServerBLL.GetList(new MCPServerListParam() { ProjectId = testCaseCurrentRunningEntity.ProjectId });
            if (mCPServerEntityData.Data.Count > 0)
            {
                TData<List<MCPToolEntity>> mCPToolEntityData = await mCPToolBLL.GetList(new MCPToolListParam() { ToolName = testCaseRunResultEntity.MCPToolCallName, MCPServerId = mCPServerEntityData.Data.FirstOrDefault().Id });
                if (mCPToolEntityData.Data.Count > 0)
                {
                    mcpToolId = mCPToolEntityData.Data.FirstOrDefault().Id;
                    version = mCPToolEntityData.Data.FirstOrDefault().Version;
                }
            }
            result.Item1 = mcpToolId;
            result.Item2 = version;
            return result;
        }

        #region Zombie Classification

        private sealed class CopilotProgressState
        {
            public bool IsFullCase { get; set; }
            public bool HasFrozenStepList { get; set; }
            public bool IsReconciled { get; set; }
            public DateTime? LastActivityTime { get; set; }
            public List<int> CaseStepNumbers { get; } = new List<int>();

            public bool IsFresh(DateTime now)
            {
                return IsFullCase && !IsReconciled && LastActivityTime.HasValue
                    && LastActivityTime.Value.AddMinutes(10) > now;
            }
        }

        private async Task<CopilotProgressState> GetCopilotProgressStateAsync(string runGuid)
        {
            var state = new CopilotProgressState();
            if (string.IsNullOrWhiteSpace(runGuid)) return state;

            try
            {
                var traceResult = await _executionTraceBLL.GetByRunGuidAsync(runGuid);
                var traces = traceResult?.Data ?? new List<ExecutionTraceEntity>();
                foreach (var trace in traces)
                {
                    if (string.Equals(trace.Phase, "Phase3_AllSteps", StringComparison.Ordinal)
                        && string.Equals(trace.Status, "Completed", StringComparison.OrdinalIgnoreCase))
                    {
                        state.IsReconciled = true;
                    }

                    if (!string.Equals(trace.Phase, "CopilotProgress", StringComparison.Ordinal))
                        continue;

                    var activityTime = trace.EndTime ?? trace.StartTime ?? trace.BaseCreateTime;
                    if (activityTime.HasValue)
                    {
                        var normalizedTime = activityTime.Value.Kind == DateTimeKind.Utc
                            ? activityTime.Value.ToLocalTime() : activityTime.Value;
                        if (!state.LastActivityTime.HasValue || normalizedTime > state.LastActivityTime.Value)
                            state.LastActivityTime = normalizedTime;
                    }

                    JObject payload;
                    try { payload = JObject.Parse(trace.OutputSnapshot ?? "{}"); }
                    catch { continue; }

                    if (!string.Equals(payload["event"]?.ToString(), "case_started", StringComparison.Ordinal)
                        || !(payload["case_steps"] is JArray caseSteps))
                        continue;

                    state.IsFullCase = true;
                    state.HasFrozenStepList = true;
                    foreach (var caseStep in caseSteps.OfType<JObject>())
                    {
                        if (int.TryParse(caseStep["step_no"]?.ToString(), out var stepNo) && stepNo > 0)
                            state.CaseStepNumbers.Add(stepNo);
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CopilotProgress] could not read run heartbeat for runGuid={runGuid}: {ex.Message}");
            }

            return state;
        }

        private static int? ParseAuthoredStepNumber(string testSteps)
        {
            if (string.IsNullOrWhiteSpace(testSteps)) return null;
            var match = Regex.Match(testSteps, @"^\s*(\d+)[\.:：)]");
            return match.Success && int.TryParse(match.Groups[1].Value, out var stepNo)
                ? stepNo : (int?)null;
        }

        /// <summary>
        /// Classify zombie cleanup outcome based on whether the case ever started
        /// executing.
        ///
        /// Never-started cases (StartRunTime=null) → Blocked: the scheduler never
        /// picked them up, so they did not "fail" in any meaningful sense. Counting
        /// these as Failure would unfairly tank the pass rate and mislead root-cause
        /// analysis (e.g. batch run on 2026-08-03 saw 19/29 cases starved by the
        /// AutoJob concurrency=1 slot, all marked Failure).
        ///
        /// Started-but-hung cases (StartRunTime set) → Failure: real zombie,
        /// execution started but hung past the 5min timeout.
        ///
        /// Aligns with PostTestCaseToAIAgentJob.MarkStaleNoStartAsBlockedAsync which
        /// also uses Blocked for NoStart timeout, keeping semantics consistent across
        /// the AutoJob cleanup paths.
        ///
        /// Extracted as a pure function so unit tests can verify the classification
        /// without spinning up the full AutoJob + DB stack.
        /// </summary>
        /// <param name="startRunTime">
        /// TestCaseRunHistoryEntity.StartRunTime. Null when the case was enqueued
        /// (CurrentRunning row written) but the Orchestrator never started it.
        /// </param>
        /// <param name="testCaseId">
        /// Optional TestCaseId used to prefix the PostResult message so the persisted
        /// row always states which case produced it (F2: no anonymous outcomes).
        /// </param>
        /// <returns>
        /// Tuple of (RunResult to write, label for logging, PostResult msg).
        /// Both branches return a non-null PostResult explanation (F2: no silent
        /// empty-PostResult writers). Callers must apply fill-only-if-empty semantics
        /// so an existing richer PostResult is never clobbered.
        /// </returns>
        internal static (TestCaseRunResult Result, string OutcomeLabel, string PostResult) ClassifyZombieOutcome(DateTime? startRunTime, long? testCaseId = null)
        {
            // F2: prefix every outcome message with the case identity so the persisted
            // PostResult always states which case it was — zombie rows with anonymous
            // (or empty) messages cannot be triaged.
            var casePrefix = testCaseId.HasValue ? $"TestCaseId={testCaseId.Value}, " : string.Empty;
            if (!startRunTime.HasValue)
            {
                return (
                    TestCaseRunResult.Blocked,
                    "Blocked",
                    casePrefix + "CurrentRunning 超 5min 无 RunResult 且 StartRunTime=null（未被执行，可能 AutoJob 并发槽未释放）→ Blocked");
            }
            // Note: a StartRunTime that predates this run's enqueue is stale leftover
            // from a previous run of the same case (RunHistory rows are reused and the
            // idempotent NoStart→NoStart enqueue path preserves StartRunTime). The
            // message therefore carries the StartRunTime value so a never-started case
            // with a stale StartRunTime is distinguishable from a real zombie during
            // triage instead of being silently judged Failure.
            return (
                TestCaseRunResult.Failure,
                "Failure",
                casePrefix + $"zombie cleanup: StartRunTime={startRunTime.Value:yyyy-MM-dd HH:mm:ss} is set but zero RunResult records exist after the 5min timeout — execution hung after start (StartRunTime predating this run means it is stale from a previous run)");
        }

        /// <summary>
        /// P-Fix-RowComposition: pure outcome judgment over raw result rows.
        /// Bookkeeping rows ('Workflow formatted prompt words', 'start:N', 'end')
        /// carry no step status and are counted dynamically. The legacy code
        /// hardcoded the expected total as totalDefinedSteps + 4 (assuming every
        /// case has a Login result row); login-less cases produce one row less
        /// and were wrongly finalized as Failure even when all steps passed.
        /// Extracted as a pure function so unit tests can verify the judgment
        /// without the AutoJob + DB stack.
        /// </summary>
        /// <param name="rows">(TestSteps, ActualResult) pairs from TestCaseRunResultEntity.</param>
        /// <param name="totalDefinedSteps">Defined step count from TestStepComplete (start:N fallback).</param>
        /// <returns>
        /// (IsSuccess, StepsComplete, FailCount):
        /// IsSuccess — every non-bookkeeping row contains "status":"passed";
        /// StepsComplete — step rows (total minus bookkeeping) >= totalDefinedSteps,
        ///   so an optional Login row counts as a step row and both login and
        ///   non-login cases judge correctly;
        /// FailCount — non-bookkeeping rows lacking "passed" (for PostResult/debug).
        /// </returns>
        internal static (bool IsSuccess, bool StepsComplete, int FailCount) EvaluateFinalOutcome(
            IEnumerable<(string TestSteps, string ActualResult)> rows, int totalDefinedSteps)
        {
            var rowList = rows?.ToList() ?? new List<(string, string)>();
            int bookkeepingRows = 0;
            int failCount = 0;
            foreach (var (testSteps, actualResult) in rowList)
            {
                var label = (testSteps ?? "").Trim().ToLowerInvariant();
                if (label.StartsWith("start") || label.StartsWith("end")
                    || label.StartsWith("workflow formatted"))
                {
                    bookkeepingRows++;
                    continue;
                }
                bool passed;
                try
                {
                    passed = SecurityHelper.Base64Decoded(actualResult ?? "")
                        .Replace(" ", "").Contains("\"status\":\"passed\"");
                }
                catch
                {
                    passed = false;
                }
                if (!passed)
                {
                    failCount++;
                }
            }
            bool isSuccess = failCount == 0;
            bool stepsComplete = rowList.Count - bookkeepingRows >= totalDefinedSteps;
            return (isSuccess, stepsComplete, failCount);
        }

        #endregion

        #region PostExec Pipeline

        private async Task PostExec_AutoLockSteps(TestCaseRunHistoryEntity testCaseRunHistoryEntity, TData<List<TestCaseRunResultEntity>> runResultList)
        {
            var autoLockStartTime = DateTime.Now;
            try
            {
                /* P-Fix-AutoStepLockIncremental: Per-step locking is done in
                 * OrchestratorStepExecutor.ExecuteSingleStepAsync (fire-and-forget).
                 *
                 * ConsolidateAsync is still called once here (and in ClosedLoopService.FinalizeAsync)
                 * to check whether all steps are locked → upgrade to IsLockQuery (global lock).
                 * Multiple calls are idempotent (ConsolidateAsync just re-evaluates state). */
                await _batchLockProcessor.ConsolidateAsync(
                    testCaseRunHistoryEntity.TestCaseId, null, testCaseRunHistoryEntity.SuiteId);

                try
                {
                    var lockResult = await _lockStatusProvider.GetLockedStepsAsync(testCaseRunHistoryEntity.TestCaseId, testCaseRunHistoryEntity.SuiteId);
                    var lockedStepNos = lockResult.Data?
                        .Where(l => l.IsStepLock)
                        .Select(l => l.StepNo)
                        .OrderBy(n => n)
                        .ToList() ?? new List<int>();

                    await _executionTraceBLL.WriteTraceAsync(
                        testCaseRunHistoryEntity.RunGuid, testCaseRunHistoryEntity.SuiteId, testCaseRunHistoryEntity.TestCaseId,
                        "PostExec_AutoLockSteps", "Success",
                        startTime: autoLockStartTime, endTime: DateTime.Now,
                        outputSnapshot: JsonConvert.SerializeObject(new { lockedStepNos, totalLocked = lockedStepNos.Count }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PostExec_AutoLockSteps: {traceEx.Message}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"PostExec_AutoLockSteps 失败: TestCaseId={testCaseRunHistoryEntity.TestCaseId}", ex);
                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        testCaseRunHistoryEntity.RunGuid, testCaseRunHistoryEntity.SuiteId, testCaseRunHistoryEntity.TestCaseId,
                        "PostExec_AutoLockSteps", "Failed",
                        startTime: autoLockStartTime, endTime: DateTime.Now,
                        errorMessage: ex.Message);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PostExec_AutoLockSteps: {traceEx.Message}");
                }
            }
        }

        private async Task PostExec_RestoreMCPInfoFromLock(TestCaseRunHistoryEntity testCaseRunHistoryEntity, TData<List<TestCaseRunResultEntity>> runResultList)
        {
            try
            {
                if (runResultList?.Data == null || !runResultList.Data.Any())
                    return;

                if (testCaseRunHistoryEntity.RunResult == TestCaseRunResult.Failure)
                {
                    LogHelper.Info($"PostExec_GenerateLockedStepResults: Skipped for TestCaseId={testCaseRunHistoryEntity.TestCaseId} because run result is Failure");
                    return;
                }

                var lockResult = await _lockStatusProvider.GetLockedStepsAsync(testCaseRunHistoryEntity.TestCaseId, testCaseRunHistoryEntity.SuiteId);

                if (lockResult?.Data == null || !lockResult.Data.Any())
                    return;

                var lockWithMcp = lockResult.Data
                    .Where(l => l.IsStepLock && !string.IsNullOrEmpty(l.MCPToolCallName))
                    .ToList();

                if (!lockWithMcp.Any())
                    return;

                var lockByStepNo = lockWithMcp.GroupBy(l => l.StepNo).ToDictionary(g => g.Key, g => g.First());
                var lockByTestSteps = lockWithMcp
                    .Where(l => !string.IsNullOrEmpty(l.TestSteps))
                    .GroupBy(l => l.TestSteps.Trim())
                    .ToDictionary(g => g.Key, g => g.First());

                var allSteps = runResultList.Data.OrderBy(r => r.BaseCreateTime).ToList();

                bool anyUpdated = false;
                int stepIndex = 0;
                foreach (var runResult in allSteps)
                {
                    if (!string.IsNullOrEmpty(runResult.MCPToolCallName))
                        continue;

                    if (StepClassificationHelper.IsAuxiliaryStep(runResult.TestSteps))
                        continue;

                    stepIndex++;

                    LockTestCaseQueryEntity matchedLock = null;

                    if (!string.IsNullOrEmpty(runResult.TestSteps)
                        && lockByTestSteps.TryGetValue(runResult.TestSteps.Trim(), out var textMatch))
                    {
                        matchedLock = textMatch;
                    }
                    else if (lockByStepNo.TryGetValue(stepIndex, out var orderMatch))
                    {
                        matchedLock = orderMatch;
                    }

                    if (matchedLock != null)
                    {
                        runResult.MCPToolCallName = matchedLock.MCPToolCallName;
                        runResult.MCPToolCallInput = matchedLock.MCPToolCallInput;
                        runResult.UseMCPToolCall = matchedLock.UseMCPToolCall;
                        anyUpdated = true;
                        LogHelper.Info($"Restored MCP info for TestCaseId={runResult.TestCaseId} StepNo={stepIndex}: MCPToolCallName={matchedLock.MCPToolCallName}");
                    }
                }

                if (anyUpdated)
                {
                    foreach (var runResult in runResultList.Data)
                    {
                        if (!string.IsNullOrEmpty(runResult.MCPToolCallName))
                        {
                            await testCaseRunResultBLL.SaveForm(runResult);
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"PostExec_RestoreMCPInfoFromLock failed: TestCaseId={testCaseRunHistoryEntity.TestCaseId}", ex);
            }
        }

        private async Task PostExec_GenerateLockedStepResults(TestCaseRunHistoryEntity testCaseRunHistoryEntity, TData<List<TestCaseRunResultEntity>> runResultList)
        {
            var generateStartTime = DateTime.Now;
            try
            {
                if (runResultList?.Data == null || !runResultList.Data.Any())
                    return;

                var lockResult = await _lockStatusProvider.GetLockedStepsAsync(testCaseRunHistoryEntity.TestCaseId, testCaseRunHistoryEntity.SuiteId);

                if (lockResult?.Data == null || !lockResult.Data.Any())
                    return;

                var lockedSteps = lockResult.Data
                    .Where(l => l.IsStepLock)
                    .OrderBy(l => l.StepNo)
                    .ToList();

                if (!lockedSteps.Any())
                    return;

                var existingResults = runResultList.Data.ToList();
                var existingTestStepsTexts = existingResults
                    .Where(r => !string.IsNullOrEmpty(r.TestSteps))
                    .Select(r => r.TestSteps.Trim())
                    .ToHashSet();

                var missingLockedSteps = lockedSteps
                    .Where(l => !string.IsNullOrEmpty(l.TestSteps) && !existingTestStepsTexts.Contains(l.TestSteps.Trim()))
                    .ToList();

                if (!missingLockedSteps.Any())
                {
                    LogHelper.Info($"PostExec_GenerateLockedStepResults: No missing locked steps for TestCaseId={testCaseRunHistoryEntity.TestCaseId}");
                    return;
                }

                int createdCount = 0;
                foreach (var lockEntity in missingLockedSteps)
                {
                    var newResult = new TestCaseRunResultEntity
                    {
                        TestCaseId = testCaseRunHistoryEntity.TestCaseId,
                        RunGuid = testCaseRunHistoryEntity.RunGuid,
                        TestSteps = lockEntity.TestSteps,
                        ExpectResult = lockEntity.ExpectResult,
                        ActualResult = lockEntity.ActualResult,
                        TestScript = lockEntity.TestScript,
                        MCPToolCallName = lockEntity.MCPToolCallName,
                        MCPToolCallInput = lockEntity.MCPToolCallInput,
                        UseMCPToolCall = lockEntity.UseMCPToolCall,
                        EnvironmentId = testCaseRunHistoryEntity.EnvironmentId,
                        SuiteId = testCaseRunHistoryEntity.SuiteId,
                        Scheme = lockEntity.Scheme,
                        TestCase = lockEntity.TestCase,
                        Certificate = lockEntity.Certificate,
                        DomeFileUrl = lockEntity.DomeFileUrl,
                        ScreenShortUrl = lockEntity.ScreenShortUrl,
                        GenPhase_TestScript = lockEntity.GenPhase_TestScript,
                    };
                    newResult.BaseCreateTime = DateTime.Now;
                    newResult.BaseModifyTime = DateTime.Now;

                    await testCaseRunResultBLL.SaveForm(newResult);
                    createdCount++;
                    LogHelper.Info($"PostExec_GenerateLockedStepResults: Created TestCaseRunResultEntity for locked step TestCaseId={testCaseRunHistoryEntity.TestCaseId} StepNo={lockEntity.StepNo} TestSteps={lockEntity.TestSteps}");
                }

                LogHelper.Info($"PostExec_GenerateLockedStepResults: Completed for TestCaseId={testCaseRunHistoryEntity.TestCaseId}, Created={createdCount} locked step results");

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        testCaseRunHistoryEntity.RunGuid, testCaseRunHistoryEntity.SuiteId, testCaseRunHistoryEntity.TestCaseId,
                        "PostExec_GenerateLockedStepResults", "Success",
                        startTime: generateStartTime, endTime: DateTime.Now,
                        outputSnapshot: JsonConvert.SerializeObject(new { createdCount, totalLockedSteps = lockedSteps.Count, missingCount = missingLockedSteps.Count }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PostExec_GenerateLockedStepResults: {traceEx.Message}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"PostExec_GenerateLockedStepResults failed: TestCaseId={testCaseRunHistoryEntity.TestCaseId}", ex);
                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        testCaseRunHistoryEntity.RunGuid, testCaseRunHistoryEntity.SuiteId, testCaseRunHistoryEntity.TestCaseId,
                        "PostExec_GenerateLockedStepResults", "Failed",
                        startTime: generateStartTime, endTime: DateTime.Now,
                        errorMessage: ex.Message);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PostExec_GenerateLockedStepResults: {traceEx.Message}");
                }
            }
        }

        private async Task PostExec_DetectFailurePattern(TestCaseRunHistoryEntity testCaseRunHistoryEntity)
        {
            try
            {
                if (testCaseRunHistoryEntity.RunResult != TestCaseRunResult.Failure)
                    return;

                if (string.IsNullOrEmpty(testCaseRunHistoryEntity.IssueSummary))
                    return;

                var failurePatternBLL = new FailurePatternBLL();
                var patternId = failurePatternBLL.GetFailurePatternSummary(testCaseRunHistoryEntity.IssueSummary);

                var debugEntry = YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.ExecutionFailed(
                    reason: $"FailurePattern detected: {patternId}",
                    testCaseId: testCaseRunHistoryEntity.TestCaseId,
                    testCaseName: testCaseRunHistoryEntity.TestName,
                    suggestion: $"This failure matches pattern '{patternId}'. Review similar failures in the FailurePattern analysis dashboard."
                );

                var capturedSuiteId = testCaseRunHistoryEntity.SuiteId;
                var capturedRunGuid = testCaseRunHistoryEntity.RunGuid;
                _ = System.Threading.Tasks.Task.Run(async () =>
                {
                    try
                    {
                        var debugBll = new YiSha.Business.AIMCPPlaywright.DebugInfoBLL();
                        await debugBll.SaveDebugInfoAsync(capturedSuiteId, new List<YiSha.Entity.AIMCPPlaywright.DebugInfoEntry> { debugEntry }, capturedRunGuid);
                    }
                    catch (Exception exDebug)
                    {
                        LogHelper.Error($"DebugInfo save failed for FailurePattern detection: {exDebug.Message}");
                    }
                });

                LogHelper.Info($"FailurePattern detected for TestCaseId={testCaseRunHistoryEntity.TestCaseId}: {patternId}");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"PostExec_DetectFailurePattern failed for TestCaseId={testCaseRunHistoryEntity.TestCaseId}: {ex.Message}", ex);
            }
        }

        #endregion
    }
}
