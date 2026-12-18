using Microsoft.Extensions.Hosting;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    public class StartupConsistencyCheckService : IHostedService
    {
        private readonly TestCaseRunHistoryEntityBLL _testCaseRunHistoryEntityBLL = new TestCaseRunHistoryEntityBLL();
        private readonly TestCaseCurrentRunningBLL _testCaseCurrentRunningBLL = new TestCaseCurrentRunningBLL();
        private readonly TestCaseRunResultBLL _testCaseRunResultBLL = new TestCaseRunResultBLL();
        private readonly DownstreamTriggerService _downstreamTriggerService = new DownstreamTriggerService();

        public async Task StartAsync(CancellationToken cancellationToken)
        {
            try
            {
                LogHelper.Info("StartupConsistencyCheck: Starting consistency check...");

                // P1-Fix-SlowAutoJobSql: Query only Running/Recording cases directly at DB level
                // (filter was previously done in memory after loading ALL rows including
                // ActualResult Base64 column — caused GB-scale data transfer on startup).
                // Use lightweight projection to skip ActualResult/TestStepComplete large columns.
                var runningCases = await _testCaseRunHistoryEntityBLL.GetRunningLightListByProjectAsync(
                    projectId: null,
                    runningStatuses: new List<TestCaseRunStatus>
                    {
                        TestCaseRunStatus.Running,
                        TestCaseRunStatus.Recording
                    });

                if (runningCases == null || runningCases.Count == 0)
                {
                    LogHelper.Info("StartupConsistencyCheck: No running cases found.");
                    return;
                }

                LogHelper.Info($"StartupConsistencyCheck: Found {runningCases.Count} cases in Running/Recording state.");

                foreach (var runningCase in runningCases)
                {
                    try
                    {
                        var currentRunningItems = await _testCaseCurrentRunningBLL.GetList(
                            new TestCaseCurrentRunningListParam
                            {
                                TestCaseId = runningCase.TestCaseId
                            });

                        bool hasCurrentRunningEntity = currentRunningItems?.Data != null &&
                            currentRunningItems.Data.Any(cr => cr.TestCaseId == runningCase.TestCaseId &&
                                cr.EnvironmentId == runningCase.EnvironmentId);

                        // B5 fix: Recording cases MUST always be recovered after restart,
                        // because RecordingCoordinator in-memory state (ConcurrentDictionary)
                        // is lost on restart — the Orchestrator's WaitAsync can never receive
                        // a signal, so the recording can never complete.
                        if (hasCurrentRunningEntity && runningCase.RunStatus != TestCaseRunStatus.Recording)
                        {
                            LogHelper.Info($"StartupConsistencyCheck: TestCaseId={runningCase.TestCaseId} has CurrentRunningEntity, leaving alone (not orphaned).");
                            continue;
                        }

                        if (runningCase.RunStatus == TestCaseRunStatus.Recording)
                        {
                            LogHelper.Info($"StartupConsistencyCheck: TestCaseId={runningCase.TestCaseId} is Recording (RunStatus=5) — always recovering (RecordingCoordinator state lost on restart).");
                        }
                        else
                        {
                            LogHelper.Info($"StartupConsistencyCheck: TestCaseId={runningCase.TestCaseId} is Running but has no CurrentRunningEntity (proven orphan). Recovering...");
                        }

                        var runResults = await _testCaseRunResultBLL.GetList(
                            new TestCaseRunResultListParam { RunGuid = runningCase.RunGuid });

                        bool hasEndRecord = runResults?.Data != null &&
                            runResults.Data.Any(r => r.TestSteps.ToLower().StartsWith("end"));

                        if (hasEndRecord)
                        {
                            var failCount = runResults.Data.Count(t =>
                            {
                                try { return !SecurityHelper.Base64Decoded(t.ActualResult ?? "").Replace(" ", "").Contains("\"status\":\"passed\""); }
                                catch { return true; }
                            });
                            var auxCount = StepClassificationHelper.CountAuxiliarySteps(
                                runResults.Data.Select(r => r.TestSteps ?? string.Empty));
                            runningCase.RunResult = failCount == auxCount ? TestCaseRunResult.Success : TestCaseRunResult.Failure;
                        }
                        else
                        {
                            runningCase.RunResult = TestCaseRunResult.Failure;
                        }

                        runningCase.RunStatus = TestCaseRunStatus.Finished;
                        runningCase.EndRunTime = DateTime.Now;
                        // F2 (spec: harness-all-stage-architect-fde-review): never persist a
                        // Failure terminal state with an empty PostResult — the recovered row
                        // must explain HOW it got finalized, and the F3 cascade below quotes
                        // this message as the downstream Blocked reason.
                        if (runningCase.RunResult == TestCaseRunResult.Failure && string.IsNullOrEmpty(runningCase.PostResult))
                        {
                            runningCase.PostResult = hasEndRecord
                                ? "StartupConsistencyCheck: recovered orphan Running case, end-record judged as failure"
                                : "StartupConsistencyCheck: recovered orphan Running case (no end-record, process crashed mid-run)";
                        }
                        await _testCaseRunHistoryEntityBLL.SaveForm(runningCase);

                        LogHelper.Info($"StartupConsistencyCheck: Recovered orphan TestCaseId={runningCase.TestCaseId}, set to Finished+{runningCase.RunResult}");

                        // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                        // Startup recovery finalized this orphan as Failure — cascade-block
                        // its Deferred dependents immediately instead of the 60min
                        // ForceReleaseStaleDeferred kill.
                        if (runningCase.RunResult == TestCaseRunResult.Failure)
                        {
                            try
                            {
                                await _downstreamTriggerService.OnUpstreamFailedAsync(
                                    runningCase.TestCaseId,
                                    runningCase.RunBatchGuid,
                                    runningCase.TestName,
                                    runningCase.PostResult);
                            }
                            catch (Exception cascadeEx)
                            {
                                LogHelper.Error($"[DownstreamTrigger] Startup-recovery cascade failed for TestCaseId={runningCase.TestCaseId}: {cascadeEx.Message}");
                            }
                        }

                        var capturedSuiteId = runningCase.SuiteId;
                        var capturedRunGuid = runningCase.RunGuid;
                        var capturedTestCaseId = runningCase.TestCaseId;
                        var capturedTestName = runningCase.TestName;
                        var capturedRunResult = runningCase.RunResult;
                        _ = Task.Run(async () =>
                        {
                            try
                            {
                                var debugBll = new DebugInfoBLL();
                                await debugBll.SaveDebugInfoAsync(capturedSuiteId, new List<DebugInfoEntry>
                                {
                                    DebugInfoCollector.ExecutionFailed(
                                        $"StartupConsistencyCheck: Running case without CurrentRunningEntity (proven orphan). Set to Finished+{capturedRunResult}",
                                        capturedTestCaseId, capturedTestName ?? "",
                                        null, null, null,
                                        "This case was in Running state at server startup but had no CurrentRunningEntity, indicating a crash during previous execution.")
                                }, capturedRunGuid);
                            }
                            catch (Exception exDebug)
                            {
                                LogHelper.Error($"DebugInfo save failed for StartupConsistencyCheck: {exDebug.Message}");
                            }
                        });
                    }
                    catch (Exception exCase)
                    {
                        LogHelper.Error($"StartupConsistencyCheck: Failed to recover TestCaseId={runningCase.TestCaseId}: {exCase.Message}", exCase);
                    }
                }

                LogHelper.Info("StartupConsistencyCheck: Consistency check completed.");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"StartupConsistencyCheck: Error during consistency check: {ex.Message}", ex);
            }
        }

        public Task StopAsync(CancellationToken cancellationToken)
        {
            return Task.CompletedTask;
        }
    }
}
