using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Info about a downstream case that was released from Deferred
    /// </summary>
    public class ReleasedDownstreamInfo
    {
        public long TestCaseId { get; set; }
        public long RunHistoryId { get; set; }
        public long SuiteId { get; set; }
        public long EnvironmentId { get; set; }
        public long ProjectId { get; set; }
    }

    /// <summary>
    /// Downstream trigger — when an upstream case completes, handle downstream Deferred cases.
    /// Upstream success → release downstream to NoStart.
    /// Upstream failure → cascade failure to downstream (Finished+Failure).
    /// </summary>
    public class DownstreamTriggerService
    {
        private readonly DebugInfoBLL _debugInfoBLL;
        private readonly TestCaseDependencyBLL _dependencyBLL;
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBLL;

        public DownstreamTriggerService() : this(null, null, null) { }

        /// <summary>测试用：允许注入 mock 依赖</summary>
        internal DownstreamTriggerService(
            DebugInfoBLL debugInfoBll,
            TestCaseDependencyBLL dependencyBll,
            TestCaseRunHistoryEntityBLL runHistoryBll)
        {
            _debugInfoBLL = debugInfoBll ?? new DebugInfoBLL();
            _dependencyBLL = dependencyBll ?? new TestCaseDependencyBLL();
            _runHistoryBLL = runHistoryBll ?? new TestCaseRunHistoryEntityBLL();
        }

        /// <summary>
        /// Called when a test case completes execution (success or failure).
        /// Routes to the appropriate handler based on upstream result.
        /// </summary>
        public async Task<List<ReleasedDownstreamInfo>> OnUpstreamCompletedAsync(
            long testCaseId, string runBatchGuid, bool upstreamSuccess, string upstreamCaseName = null, string upstreamReason = null)
        {
            await _debugInfoBLL.SaveDebugInfoAsync(0, new List<DebugInfoEntry> {
                new DebugInfoEntry { TestCaseId = testCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Info, Message = $"OnUpstreamCompletedAsync: TestCaseId={testCaseId}, upstreamSuccess={upstreamSuccess}, upstreamCaseName={upstreamCaseName}, runBatchGuid={runBatchGuid}" }
            }, runBatchGuid);

            if (upstreamSuccess)
            {
                return await OnUpstreamFinishedAsync(testCaseId, runBatchGuid);
            }
            else
            {
                return await OnUpstreamFailedAsync(testCaseId, runBatchGuid, upstreamCaseName, upstreamReason);
            }
        }

        /// <summary>
        /// Upstream succeeded: release downstream Deferred cases to NoStart
        /// if ALL their upstreams are now resolved.
        /// </summary>
        public async Task<List<ReleasedDownstreamInfo>> OnUpstreamFinishedAsync(long testCaseId, string runBatchGuid)
        {
            var releasedCases = new List<ReleasedDownstreamInfo>();

            if (string.IsNullOrEmpty(runBatchGuid))
            {
                LogHelper.Warn($"[DownstreamTrigger] TestCaseId={testCaseId} has no RunBatchGuid, skipping trigger");
                return releasedCases;
            }

            try
            {
                var readyDownstreamIds = await _dependencyBLL.FindReadyDownstreamAsync(testCaseId, runBatchGuid);

                if (!readyDownstreamIds.Any())
                {
                    LogHelper.Info($"[DownstreamTrigger] TestCaseId={testCaseId} finished, no downstream ready yet");
                    return releasedCases;
                }

                foreach (var downstreamId in readyDownstreamIds)
                {
                    var info = await ReleaseDeferredCaseAsync(downstreamId);
                    if (info != null)
                        releasedCases.Add(info);
                }

                LogHelper.Info($"[DownstreamTrigger] TestCaseId={testCaseId} finished, released {readyDownstreamIds.Count} downstream cases: [{string.Join(",", readyDownstreamIds)}]");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[DownstreamTrigger] Failed for TestCaseId={testCaseId}: {ex.Message}", ex);
            }

            return releasedCases;
        }

        /// <summary>
        /// Upstream failed: cascade failure to all downstream Deferred cases.
        /// Transition: Deferred → Finished+Blocked with reason "blocked by upstream".
        /// F3 (fail-fast propagation): the cascade is TRANSITIVE — a cascade-blocked case is
        /// itself a failed upstream for its own dependents, so blocking propagates down the
        /// whole chain immediately instead of each level waiting the 60min Deferred timeout.
        /// </summary>
        public async Task<List<ReleasedDownstreamInfo>> OnUpstreamFailedAsync(
            long testCaseId, string runBatchGuid, string upstreamCaseName = null, string upstreamReason = null)
        {
            var releasedCases = new List<ReleasedDownstreamInfo>();

            if (string.IsNullOrEmpty(runBatchGuid))
            {
                LogHelper.Warn($"[DownstreamTrigger] TestCaseId={testCaseId} has no RunBatchGuid, skipping failure cascade");
                return releasedCases;
            }

            try
            {
                var downstreamEdges = await _dependencyBLL.GetDownstreamEdges(testCaseId, runBatchGuid);
                if (downstreamEdges == null || !downstreamEdges.Any())
                {
                    LogHelper.Info($"[DownstreamTrigger] TestCaseId={testCaseId} failed, no downstream to cascade");
                    return releasedCases;
                }

                var caseName = upstreamCaseName ?? testCaseId.ToString();

                // F3: BFS traversal over the dependency graph (iterative — no recursion,
                // so chain depth cannot overflow the stack).
                // Cycle protection: `visited` (TestCaseId-level) guarantees each TestCaseId is
                // processed at most once per cascade wave, so circular dependencies terminate.
                // CascadeFailureToDownstreamAsync only blocks records still in an active state
                // (Deferred/NoStart/Running), so already-Finished cases are a second natural
                // termination guard (also makes concurrent cascades idempotent).
                var visited = new HashSet<long> { testCaseId };
                var pending = new Queue<(long DownstreamId, long UpstreamId, string UpstreamName, string UpstreamReason)>();
                foreach (var downstreamId in downstreamEdges.Select(e => e.TestCaseId).Distinct())
                {
                    pending.Enqueue((downstreamId, testCaseId, caseName, upstreamReason));
                }

                var blockedCount = 0;
                while (pending.Count > 0)
                {
                    var current = pending.Dequeue();
                    if (!visited.Add(current.DownstreamId))
                        continue;

                    var blockedRecord = await CascadeFailureToDownstreamAsync(
                        current.DownstreamId, current.UpstreamId, current.UpstreamName, current.UpstreamReason);
                    if (blockedRecord == null)
                        continue;

                    blockedCount++;

                    // Enqueue the blocked case's own dependents so the block keeps propagating
                    // transitively. The reason explicitly states this case was cascade-blocked,
                    // keeping each downstream PostResult specific (no generic timeout message).
                    var nextEdges = await _dependencyBLL.GetDownstreamEdges(blockedRecord.TestCaseId, runBatchGuid);
                    if (nextEdges == null || !nextEdges.Any())
                        continue;

                    foreach (var nextId in nextEdges.Select(e => e.TestCaseId).Distinct())
                    {
                        pending.Enqueue((
                            nextId,
                            blockedRecord.TestCaseId,
                            blockedRecord.TestName ?? blockedRecord.TestCaseId.ToString(),
                            $"级联 Blocked（上游 TestCaseId={current.UpstreamId} 失败）"));
                    }
                }

                LogHelper.Info($"[DownstreamTrigger] TestCaseId={testCaseId} failed, cascaded failure to {blockedCount} downstream cases (transitive)");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[DownstreamTrigger] Failure cascade failed for TestCaseId={testCaseId}: {ex.Message}", ex);
            }

            return releasedCases;
        }

        /// <summary>
        /// Transition a Deferred case to NoStart so AutoJob can consume it
        /// </summary>
        private async Task<ReleasedDownstreamInfo> ReleaseDeferredCaseAsync(long testCaseId)
        {
            var listResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
            {
                TestCaseId = testCaseId,
                RunStatus = new List<TestCaseRunStatus> { TestCaseRunStatus.Deferred }
            });

            if (listResult?.Data == null)
                return null;

            foreach (var runHistory in listResult.Data)
            {
                if (runHistory.RunStatus == TestCaseRunStatus.Deferred)
                {
                    runHistory.RunStatus = TestCaseRunStatus.NoStart;
                    await _runHistoryBLL.SaveForm(runHistory);
                    LogHelper.Info($"[DownstreamTrigger] TestCaseId={testCaseId} RunHistoryId={runHistory.Id} Deferred → NoStart");

                    return new ReleasedDownstreamInfo
                    {
                        TestCaseId = testCaseId,
                        RunHistoryId = runHistory.Id ?? 0,
                        SuiteId = runHistory.SuiteId,
                        EnvironmentId = runHistory.EnvironmentId,
                        ProjectId = runHistory.ProjectId
                    };
                }
            }

            return null;
        }

        /// <summary>
        /// Cascade failure: transition a Deferred case to Finished+Blocked with a specific
        /// blocked reason ("upstream TestCaseId=<id> failed: <reason>").
        /// Returns the blocked RunHistory record so the caller can cascade transitively,
        /// or null when no active record was found (no records / already Finished).
        /// </summary>
        private async Task<TestCaseRunHistoryEntity> CascadeFailureToDownstreamAsync(
            long testCaseId, long upstreamTestCaseId, string upstreamCaseName, string upstreamReason)
        {
            // Query all records for this TestCaseId and find the one that should be blocked
            var allResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
            {
                TestCaseId = testCaseId
            });

            if (allResult?.Data == null || !allResult.Data.Any())
            {
                await _debugInfoBLL.SaveDebugInfoAsync(0, new List<DebugInfoEntry> {
                    new DebugInfoEntry { TestCaseId = testCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Error, Message = $"CascadeFailure: TestCaseId={testCaseId} NO RECORDS FOUND" }
                });
                return null;
            }

            // Log all records for debugging
            var suiteId = allResult.Data.FirstOrDefault()?.SuiteId ?? 0;
            var recordEntries = allResult.Data.Select(rh => new DebugInfoEntry
            {
                TestCaseId = testCaseId,
                Category = "Dependency",
                Severity = (int)DebugInfoSeverity.Warn,
                Message = $"CascadeFailure: TestCaseId={testCaseId}, RunHistoryId={rh.Id}, RunStatus={rh.RunStatus}, RunResult={rh.RunResult}, RunBatchGuid={rh.RunBatchGuid}"
            }).ToList();
            await _debugInfoBLL.SaveDebugInfoAsync(suiteId, recordEntries, allResult.Data.FirstOrDefault()?.RunGuid);

            // Find the first record in an active state (Deferred, NoStart, Running) and block it
            // Use single query result instead of re-querying to avoid race condition with AutoJob
            var activeRecord = allResult.Data.FirstOrDefault(rh =>
                rh.RunStatus == TestCaseRunStatus.Deferred ||
                rh.RunStatus == TestCaseRunStatus.NoStart ||
                rh.RunStatus == TestCaseRunStatus.Running);

            if (activeRecord == null)
            {
                await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> {
                    new DebugInfoEntry { TestCaseId = testCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Warn, Message = $"CascadeFailure: TestCaseId={testCaseId} NO ACTIVE RECORD (all Finished/NoRun?)" }
                }, allResult.Data.FirstOrDefault()?.RunGuid);
                return null;
            }

            var prevStatus = activeRecord.RunStatus;
            activeRecord.RunStatus = TestCaseRunStatus.Finished;
            activeRecord.RunResult = TestCaseRunResult.Blocked;
            // F3: message must be specific — identify the failed upstream TestCaseId and
            // the brief reason, NOT a generic timeout message.
            var reasonText = string.IsNullOrEmpty(upstreamReason) ? "无法获取输入变量" : upstreamReason;
            activeRecord.PostResult = $"上游依赖 TestCaseId={upstreamTestCaseId} [{upstreamCaseName}] 执行失败: {reasonText}";
            await _runHistoryBLL.SaveForm(activeRecord);

            await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> {
                new DebugInfoEntry { TestCaseId = testCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Error, Message = $"CascadeFailure DONE: TestCaseId={testCaseId} RunHistoryId={activeRecord.Id} {prevStatus} → Finished+Blocked (upstream TestCaseId={upstreamTestCaseId} [{upstreamCaseName}] failed: {reasonText})" }
            }, activeRecord.RunGuid);

            LogHelper.Warn($"[DownstreamTrigger] TestCaseId={testCaseId} RunHistoryId={activeRecord.Id} {prevStatus} → Finished+Blocked (upstream TestCaseId={upstreamTestCaseId} [{upstreamCaseName}] failed)");

            // Return the blocked record so the caller can cascade transitively.
            // Cascade-blocked cases are already Finished, should NOT trigger DirectRun.
            return activeRecord;
        }

        /// <summary>
        /// Force-release all Deferred cases older than timeoutMinutes.
        /// Used for circular dependency fallback and startup recovery.
        /// 超时的 Deferred case 标记为 Blocked("deferred timeout")，避免无限卡死。
        /// P0: 同 RunBatchGuid 若仍有上游处于 Running/Deferred/NoStart，跳过 ForceRelease（避免长上游误杀下游）。
        /// P1: 默认超时 60min（commit 39d4933 由 90min 收敛；AutoJob 调用处同样传 60）。
        /// F3 (spec: harness-all-stage-architect-fde-review): 本兜底仅处理上游失联的
        /// 遗留 Deferred；上游失败终态的下游已由 OnUpstreamFailedAsync 级联即时 Blocked。
        /// </summary>
        public async Task<int> ForceReleaseStaleDeferredAsync(int timeoutMinutes = 60)
        {
            var listResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
            {
                RunStatus = new List<TestCaseRunStatus> { TestCaseRunStatus.Deferred }
            });

            if (listResult?.Data == null || listResult.Data.Count == 0)
            {
                LogHelper.Info($"[DownstreamTrigger] ForceReleaseStaleDeferred: no Deferred cases (timeout={timeoutMinutes}min)");
                return 0;
            }

            var cutoff = DateTime.Now.AddMinutes(-timeoutMinutes);
            var staleCandidates = listResult.Data
                .Where(h => h.BaseModifyTime.HasValue && h.BaseModifyTime.Value < cutoff)
                .ToList();

            if (staleCandidates.Count == 0)
            {
                LogHelper.Info($"[DownstreamTrigger] ForceReleaseStaleDeferred: {listResult.Data.Count} Deferred cases exist but none older than {timeoutMinutes}min");
                return 0;
            }

            var releasedCount = 0;
            var skippedActiveUpstream = 0;

            foreach (var runHistory in staleCandidates)
            {
                if (await HasActiveUpstreamInSameBatchAsync(runHistory))
                {
                    skippedActiveUpstream++;
                    LogHelper.Info(
                        $"[DownstreamTrigger] ForceReleaseStaleDeferred: skip TestCaseId={runHistory.TestCaseId} " +
                        $"RunHistoryId={runHistory.Id} — same batch still has active upstream " +
                        $"(RunBatchGuid={runHistory.RunBatchGuid})");
                    continue;
                }

                var age = DateTime.Now - runHistory.BaseModifyTime?.ToUniversalTime();
                runHistory.RunStatus = TestCaseRunStatus.Finished;
                runHistory.RunResult = TestCaseRunResult.Blocked;
                runHistory.PostResult = $"Deferred 状态超时（>{timeoutMinutes}min），可能上游未触发或循环依赖";
                await _runHistoryBLL.SaveForm(runHistory);

                await _debugInfoBLL.SaveDebugInfoAsync(runHistory.SuiteId, new List<DebugInfoEntry> {
                    new DebugInfoEntry { TestCaseId = runHistory.TestCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Warn, Message = $"ForceReleaseStaleDeferred: TestCaseId={runHistory.TestCaseId} RunHistoryId={runHistory.Id} Deferred → Finished+Blocked (age={age?.TotalMinutes:F1}min)" }
                }, runHistory.RunGuid);

                LogHelper.Warn($"[DownstreamTrigger] Force-release stale Deferred TestCaseId={runHistory.TestCaseId} (age={age?.TotalMinutes:F1}min) → Finished+Blocked");

                // F3 fail-fast: the force-released case just became terminal (Blocked), so its own
                // downstream dependents must be cascade-blocked NOW with this specific reason,
                // instead of each of them waiting its own 60min Deferred timeout.
                try
                {
                    await OnUpstreamFailedAsync(
                        runHistory.TestCaseId, runHistory.RunBatchGuid,
                        runHistory.TestName,
                        $"Deferred 状态超时（>{timeoutMinutes}min）");
                }
                catch (Exception cascadeEx)
                {
                    LogHelper.Error($"[DownstreamTrigger] Force-release cascade failed for TestCaseId={runHistory.TestCaseId}: {cascadeEx.Message}", cascadeEx);
                }

                releasedCount++;
            }

            if (skippedActiveUpstream > 0 || releasedCount > 0)
            {
                LogHelper.Warn(
                    $"[DownstreamTrigger] ForceReleaseStaleDeferred: released={releasedCount}, " +
                    $"skippedActiveUpstream={skippedActiveUpstream}, staleCandidates={staleCandidates.Count}, " +
                    $"deferredTotal={listResult.Data.Count}, timeout={timeoutMinutes}min");
            }

            return releasedCount;
        }

        /// <summary>
        /// P0: 同 RunBatchGuid 的直接上游若仍为 Running / Deferred / NoStart，则下游 Deferred 仍在合法等待，不可 ForceRelease。
        /// </summary>
        private async Task<bool> HasActiveUpstreamInSameBatchAsync(TestCaseRunHistoryEntity deferredHistory)
        {
            if (deferredHistory == null || string.IsNullOrEmpty(deferredHistory.RunBatchGuid))
            {
                return false;
            }

            var upstreamEdges = await _dependencyBLL.GetUpstreamEdges(
                deferredHistory.TestCaseId, deferredHistory.RunBatchGuid);
            if (upstreamEdges == null || !upstreamEdges.Any())
            {
                return false;
            }

            var upstreamIds = upstreamEdges
                .Select(e => e.UpstreamCaseId)
                .Where(id => id > 0)
                .Distinct()
                .ToList();
            if (upstreamIds.Count == 0)
            {
                return false;
            }

            var activeStatuses = new List<TestCaseRunStatus>
            {
                TestCaseRunStatus.Running,
                TestCaseRunStatus.Deferred,
                TestCaseRunStatus.NoStart
            };

            var activeResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
            {
                TestCaseIdList = upstreamIds,
                RunStatus = activeStatuses
            });

            if (activeResult?.Data == null || activeResult.Data.Count == 0)
            {
                return false;
            }

            return activeResult.Data.Any(h =>
                string.Equals(h.RunBatchGuid, deferredHistory.RunBatchGuid, StringComparison.OrdinalIgnoreCase));
        }
    }
}
