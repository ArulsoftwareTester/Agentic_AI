using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Data;
using System.Diagnostics;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Data.Repository;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// AutoJob 触发的测试用例执行
    ///
    /// [重要] 推荐使用 ExecuteTestCaseDirect API 直接调用 Orchestrator:
    ///   POST /TestCase/ExecuteTestCaseDirect
    ///   Body: { testCaseId, suiteId, environmentId, runMode: "standard"|"start"|"lock" }
    ///
    /// 本 AutoJob 仍保留用于兼容旧流程，内部已改为调用 OrchestratorEngine。
    /// Dify 执行工作流 (GenerateAndRunTestCase_MCPTool) 已被 Orchestrator 替代。
    /// </summary>
    public class PostTestCaseToAIAgentJob : IJobTask
    {
        private readonly IConfiguration _configuration;

        TestCaseCurrentRunningBLL testCaseCurrentRunningBLL = new TestCaseCurrentRunningBLL();
        AIWorkFlowBLL aiWorkFlowBLL = new AIWorkFlowBLL();
        ProjectBLL projectBLL = new ProjectBLL();
        TestCaseRunHistoryEntityBLL testCaseRunHistoryEntityBLL = new();
        AgentAccountSecretService agentAccountSecretService = new();
        EnvironmentService environmentService = new();
        TestCaseBLL testCaseBLL = new TestCaseBLL();
        private readonly ILockStatusProvider _lockStatusProvider = new LockStatusProvider(new TestCaseBLL(), new TestCaseRunResultBLL());
        private LockVariableReplacementService _lockVariableReplacementService;
        private LockVariableReplacementService LockVarReplaceService
        {
            get
            {
                if (_lockVariableReplacementService == null)
                {
                    LogHelper.Warn("[PostJob] LockVariableReplacementService not available from DI, falling back to manual instantiation");
                    _lockVariableReplacementService = new LockVariableReplacementService(
                        new LockTestCaseQueryBLL(),
                        new TestCaseVariableService(),
                        BuiltinVariableManager.Instance);
                }
                return _lockVariableReplacementService;
            }
        }
        private readonly FailureContextService _failureContextService = new FailureContextService();
        private readonly ExecutionTraceBLL _executionTraceBLL = new ExecutionTraceBLL();
        private readonly DependencyResolverService _dependencyResolverService;
        private readonly DownstreamTriggerService _downstreamTriggerService = new DownstreamTriggerService();
        private readonly LoginMutexTriggerService _loginMutexTriggerService = new LoginMutexTriggerService();
        private DebugInfoBLL debugBll = new DebugInfoBLL();

        private static readonly ConcurrentDictionary<long, int> _deferCountByTestCaseId = new ConcurrentDictionary<long, int>();
        private const int MAX_DEFER_ATTEMPTS = 3;

        /// <summary>
        /// P-Fix-LiveBatchSweep: A batch is considered ALIVE if any of its rows was
        /// updated within this window (completion/failure saves refresh BaseModifyTime).
        /// Used by MarkStaleNoStartAsBlockedAsync to avoid sweeping healthy queued
        /// NoStart cases in large batches that structurally take hours to drain.
        /// </summary>
        private const int BatchActivityWindowMinutes = 15;
        // Minimum wall-clock window before PreFlight defers may give up. Without this,
        // AutoJob ticks re-pick the same NoStart case within seconds and the 3-attempt
        // counter fills up almost instantly — killing cases during a short MCP busy
        // spell instead of waiting for recovery (observed: 3 defers in ~10s).
        private static readonly ConcurrentDictionary<long, DateTime> _firstDeferAtByTestCaseId = new ConcurrentDictionary<long, DateTime>();
        private static readonly TimeSpan MinDeferWindowBeforeGiveUp = TimeSpan.FromMinutes(2);

        // PreFlight probing is implemented in the shared PreFlightGate
        // (YiSha.Business\AIMCPPlaywright\PreFlightGate.cs) so the DirectRun
        // API path performs the same infrastructure checks as AutoJob.

        /* Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
         * Prevents AutoJob from dispatching the same case (testCaseId + environmentId + suiteId)
         * twice concurrently. Lock has 10-minute stale timeout — if Orchestrator crashed
         * without releasing, the lock auto-expires and AutoJob can re-dispatch.
         *
         * Key format: $"tc{testCaseId}_env{environmentId}_suite{suiteId}"
         * Value: DateTime when lock was acquired (UTC)
         *
         * The actual ConcurrentDictionary lives in CaseReentryLockRegistry (YiSha.Business)
         * to avoid a circular dependency: YiSha.Business.AutoJob references YiSha.Business,
         * but NOT vice versa. CaseExecutionOrchestrator (in YiSha.Business) calls
         * CaseReentryLockRegistry directly; PostTestCaseToAIAgentJob delegates to it via
         * the public static methods below. Both share the same dictionary instance. */
        private static readonly ConcurrentDictionary<string, DateTime> _activeRunLocks
            = CaseReentryLockRegistry._activeRunLocks;

        private const double RunLockStaleMinutes = 10.0;

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
        /// Try to acquire a run lock for the (testCaseId, environmentId, suiteId) triple.
        /// Returns true if acquired (or stale lock was force-removed). Returns false if
        /// another active lock exists (case is currently being executed by another AutoJob tick).
        /// </summary>
        public static bool TryAcquireRunLock(long testCaseId, long environmentId, long suiteId)
        {
            return CaseReentryLockRegistry.TryAcquireRunLock(testCaseId, environmentId, suiteId);
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
        /// Release the run lock for the (testCaseId, environmentId, suiteId) triple.
        /// Called by Orchestrator in ExecuteCaseAsync finally block.
        /// </summary>
        public static void ReleaseRunLock(long testCaseId, long environmentId, long suiteId)
        {
            CaseReentryLockRegistry.ReleaseRunLock(testCaseId, environmentId, suiteId);
        }

        public PostTestCaseToAIAgentJob(IConfiguration configuration = null)
        {
            _configuration = configuration ?? GlobalContext.Configuration;
            _dependencyResolverService = new DependencyResolverService(
                new TestCaseVariableService());
        }

        public const int DefaultSigleRunCount = 1;
        /// <summary>
        /// Max concurrent cases per project in batch run mode.
        /// P6: Raised from 1 to 2 (per-project concurrency). Safe because
        /// LlmRateLimitCoordinator staggers LLM calls via a sliding-window
        /// token bucket keyed by deployment name. When the gpt-5.2 RPM quota
        /// is exhausted, TryAcquire returns false and the case is deferred
        /// (RunStatus=Deferred) to the next AutoJob tick. This prevents HTTP
        /// 429 rate limiting while allowing two cases to run in parallel when
        /// quota is available.
        /// </summary>
        public const int DefaultBatchRunCount = 2;

        /// <summary>
        /// Case-level overall timeout in seconds. Cases running longer than this are treated as zombies
        /// and cleaned up by CleanupZombieCasesAsync. Default: 600s (10 min).
        /// Recording state is exempt (Recording has its own 35min timeout via step-timeout spec).
        /// Override via CASE_TIMEOUT_SECONDS environment variable.
        /// </summary>
        private const int CASE_TIMEOUT_SECONDS = 600;

        public async Task<TData> Start()
        {
            TData result = new() { Tag = 1 };

            // Case-level timeout: cleanup zombie cases (Running > 10min, not Recording)
            // Runs BEFORE scheduling new cases to free up concurrency slots
            int caseTimeoutSeconds = CASE_TIMEOUT_SECONDS;
            if (int.TryParse(Environment.GetEnvironmentVariable("CASE_TIMEOUT_SECONDS"), out var envTimeout) && envTimeout > 0)
            {
                caseTimeoutSeconds = envTimeout;
            }
            try
            {
                int cleanedCount = await CleanupZombieCasesAsync(caseTimeoutSeconds);
                if (cleanedCount > 0)
                {
                    LogHelper.Warn($"[AutoJob] ZombieCleanup: Cleaned {cleanedCount} zombie cases (Running > {caseTimeoutSeconds}s)");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[AutoJob] ZombieCleanup failed: {ex.Message}", ex);
            }

            List<ProjectEntity> projectList = (await projectBLL.GetList(new ProjectListParam())).Data;
            foreach (ProjectEntity project in projectList)
            {
                int batchContainerCount = GetScreenContainerCount(project, ScreenNameEnum.Batch);
                result = await PostTestCaseToAI(batchContainerCount, project);
            }

            // P5.2 / P1: 兜底释放超过 60 分钟的 Deferred case（避免循环依赖或上游未触发导致永久卡死）。
            // P0: ForceRelease 内部会跳过「同 batch 仍有活跃上游」的下游，避免长 case 误杀。
            try
            {
                int releasedCount = await _downstreamTriggerService.ForceReleaseStaleDeferredAsync(60);
                if (releasedCount > 0)
                {
                    LogHelper.Warn($"[AutoJob] ForceReleaseStaleDeferredAsync released {releasedCount} stale Deferred cases → Blocked");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[AutoJob] ForceReleaseStaleDeferredAsync failed: {ex.Message}", ex);
            }

            // P5.4-M3: 扫描超过 60 分钟的 NoStart 孤儿 case（可能是 batch 入队中断遗留），标记为 Blocked
            try
            {
                int orphanedCount = await MarkStaleNoStartAsBlockedAsync(60);
                if (orphanedCount > 0)
                {
                    LogHelper.Warn($"[AutoJob] MarkStaleNoStartAsBlockedAsync marked {orphanedCount} orphaned NoStart cases → Blocked (batch interrupted)");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[AutoJob] MarkStaleNoStartAsBlockedAsync failed: {ex.Message}", ex);
            }

            return result;
        }

        /// <summary>
        /// P5.4-M3: 标记超时的 NoStart 孤儿 case 为 Blocked。
        /// 这些 case 可能是 batch 入队中断遗留的（Task.WhenAll 异常、进程崩溃等），
        /// 60 分钟未被执行说明已无人触发，标记为 Blocked("batch interrupted") 保持统计一致。
        ///
        /// P1-Fix-SlowAutoJobSql: Use GetRunningLightListByProjectAsync (lightweight projection)
        /// instead of GetList() to avoid loading ActualResult Base64 large column for every
        /// NoStart case globally. This query runs every AutoJob tick; the heavy version
        /// contributed to DB connection pool exhaustion.
        /// </summary>
        private async Task<int> MarkStaleNoStartAsBlockedAsync(int timeoutMinutes)
        {
            // P-Fix-UTC-Mismatch (Task 6.6): Use DateTime.UtcNow (NOT DateTime.Now) because
            // SQL Server's GETDATE() returns UTC (Azure SQL default), and BaseModifyTime column
            // values are stored as UTC. The C# app server runs in UTC+8 (China), so DateTime.Now
            // is 8 hours ahead of UTC — every recently-updated case looked 8 hours "stale" and
            // got Blocked immediately. Using UtcNow aligns the cutoff with the DB-stored UTC
            // timestamps. Evidence: BaseCreateTime=10:49:00 UTC just reset, cutoff from
            // DateTime.Now=18:49:11 (local) -> 17:49:11 — comparison 10:49:00 < 17:49:11 = TRUE
            // (stale) even though only 11 seconds had actually elapsed.
            // Spec: consistency-e2e-closure v1.3 Task 6.6.
            var cutoff = DateTime.UtcNow.AddMinutes(-timeoutMinutes);
            var staleCases = await testCaseRunHistoryEntityBLL.GetRunningLightListByProjectAsync(
                projectId: null,
                runningStatuses: new List<TestCaseRunStatus> { TestCaseRunStatus.NoStart });

            if (staleCases == null || staleCases.Count == 0)
                return 0;

            // P-Fix-StaleNoStartBaseCreateTime (Task 6.6): Check BaseModifyTime (when state
            // was last set to NoStart) instead of BaseCreateTime (immutable row creation time).
            // Using BaseCreateTime caused re-enqueued/reset cases to be immediately marked
            // Blocked by the 60-min stale check because their original creation time was days
            // ago — even though they were just reset to NoStart seconds earlier. Evidence:
            // 35/84 cases were Blocked within 30s of Phase B.2 reset with message
            // "NoStart 状态超时（>60min）" despite BaseModifyTime=GETDATE() in reset SQL.
            // Spec: consistency-e2e-closure v1.3 Task 6.6.
            var staleToBlock = staleCases
                .Where(h => h.BaseModifyTime.HasValue && h.BaseModifyTime.Value < cutoff)
                .ToList();

            if (staleToBlock.Count == 0)
                return 0;

            /* P-Fix-LiveBatchSweep (2026-08-31): A stale NoStart row is NOT necessarily an
             * orphan — in a large batch (800+ cases, 3 concurrent slots, ~2min/case) the
             * queue tail structurally waits 8+ hours while nothing refreshes its
             * BaseModifyTime, which is indistinguishable from an interrupted enqueue by
             * the absolute-timeout rule alone. DB evidence (batch 8d794698): 598 healthy
             * queued NoStart cases were Blocked at 15:42 while the batch was actively
             * draining (59 completions, 2-3 Running at sweep time).
             *
             * Fix: group stale candidates by RunBatchGuid and only sweep cases in DEAD
             * batches — no row Running and no row updated within the activity window.
             * Rows with an empty RunBatchGuid (legacy/manual triggers) keep the old
             * behavior since liveness cannot be assessed without a batch identity. */
            var activityCutoff = DateTime.UtcNow.AddMinutes(-BatchActivityWindowMinutes);
            var candidateBatchGuids = staleToBlock
                .Select(h => h.RunBatchGuid)
                .Where(g => !string.IsNullOrEmpty(g))
                .Distinct()
                .ToList();

            var batchRowsByGuid = new Dictionary<string, List<TestCaseRunHistoryEntity>>();
            if (candidateBatchGuids.Count > 0)
            {
                var batchRows = await testCaseRunHistoryEntityBLL.GetLightListByBatchGuidsAsync(candidateBatchGuids);
                foreach (var row in batchRows)
                {
                    if (string.IsNullOrEmpty(row.RunBatchGuid))
                        continue;
                    if (!batchRowsByGuid.TryGetValue(row.RunBatchGuid, out var rows))
                    {
                        rows = new List<TestCaseRunHistoryEntity>();
                        batchRowsByGuid[row.RunBatchGuid] = rows;
                    }
                    rows.Add(row);
                }
            }

            var staleToBlockFinal = new List<TestCaseRunHistoryEntity>();
            var skippedLiveBatches = new List<string>();
            foreach (var batchGroup in staleToBlock.GroupBy(h => h.RunBatchGuid))
            {
                var batchGuid = batchGroup.Key;
                if (!string.IsNullOrEmpty(batchGuid)
                    && batchRowsByGuid.TryGetValue(batchGuid, out var rows)
                    && IsBatchAlive(rows, activityCutoff))
                {
                    skippedLiveBatches.Add(batchGuid);
                    continue;
                }
                staleToBlockFinal.AddRange(batchGroup);
            }

            if (skippedLiveBatches.Count > 0)
            {
                int skippedCount = staleToBlock.Count - staleToBlockFinal.Count;
                LogHelper.Info(
                    $"[AutoJob] MarkStaleNoStartAsBlocked: skipped {skippedCount} stale NoStart cases in " +
                    $"{skippedLiveBatches.Count} LIVE batch(es) (batch still draining; activity within " +
                    $"{BatchActivityWindowMinutes}min). BatchGuids=[{string.Join(", ", skippedLiveBatches)}]");
            }

            if (staleToBlockFinal.Count == 0)
                return 0;

            LogHelper.Warn($"[AutoJob] MarkStaleNoStartAsBlocked: {staleToBlockFinal.Count} orphaned NoStart cases older than {timeoutMinutes}min in DEAD batches → Blocked");

            foreach (var runHistory in staleToBlockFinal)
            {
                runHistory.RunStatus = TestCaseRunStatus.Finished;
                runHistory.RunResult = TestCaseRunResult.Blocked;
                runHistory.PostResult = $"NoStart 状态超时（>{timeoutMinutes}min），可能 batch 入队中断遗留";
                await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
                LogHelper.Warn($"[AutoJob] MarkStaleNoStartAsBlocked: TestCaseId={runHistory.TestCaseId} RunHistoryId={runHistory.Id} → Finished+Blocked");

                // F3 fail-fast: stale NoStart reached a FAILED terminal state (Blocked) —
                // cascade-block its downstream dependents immediately.
                try
                {
                    await _downstreamTriggerService.OnUpstreamFailedAsync(
                        runHistory.TestCaseId, runHistory.RunBatchGuid,
                        runHistory.TestName, runHistory.PostResult);
                }
                catch (Exception cascadeEx)
                {
                    LogHelper.Error($"[DownstreamTrigger] Stale-NoStart failure cascade failed for TestCaseId={runHistory.TestCaseId}: {cascadeEx.Message}");
                }
            }

            return staleToBlockFinal.Count;
        }

        /// <summary>
        /// P-Fix-LiveBatchSweep: A batch is alive when it shows either execution signal:
        ///   1. Any row currently Running (or Recording) — the scheduler is actively
        ///      executing cases from this batch.
        ///   2. Any row whose BaseModifyTime was updated within the activity window —
        ///      completions/failures save the row and refresh BaseModifyTime, so a batch
        ///      that produced a terminal result recently is still draining.
        ///
        /// A dead batch (interrupted enqueue, crashed worker) shows neither signal:
        /// nothing Running, nothing recently updated. Only dead batches are swept.
        ///
        /// Pure function extracted for unit testing (mirrors EvaluatePreFlightResult).
        /// All timestamps are UTC (same basis as the caller's cutoff).
        /// </summary>
        internal static bool IsBatchAlive(
            List<TestCaseRunHistoryEntity> batchRows,
            DateTime activityCutoff)
        {
            if (batchRows == null || batchRows.Count == 0)
                return false;

            // Signal 1: active execution
            if (batchRows.Any(r => r.RunStatus == TestCaseRunStatus.Running
                                 || r.RunStatus == TestCaseRunStatus.Recording))
                return true;

            // Signal 2: recent terminal activity (case completed/failed → row saved)
            return batchRows.Any(r => r.BaseModifyTime.HasValue
                                   && r.BaseModifyTime.Value >= activityCutoff);
        }

        /// <summary>
        /// P-Fix-GhostRunning: Auto-clean "ghost Running" cases.
        /// A ghost Running is a RunHistory record with RunStatus=Running (and StartRunTime set)
        /// but NO corresponding record in the CurrentRunning table. This means the case already
        /// finished (CurrentRunning record was deleted by ClosedLoop) but RunStatus wasn't
        /// updated to Finished (e.g. background task crashed, DB save failed, process restart).
        /// Without cleanup, these ghosts permanently occupy concurrency slots and block AutoJob.
        ///
        /// IMPORTANT: Grace period of 60 seconds. A case is only considered a ghost if
        /// StartRunTime is older than 60s AND no CurrentRunning record exists. This prevents
        /// false positives during the enqueue→launch window (CreateTestCaseRunBatch sets
        /// RunStatus=Running + StartRunTime=now, but CurrentRunning record is written by
        /// OrchestratorEngine ~1-2s later). Without the grace period, freshly enqueued cases
        /// would be mistakenly marked as ghosts and blocked before Orchestrator launches them.
        /// Evidence: batch run 0144fdeb had 5 cases enqueued at 15:50:29-33, CleanGhostRunningAsync
        /// ran at 15:52:00 (90s later) and marked them as Blocked — but Orchestrator hadn't
        /// launched them yet because AutoJob was still in its own concurrency check.
        /// </summary>
        private async Task<int> CleanGhostRunningAsync(List<TestCaseRunHistoryEntity> runHistoryList, HashSet<string> currentRunningRunGuids)
        {
            if (runHistoryList == null || runHistoryList.Count == 0)
                return 0;

            // Grace period: only clean cases that started > 60s ago.
            // This gives Orchestrator time to write the CurrentRunning record after enqueue.
            const int GHOST_GRACE_PERIOD_SECONDS = 60;
            var now = DateTime.Now;

            /* Spec: single-owner-session-lifecycle/spec.md Change 1
             * GhostCleanup NO LONGER releases Python session_pool entries.
             * Reason: Orchestrator is the single owner of session lifecycle. Background
             * session release by GhostCleanup introduced race conditions (Ghost vs Phase4
             * concurrent release) and false positives (slow steps misjudged as stuck).
             * Replaced by: only mark RunStatus=Finished+Blocked. Session is left for
             * Python GC (next init_browser on same runGuid cleans up stale entry). */
            int cleanedCount = 0;
            foreach (var rh in runHistoryList)
            {
                // Only clean Running/Recording states that have no CurrentRunning record
                if (rh.RunStatus != TestCaseRunStatus.Running && rh.RunStatus != TestCaseRunStatus.Recording)
                    continue;
                if (currentRunningRunGuids.Contains(rh.RunGuid))
                    continue; // still has CurrentRunning record, genuinely running

                // Compute elapsed time since the case started. StartRunTime=null means the
                // case was enqueued but never launched by Orchestrator (zombie) — fall back
                // to BaseCreateTime (enqueue time) as the elapsed reference. Both-null yields 0
                // (caught by the grace period check below).
                var startRef = rh.StartRunTime ?? rh.BaseCreateTime;
                var elapsedSinceStart = startRef.HasValue ? (now - startRef.Value).TotalSeconds : 0;

                // Grace period check: skip if within 60s (enqueue→launch window)
                if (elapsedSinceStart < GHOST_GRACE_PERIOD_SECONDS)
                {
                    LogHelper.Info($"[AutoJob] CleanGhostRunning: skipping TestCaseId={rh.TestCaseId} RunGuid={rh.RunGuid} (started {elapsedSinceStart:F1}s ago, within {GHOST_GRACE_PERIOD_SECONDS}s grace period)");
                    continue;
                }

                /* Spec: single-owner-session-lifecycle/spec.md Change 3
                 * Use LastStepTime (per-step heartbeat) as the primary stuck indicator.
                 * LastStepTime is updated by OrchestratorStepExecutor before each step.
                 * - LastStepTime == null && StartRunTime < now-2min → Phase2 stuck (no first step yet)
                 * - LastStepTime != null && LastStepTime < now-10min → truly stuck (no step progress)
                 * - Otherwise → skip (case is actively executing steps)
                 *
                 * Fallback for LastStepTime == null (legacy records / pre-migration):
                 * preserve old StartRunTime 5min guard to avoid killing freshly-launched cases. */
                var lastStep = rh.LastStepTime;
                bool isStuck;
                if (lastStep.HasValue)
                {
                    isStuck = lastStep.Value < now.AddMinutes(-10);
                    if (!isStuck)
                    {
                        LogHelper.Info(
                            $"[GhostCleanup] runGuid={rh.RunGuid}, skipped (LastStepTime recent: {lastStep.Value:HH:mm:ss})");
                        continue;
                    }
                }
                else
                {
                    // Legacy path: LastStepTime null — fall back to StartRunTime guard
                    if (rh.StartRunTime.HasValue && rh.StartRunTime > now.AddMinutes(-5))
                    {
                        LogHelper.Info(
                            $"[GhostCleanup] runGuid={rh.RunGuid}, skipped (StartRunTime too recent, case may be active)");
                        continue;
                    }
                    // StartRunTime null or older than 5min + no LastStepTime → truly stuck
                    isStuck = true;
                }

                try
                {
                    /* Spec: single-owner-session-lifecycle/spec.md Change 1
                     * NO session release here. Only mark status. Orchestrator owns session. */
                    rh.RunStatus = TestCaseRunStatus.Finished;
                    rh.RunResult = TestCaseRunResult.Blocked;
                    rh.PostResult = $"Ghost Running (RunHistory.Running for {elapsedSinceStart:F0}s but CurrentRunning table has no record for RunGuid={rh.RunGuid}). Auto-cleaned by CleanGhostRunningAsync.";
                    await testCaseRunHistoryEntityBLL.SaveForm(rh);

                    // F3 fail-fast: ghost Running reached a FAILED terminal state (Blocked) —
                    // cascade-block its downstream dependents immediately.
                    try
                    {
                        await _downstreamTriggerService.OnUpstreamFailedAsync(
                            rh.TestCaseId, rh.RunBatchGuid, rh.TestName, rh.PostResult);
                    }
                    catch (Exception cascadeEx)
                    {
                        LogHelper.Error($"[DownstreamTrigger] Ghost failure cascade failed for TestCaseId={rh.TestCaseId}: {cascadeEx.Message}");
                    }

                    cleanedCount++;
                    LogHelper.Warn(
                        $"[GhostCleanup] runGuid={rh.RunGuid}, marked as blocked (session left for Python GC) " +
                        $"(was ghost Running for {elapsedSinceStart:F0}s, LastStepTime={(lastStep.HasValue ? lastStep.Value.ToString("HH:mm:ss") : "null")})");
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"[AutoJob] CleanGhostRunning failed for RunGuid={rh.RunGuid}: {ex.Message}", ex);
                }
            }

            return cleanedCount;
        }

        // P-GhostSessionRelease (REMOVED): the ghost session MCP service factory method
        // was deleted in Phase 1 of single-owner-session-lifecycle/spec.md.
        // Spec: single-owner-session-lifecycle/spec.md Change 1 — GhostCleanup no longer
        // releases Python session_pool entries. Orchestrator is the single owner.

        /// <summary>
        /// Cleanup zombie cases: Running > timeoutSeconds AND NOT in Recording state.
        /// Marks them as Failure + Finished, deletes CurrentRunning record, releases cancellation token.
        /// This prevents hung cases from occupying concurrency slots indefinitely.
        ///
        /// IMPORTANT: Does NOT touch Recording state (Recording has its own 35min timeout via step-timeout spec).
        /// IMPORTANT: Does NOT touch Deferred state (Deferred is not Running).
        /// IMPORTANT: Does NOT touch LoginMutex (LoginMutexTriggerService manages it independently;
        ///            case cleanup will naturally release LoginMutex via normal teardown).
        /// </summary>
        private async Task<int> CleanupZombieCasesAsync(int timeoutSeconds)
        {
            // 1. Get all Running cases across all projects (lightweight query, no heavy columns)
            var runningCases = await testCaseRunHistoryEntityBLL.GetRunningLightListByProjectAsync(
                projectId: null,
                runningStatuses: new List<TestCaseRunStatus> { TestCaseRunStatus.Running });

            if (runningCases == null || runningCases.Count == 0)
                return 0;

            // 2. Filter zombies (two types) — see ClassifyZombieForCleanup for the classification rules.
            //    Type A: case started and has had no runner heartbeat for timeoutSeconds
            //    Type B: case was enqueued (BaseCreateTime set) but NEVER started (StartRunTime=null)
            //            — these are orphans where the Orchestrator never launched (race condition,
            //              process crash mid-enqueue, etc.). They are NEVER re-picked by
            //              GetNeedToRunTestCase (which only selects NoStart), so without cleanup
            //              they remain in Running state forever, blocking the batch run completion.
            //
            // P-Fix-ZombieEnqueue (2026-08-09): previously only Type A was cleaned. Type B cases
            // stayed Running forever. Evidence: batch run 55c14be3 had 34 cases stuck Running
            // for 40+ minutes with StartRunTime=null, PostResult='' — AutoJob log showed
            // "没找到正在运行的testcase" because the zombie filter excluded StartRunTime=null.
            const int ENQUEUE_ZOMBIE_THRESHOLD_SECONDS = 120;
            var now = DateTime.Now;
            var zombies = runningCases
                .Where(h => h.RunStatus == TestCaseRunStatus.Running  // explicit double-check
                            && ClassifyZombieForCleanup(
                                h.StartRunTime, h.BaseModifyTime ?? h.BaseCreateTime, now,
                                timeoutSeconds, ENQUEUE_ZOMBIE_THRESHOLD_SECONDS,
                                h.LastStepTime).shouldClean)
                .ToList();

            if (zombies.Count == 0)
                return 0;

            var typeACount = zombies.Count(z => z.StartRunTime.HasValue);
            var typeBCount = zombies.Count - typeACount;
            LogHelper.Warn($"[AutoJob] ZombieCleanup: Found {zombies.Count} zombie cases " +
                           $"(TypeA: heartbeat-timeout={typeACount}, TypeB: enqueued+never-started={typeBCount}), cleaning up...");

            int cleanedCount = 0;
            foreach (var zombie in zombies)
            {
                try
                {
                    /* P-Fix-ZombieRace (2026-08-30): re-verify with a FRESH row read before
                     * writing. The zombie list above is a snapshot; between the list query and
                     * this write, a concurrent writer (scheduler marking Running+StartRunTime,
                     * orchestrator heartbeat) may have changed the row. Evidence: batch 14:06 —
                     * cleaner snapshot saw 0288/02752 as Running+StartRunTime=null (stale entity
                     * copies were overwriting each other mid-run), wrote Cancelled OVER a live
                     * execution and cascade-blocked downstream dependents. Re-fetch by RunGuid
                     * and re-classify: only clean if the row is STILL a zombie right now. */
                    var fresh = await testCaseRunHistoryEntityBLL.GetEntityByRunGuid(zombie.RunGuid);
                    var freshEntity = fresh?.Data;
                    if (freshEntity == null
                        || freshEntity.RunStatus != TestCaseRunStatus.Running
                        || !ClassifyZombieForCleanup(
                                freshEntity.StartRunTime,
                                freshEntity.BaseModifyTime ?? freshEntity.BaseCreateTime,
                                DateTime.Now,
                                timeoutSeconds, ENQUEUE_ZOMBIE_THRESHOLD_SECONDS,
                                freshEntity.LastStepTime).shouldClean)
                    {
                        LogHelper.Info(
                            $"[AutoJob] ZombieCleanup: TestCaseId={zombie.TestCaseId}, RunGuid={zombie.RunGuid} " +
                            $"no longer a zombie on re-check (state changed by concurrent writer), skipping");
                        continue;
                    }
                    // Use the fresh entity for the terminal write so we don't clobber newer fields
                    var toClean = freshEntity;

                    // Mark as Blocked + Finished (Type B uses Blocked, not Failure — case never ran)
                    toClean.RunStatus = TestCaseRunStatus.Finished;
                    var isTypeB = !toClean.StartRunTime.HasValue;
                    toClean.RunResult = isTypeB ? TestCaseRunResult.Blocked : TestCaseRunResult.Failure;
                    toClean.PostResult = isTypeB
                        ? $"Enqueue zombie (StartRunTime=null, Running-never-started > {ENQUEUE_ZOMBIE_THRESHOLD_SECONDS}s) — case was never started by Orchestrator. Cleaned by ZombieCleanup."
                        : $"Case inactivity timeout (no runner heartbeat for {timeoutSeconds}s) — zombie cleanup";
                    toClean.EndRunTime = DateTime.Now;
                    await testCaseRunHistoryEntityBLL.SaveForm(toClean);

                    // F3 fail-fast: zombie reached a FAILED terminal state (TypeA Failure /
                    // TypeB Blocked) — cascade-block its downstream dependents immediately
                    // with the zombie reason.
                    try
                    {
                        await _downstreamTriggerService.OnUpstreamFailedAsync(
                            toClean.TestCaseId, toClean.RunBatchGuid, toClean.TestName, toClean.PostResult);
                    }
                    catch (Exception cascadeEx)
                    {
                        LogHelper.Error($"[DownstreamTrigger] Zombie failure cascade failed for TestCaseId={toClean.TestCaseId}: {cascadeEx.Message}");
                    }

                    // Delete CurrentRunning record (releases concurrency slot)
                    // Using DeleteByRunGuid (P2.1 pattern): single DB call, matches by RunGuid
                    try
                    {
                        await testCaseCurrentRunningBLL.DeleteByRunGuid(toClean.RunGuid);
                        LogHelper.Info($"[AutoJob] ZombieCleanup: Deleted CurrentRunning for RunGuid={toClean.RunGuid}");
                    }
                    catch (Exception crEx)
                    {
                        LogHelper.Error($"[AutoJob] ZombieCleanup: Failed to delete CurrentRunning for RunGuid={toClean.RunGuid}: {crEx.Message}");
                    }

                    // Release cancellation token (cancel background Task)
                    try
                    {
                        RunCancellationRegistry.Release(toClean.RunGuid);
                        LogHelper.Info($"[AutoJob] ZombieCleanup: Released CTS for RunGuid={toClean.RunGuid}");
                    }
                    catch (Exception ctsEx)
                    {
                        LogHelper.Error($"[AutoJob] ZombieCleanup: RunCancellationRegistry.Release failed for RunGuid={toClean.RunGuid}: {ctsEx.Message}");
                    }

                    cleanedCount++;
                    if (isTypeB)
                    {
                        LogHelper.Warn($"[AutoJob] ZombieCleanup: TestCaseId={toClean.TestCaseId}, RunGuid={toClean.RunGuid} → Blocked (TypeB: never-started, marked Running at {toClean.BaseModifyTime ?? toClean.BaseCreateTime})");
                    }
                    else
                    {
                        LogHelper.Warn($"[AutoJob] ZombieCleanup: TestCaseId={toClean.TestCaseId}, RunGuid={toClean.RunGuid} → Failure (TypeA: no runner heartbeat for {timeoutSeconds}s, last heartbeat={toClean.LastStepTime})");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"[AutoJob] ZombieCleanup: Failed to clean zombie TestCaseId={zombie.TestCaseId}, RunGuid={zombie.RunGuid}: {ex.Message}", ex);
                }
            }

            return cleanedCount;
        }

        private async Task<TData> PostTestCaseToAI(int limitedNum, ProjectEntity project)
        {
            // P1 (batch-run-zero-pass-rate-fix/spec.md Task 4): Record AutoJob tick for health watchdog.
            // Start() is idempotent — only starts the background timer on the first call.
            AutoJobHealthWatchdog.RecordTick();
            AutoJobHealthWatchdog.Start();

            TData<TestCaseRunHistoryEntity> needToRunTestCase = null;
            var containerScreenName = ScreenNameEnum.Batch;
            try
            {
                TData obj = new TData();
                string screenNameStr = containerScreenName.ToString();
                var RunningCount = await testCaseCurrentRunningBLL.GetList(new TestCaseCurrentRunningListParam() { ProjectId = project.Id.Value });

                /* P-Fix-SmoothBatchRun: 用 CaseReentryLockRegistry._activeRunLocks 作为并发判断
                 * 权威源，DB 双查（CurrentRunning + RunHistory.Running）只用于清理 ghost/zombie。
                 *
                 * 旧逻辑（DB 双查取较大值）的根本缺陷：
                 *   - DB 查询和 ClosedLoop 清理存在时序竞态：AutoJob tick 看到 5 条幽灵记录，
                 *     几秒后 ClosedLoop 删除 → 用户查 DB 看到的是 0 条，但 AutoJob 已基于 5
                 *     阻塞了调度。
                 *   - background Task 卡死在 MCP/LLM 超时时，CurrentRunning 记录不会被清理
                 *     （只有 ClosedLoop 会删，而 ClosedLoop 只在 OrchestratorEngine 结束时触发）。
                 *
                 * 新逻辑：
                 *   - Active = CaseReentryLockRegistry.GetActiveRunCount(projectId) — 内存锁同步更新
                 *   - DB 双查仅用于诊断日志 + 触发 ghost/zombie 清理（不影响 Active 计数）
                 *   - 10 分钟过期的内存锁保证：即使 Orchestrator 进程崩溃，10 分钟后自动释放
                 */
                int activeRunningCount = CaseReentryLockRegistry.GetActiveRunCount(project.Id.Value);

                int dbCurrentRunningCount = 0;
                int dbTimedOutCount = 0;
                if (RunningCount.Data != null)
                {
                    dbCurrentRunningCount = RunningCount.Data.Count(r => !r.BaseCreateTime.HasValue || r.BaseCreateTime.Value.AddMinutes(30) >= DateTime.Now);
                    dbTimedOutCount = RunningCount.Data.Count - dbCurrentRunningCount;
                    if (dbTimedOutCount > 0)
                    {
                        LogHelper.Info($"[AutoJob] DB CurrentRunning 排除超时: {dbTimedOutCount} 个 Running case 超过30分钟（不计入诊断）");
                    }
                }

                /* 双重检查（仅用于诊断 + ghost 清理，不再计入 Active）：
                 * v3.0: Recording 状态也计入并发（仍占用浏览器 session，不能超发）
                 *
                 * P1-Fix-SlowAutoJobSql: 使用 GetRunningLightListByProjectAsync 而非 GetList()。
                 * GetList() SELECT * 会加载 ActualResult Base64 大字段（最大 1MB+），导致 Azure SQL
                 * 18s+ 慢查询，吃光 ADO.NET 连接池，阻塞主 case 流程。
                 * 新方法只查轻量字段（Id/TestCaseId/RunGuid/RunStatus/StartRunTime 等），
                 * 排除 ActualResult/TestStepComplete/IssueSummary 大字段。
                 */
                var runHistoryRunningList = await testCaseRunHistoryEntityBLL.GetRunningLightListByProjectAsync(
                    project.Id.Value,
                    new List<TestCaseRunStatus> { TestCaseRunStatus.Running, TestCaseRunStatus.Recording });
                int runHistoryRunningCount = 0;
                int zombieCount = 0;
                int ghostCount = 0;
                int graceCount = 0;
                if (runHistoryRunningList != null)
                {
                    // P-Fix-ZombieRunning: StartRunTime==null means the case was enqueued
                    // (RunStatus set to Running by CreateTestCaseRunBatch) but never actually
                    // executed by OrchestratorEngine (which sets StartRunTime on launch).
                    zombieCount = runHistoryRunningList.Count(r => !r.StartRunTime.HasValue);

                    var currentRunningRunGuids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    if (RunningCount.Data != null)
                    {
                        foreach (var cr in RunningCount.Data)
                        {
                            if (!string.IsNullOrEmpty(cr.RunGuid))
                                currentRunningRunGuids.Add(cr.RunGuid);
                        }
                    }

                    var concurrencyCheckNow = DateTime.Now;
                    const int GHOST_GRACE_PERIOD_SECONDS = 60;

                    // P-Fix-SmoothBatchRun: 旧逻辑用 runHistoryRunningCount（DB 双查较大值）作为 Active。
                    // 新逻辑：runHistoryRunningCount 仅用于诊断日志 + 触发 ghost cleanup，不影响 Active。
                    // Active 由内存锁 GetActiveRunCount 提供，DB 状态只用于发现 ghost/zombie 并清理。
                    runHistoryRunningCount = runHistoryRunningList.Count(r =>
                        r.StartRunTime.HasValue &&
                        r.StartRunTime.Value.AddMinutes(30) >= concurrencyCheckNow &&
                        currentRunningRunGuids.Contains(r.RunGuid));

                    graceCount = runHistoryRunningList.Count(r =>
                        r.StartRunTime.HasValue &&
                        r.StartRunTime.Value.AddMinutes(30) >= concurrencyCheckNow &&
                        !currentRunningRunGuids.Contains(r.RunGuid) &&
                        (concurrencyCheckNow - r.StartRunTime.Value).TotalSeconds < GHOST_GRACE_PERIOD_SECONDS);

                    ghostCount = runHistoryRunningList.Count(r =>
                        r.StartRunTime.HasValue &&
                        r.StartRunTime.Value.AddMinutes(30) >= concurrencyCheckNow &&
                        !currentRunningRunGuids.Contains(r.RunGuid) &&
                        (concurrencyCheckNow - r.StartRunTime.Value).TotalSeconds >= GHOST_GRACE_PERIOD_SECONDS);

                    /* P-Fix-SmoothBatchRun: 检测内存锁与 DB 状态不一致 — 内存锁 < DB 表显示的 Running 数，
                     * 说明有 background Task 卡死但 RunHistory.Running 没清理。这种情况要主动清理。 */
                    int memoryLockCount = activeRunningCount;
                    int dbInconsistentRunning = runHistoryRunningList.Count(r =>
                        r.StartRunTime.HasValue &&
                        r.StartRunTime.Value.AddMinutes(30) >= concurrencyCheckNow);
                    if (dbInconsistentRunning > memoryLockCount)
                    {
                        LogHelper.Warn($"[AutoJob] 并发不一致：DB RunHistory.Running={dbInconsistentRunning} > 内存锁={memoryLockCount}，" +
                            $"说明有 background Task 卡死但 RunHistory.Running 没清理，触发 CleanGhostRunningAsync");
                        // 强制清理所有 ghost + grace 状态的 case（不再有 grace period）
                        await CleanGhostRunningAsync(runHistoryRunningList, currentRunningRunGuids);
                        // 二次读 DB Active（清理后再读）
                        activeRunningCount = CaseReentryLockRegistry.GetActiveRunCount(project.Id.Value);
                    }
                    else if (ghostCount > 0)
                    {
                        LogHelper.Warn($"[AutoJob] 并发判断检测到 {ghostCount} 个幽灵 Running (RunHistory.Running >{GHOST_GRACE_PERIOD_SECONDS}s 但 CurrentRunning 表中无记录)，触发清理");
                        await CleanGhostRunningAsync(runHistoryRunningList, currentRunningRunGuids);
                    }
                }
                // P-Fix-SmoothBatchRun: Active 不再 Math.Max(DB, DB)，而是直接用内存锁

                // Intent-Aware Concurrent Scheduling: resolve two-tier limits
                // MaxConcurrentSlots default 3, MaxHoldingSlots default 2
                // Backward-compat: if MaxConcurrentSlots is 0/null, fall back to BatchRunContainers or 3
                int maxConcurrentSlots = project.MaxConcurrentSlots ?? 0;
                if (maxConcurrentSlots <= 0)
                    maxConcurrentSlots = (project.BatchRunContainers > 0 ? project.BatchRunContainers : 3);

                int maxHoldingSlots = project.MaxHoldingSlots ?? 0;
                if (maxHoldingSlots <= 0)
                    maxHoldingSlots = 2; // default: matches current browser session count

                // Intent-Aware Concurrent Scheduling: garbage-collect stale tracker entries
                // before querying counts (orphaned entries from crashed Orchestrator runs).
                StepFlagProgressTracker.CleanupStaleEntries();

                // Intent-Aware Concurrent Scheduling: two-tier check
                // StepFlagProgressTracker is advisory only — CaseReentryLockRegistry remains
                // the authoritative run lock (acquired inside ExecuteCaseAsync).
                int holdingCount = StepFlagProgressTracker.GetHoldingCount(project.Id.Value);
                int releasedCount = StepFlagProgressTracker.GetReleasedCount(project.Id.Value);
                int totalActiveCount = holdingCount + releasedCount;

                LogHelper.Info($"[Scheduler] ProjectId={project.Id}, Holding={holdingCount}/{maxHoldingSlots}, " +
                               $"Released={releasedCount}, Total={totalActiveCount}/{maxConcurrentSlots}, " +
                               $"DB诊断: CurrentRunning={dbCurrentRunningCount}, RunHistoryRunning={runHistoryRunningCount}, " +
                               $"Zombies={zombieCount}, Grace={graceCount}, Ghosts={ghostCount}");
                // P-ConcurrentLaunch: loop to launch multiple cases up to two-tier concurrency limits.
                // Intent-Aware Concurrent Scheduling: continue while BOTH tiers have room:
                //   Tier 1: holdingCount < maxHoldingSlots (browser-intensive login/navigate phase)
                //   Tier 2: totalActiveCount < maxConcurrentSlots (overall Running cap)
                // StepFlagProgressTracker is advisory; the authoritative per-case lock is
                // CaseReentryLockRegistry (acquired at the dispatch decision point since
                // P-Fix-LockForward — see the acquire inside this loop).
                // P-Fix-LockForward: re-check the memory run-lock count EVERY iteration.
                // DirectRun reservations are now acquired synchronously at THEIR decision
                // point, so this count is decision-accurate — it closes the cross-path
                // TOCTOU window where both dispatchers judged the same "empty slot".
                while (holdingCount < maxHoldingSlots
                       && totalActiveCount < maxConcurrentSlots
                       && CaseReentryLockRegistry.GetActiveRunCount(project.Id.Value) < maxConcurrentSlots)
                {
                    needToRunTestCase = await testCaseRunHistoryEntityBLL.GetNeedToRunTestCase(containerScreenName, project.Id);

                    // Deferred cases are automatically skipped by GetNeedToRunTestCase
                    // (it only picks NoStart cases). No need for CheckBatchDependenciesAsync.
                    // DownstreamTriggerService handles Deferred → NoStart transitions.

                    // v3.0: Recording 状态的 case 显式跳过（不调度、不计入并发）。
                    // Recording 是 Running 的子状态（step 失败/用户暂停时进入），AutoJob 不应重复调度。
                    // Spec: interactive-case-recorder/spec.md §4 Case Recording State
                    //
                    // P-ConcurrentLaunch: BREAK (not continue) when Recording state is encountered.
                    // Recording occupies the browser session, and GetNeedToRunTestCase would keep
                    // returning the same Recording case → infinite loop if we used continue.
                    if (needToRunTestCase != null && needToRunTestCase.Data != null
                        && needToRunTestCase.Data.RunStatus == TestCaseRunStatus.Recording)
                    {
                        LogHelper.Info(
                            $"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId} is in Recording state " +
                            $"(RunGuid={needToRunTestCase.Data.RunGuid}), skipping scheduling");
                        break;
                    }

                    if (needToRunTestCase != null && needToRunTestCase.Data != null)
                    {
                        var alreadyRunning = await testCaseCurrentRunningBLL.GetList(
                            new TestCaseCurrentRunningListParam { TestCaseId = needToRunTestCase.Data.TestCaseId });
                        if (alreadyRunning?.Data != null && alreadyRunning.Data.Any())
                        {
                            LogHelper.Warn(
                                $"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId} already has CurrentRunning record " +
                                $"(RunGuid={alreadyRunning.Data.First().RunGuid}), skipping to prevent duplicate execution");
                            needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Running;
                            // P-Fix-StartRunTimeEpoch0 (2026-08-31): rows inserted by the enqueue path carry
                            // StartRunTime=1970-01-01 (EF SetEntityDefaultValue fills null DateTime? on Insert).
                            // This guard-save persists the stale epoch together with Running, so repair it here.
                            // Only set when null/epoch — never overwrite a real start time.
                            if (!needToRunTestCase.Data.StartRunTime.HasValue
                                || needToRunTestCase.Data.StartRunTime == GlobalConstant.DefaultTime)
                            {
                                needToRunTestCase.Data.StartRunTime = DateTime.Now;
                            }
                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                            // P-ConcurrentLaunch: continue to next case (SaveForm set Running,
                            // so GetNeedToRunTestCase won't return this one again)
                            continue;
                        }

                        // Phase 3: Health check — skip cases with 5+ consecutive failures
                        var healthTracker = new CaseHealthTracker(testCaseRunHistoryEntityBLL);
                        int consecutiveFailures = await healthTracker.GetConsecutiveFailureCount(needToRunTestCase.Data.TestCaseId);
                        if (consecutiveFailures >= 5)
                        {
                            int harnessCount = await healthTracker.ReclassifyAsHarnessIfNeeded(needToRunTestCase.Data.TestCaseId);
                            if (harnessCount >= 3)
                            {
                                // Auto-block: persistent HARNESS failures
                                needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Blocked;
                                needToRunTestCase.Data.PostResult = $"Auto-blocked: {consecutiveFailures} consecutive failures ({harnessCount} HARNESS). Regenerate case.";
                                needToRunTestCase.Data.FailureCategory = "HARNESS";
                                await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                                LogHelper.Warn($"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId}: Auto-blocked after {consecutiveFailures} consecutive failures ({harnessCount} HARNESS)");
                                continue;
                            }
                        }

                        // Task 8 (failure-aware scheduling): Lower Priority for cases with
                        // 3+ same-category failures so newer NoStart cases are scheduled first.
                        // GetNeedToRunTestCase orders by Priority DESC — setting Priority=0
                        // pushes this case behind all higher-priority (newer) cases.
                        // The case still runs when no other NoStart cases remain (no starvation).
                        // Idempotent: only lowers when Priority > 0 (prevents infinite loop).
                        int sameCategoryFailures = await healthTracker.GetSameCategoryFailureCount(needToRunTestCase.Data.TestCaseId);
                        if (sameCategoryFailures >= CaseHealthTracker.SameCategoryFailureThreshold
                            && needToRunTestCase.Data.Priority > 0)
                        {
                            int originalPriority = needToRunTestCase.Data.Priority;
                            needToRunTestCase.Data.Priority = 0;
                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                            LogHelper.Info(
                                $"[AutoJob] Task 8: TestCaseId={needToRunTestCase.Data.TestCaseId}: " +
                                $"Lowered Priority {originalPriority} → 0 ({sameCategoryFailures} same-category failures). " +
                                $"Newer NoStart cases will be scheduled first.");
                            continue; // re-query to pick a higher-priority case
                        }

                        AgentAccountSecretEntity agentAccountSecret = await agentAccountSecretService.GetAgentAccountSecretByTestCaseRunHistoryEntity(needToRunTestCase.Data);
                        if (agentAccountSecret == null)
                        {
                            if (needToRunTestCase.Data.RunResult != TestCaseRunResult.Cancelled)
                            {
                                needToRunTestCase.Data.RunResult = TestCaseRunResult.Failure;
                                needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Finished;
                            }
                            LogHelper.Error($"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId}: AgentAccountSecret not found for EnvironmentId={needToRunTestCase.Data.EnvironmentId}");
                            needToRunTestCase.Data.PostResult = $"AgentAccountSecret Not Found (EnvironmentId={needToRunTestCase.Data.EnvironmentId}, TestCaseId={needToRunTestCase.Data.TestCaseId})";
                            var capturedSuiteId_Agent = needToRunTestCase.Data.SuiteId;
                            var capturedRunGuid_Agent = needToRunTestCase.Data.RunGuid;
                            var capturedTestCaseId_Agent = needToRunTestCase.Data.TestCaseId;
                            var capturedTestName_Agent = needToRunTestCase.Data.TestName;
                            _ = System.Threading.Tasks.Task.Run(async () =>
                            {
                                try
                                {
                                    var debugBll = new YiSha.Business.AIMCPPlaywright.DebugInfoBLL();
                                    await debugBll.SaveDebugInfoAsync(capturedSuiteId_Agent, new List<YiSha.Entity.AIMCPPlaywright.DebugInfoEntry>
                                    {
                                        YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.ExecutionFailed(
                                            "PostTestCaseFailed: AgentAccountSecret not found",
                                            capturedTestCaseId_Agent, capturedTestName_Agent ?? "",
                                            null, null, null,
                                            "Check if the AgentAccountSecret is configured for this environment and project")
                                    }, capturedRunGuid_Agent);
                                }
                                catch (Exception exDebug)
                                {
                                    YiSha.Util.LogHelper.Error($"DebugInfo save failed for PostTestCaseFailed: {exDebug.Message}");
                                }
                            });
                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                            obj.Message = "AgentAccountSecretEntity Not Found";
                            obj.Tag = 1;
                            // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                            // The case reached a FAILED terminal state (Finished+Failure) BEFORE
                            // ExecuteViaOrchestrator ran, so the L1698 downstream trigger will never
                            // fire for it. Cascade-block its Deferred dependents NOW with this
                            // specific reason — otherwise they idle until the 60min
                            // ForceReleaseStaleDeferred kill (DB evidence: 1323 Blocked rows).
                            try
                            {
                                await _downstreamTriggerService.OnUpstreamFailedAsync(
                                    needToRunTestCase.Data.TestCaseId,
                                    needToRunTestCase.Data.RunBatchGuid,
                                    needToRunTestCase.Data.TestName,
                                    needToRunTestCase.Data.PostResult);
                            }
                            catch (Exception cascadeEx)
                            {
                                LogHelper.Error($"[DownstreamTrigger] AgentSecret-failure cascade failed for TestCaseId={needToRunTestCase.Data.TestCaseId}: {cascadeEx.Message}");
                            }
                            // P-ConcurrentLaunch: continue to next case instead of returning
                            continue;
                        }

                        // Phase 4.2: validate credentials are not placeholder values
                        // (e.g. "INVALID!@#$"). Fail fast BEFORE execution starts instead
                        // of letting the harness discover the problem mid-run.
                        // Spec: harness-execution-failure-classification-and-feedback Phase 4.
                        // Security: credReason never contains the raw credential value.
                        var (credValid, credReason) = CredentialValidator.Validate(
                            agentAccountSecret.AccountName,
                            agentAccountSecret.Secret);
                        if (!credValid)
                        {
                            LogHelper.Error($"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId}: Credential validation failed: {credReason}");
                            needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Finished;
                            needToRunTestCase.Data.RunResult = TestCaseRunResult.Failure;
                            needToRunTestCase.Data.PostResult = $"Credential validation failed: {credReason}";
                            needToRunTestCase.Data.FailureCategory = "TEST_DATA";
                            needToRunTestCase.Data.EndRunTime = DateTime.Now;
                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                            // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                            // Failed terminal state reached pre-execution (same gap as the
                            // AgentAccountSecret branch above) — cascade-block Deferred
                            // dependents immediately instead of the 60min timeout kill.
                            try
                            {
                                await _downstreamTriggerService.OnUpstreamFailedAsync(
                                    needToRunTestCase.Data.TestCaseId,
                                    needToRunTestCase.Data.RunBatchGuid,
                                    needToRunTestCase.Data.TestName,
                                    needToRunTestCase.Data.PostResult);
                            }
                            catch (Exception cascadeEx)
                            {
                                LogHelper.Error($"[DownstreamTrigger] Credential-failure cascade failed for TestCaseId={needToRunTestCase.Data.TestCaseId}: {cascadeEx.Message}");
                            }
                            // P-ConcurrentLaunch: continue to next case instead of returning
                            continue;
                        }

                        // 设置 AgentAccountId 并立即保存，确保即使后续超时也能正确记录
                        needToRunTestCase.Data.AgentAccountId = agentAccountSecret.Id.Value;
                        await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);

                        EnvironmentEntity environmentEntity = await environmentService.GetEntity(agentAccountSecret.EnvironmentId.Value);
                        var workFlowEntityList = await aiWorkFlowBLL.GetList(new AIWorkFlowListParam());

                        var context = new PreExecContext
                        {
                            RunHistory = needToRunTestCase.Data,
                            Environment = environmentEntity,
                            AgentSecret = agentAccountSecret
                        };

                        context.NeedsReStandardization = context.RunHistory.IsRunFromStart;
                        if (string.IsNullOrEmpty(context.RunHistory.RunGuid))
                        {
                            context.RunHistory.RunGuid = Guid.NewGuid().ToString();
                            LogHelper.Info($"PostJob: Generated new RunGuid={context.RunHistory.RunGuid} for TestCaseId={context.RunHistory.TestCaseId}, RunHistoryId={context.RunHistory.Id}");
                        }
                        // Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
                        // LogicalRunGuid 兜底生成：理论上 RunHistoryFactory 已生成，
                        // 但旧数据 migration 后可能为 null，这里防御性兜底。
                        if (string.IsNullOrEmpty(context.RunHistory.LogicalRunGuid))
                        {
                            context.RunHistory.LogicalRunGuid = Guid.NewGuid().ToString();
                            LogHelper.Info($"PostJob: Backfilled LogicalRunGuid={context.RunHistory.LogicalRunGuid} for TestCaseId={context.RunHistory.TestCaseId}, RunHistoryId={context.RunHistory.Id}");
                        }

                        await testCaseRunHistoryEntityBLL.SaveForm(context.RunHistory);

                        await PreExec_ResolveRoute(context, workFlowEntityList);

                        if (context.Route == null)
                        {
                            obj.Message = "未找到匹配的工作流";
                            if (needToRunTestCase.Data.RunResult != TestCaseRunResult.Cancelled)
                            {
                                needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Finished;
                                needToRunTestCase.Data.RunResult = TestCaseRunResult.Failure;
                            }
                            LogHelper.Error($"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId}: No matching workflow found for project");
                            needToRunTestCase.Data.PostResult = "未找到匹配的工作流";
                            var capturedSuiteId2 = needToRunTestCase.Data.SuiteId;
                            var capturedRunGuid2 = needToRunTestCase.Data.RunGuid;
                            var capturedTestCaseId2 = needToRunTestCase.Data.TestCaseId;
                            var capturedTestName2 = needToRunTestCase.Data.TestName;
                            _ = System.Threading.Tasks.Task.Run(async () =>
                            {
                                try
                                {
                                    var debugBll = new YiSha.Business.AIMCPPlaywright.DebugInfoBLL();
                                    await debugBll.SaveDebugInfoAsync(capturedSuiteId2, new List<YiSha.Entity.AIMCPPlaywright.DebugInfoEntry>
                                    {
                                        YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.ExecutionFailed(
                                            "PostTestCaseFailed: Workflow not found for this project",
                                            capturedTestCaseId2, capturedTestName2 ?? "",
                                            null, null, null,
                                            "Check if the AIWorkFlow is configured for this project")
                                    }, capturedRunGuid2);
                                }
                                catch (Exception exDebug)
                                {
                                    YiSha.Util.LogHelper.Error($"DebugInfo save failed for PostTestCaseFailed: {exDebug.Message}");
                                }
                            });
                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                            obj.Tag = 1;
                            // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                            // Failed terminal state reached pre-execution — cascade-block
                            // Deferred dependents immediately instead of the 60min timeout kill.
                            try
                            {
                                await _downstreamTriggerService.OnUpstreamFailedAsync(
                                    needToRunTestCase.Data.TestCaseId,
                                    needToRunTestCase.Data.RunBatchGuid,
                                    needToRunTestCase.Data.TestName,
                                    needToRunTestCase.Data.PostResult);
                            }
                            catch (Exception cascadeEx)
                            {
                                LogHelper.Error($"[DownstreamTrigger] NoWorkflow-failure cascade failed for TestCaseId={needToRunTestCase.Data.TestCaseId}: {cascadeEx.Message}");
                            }
                            // P-ConcurrentLaunch: continue to next case instead of returning
                            continue;
                        }

                        /* Run Standard 模式下 NeedsReStandardization=false，完全不调 Dify 标准化，
                         * 避免因 TestStepComplete 格式等问题误触发标准化 */
                        if (context.NeedsReStandardization)
                        {
                            var standardizeResult = await PreExec_StandardizeSteps(context, workFlowEntityList);
                            if (!standardizeResult)
                            {
                                /* P-Fix-DifyFallback (2026-07-31): When Dify standardization fails
                                 * for RunFromStart cases, DON'T mark as Failed. The OrchestratorEngine
                                 * has its own OpenAI-based standardization (StandardizeViaOpenAiAsync)
                                 * that uses TestCaseDetail directly — it doesn't depend on Dify output.
                                 *
                                 * Previous behavior: Dify failure → case marked Failed → OrchestratorEngine
                                 * never runs → case never gets a chance to standardize via OpenAI.
                                 *
                                 * Evidence: 5/9 batch-run cases failed with "Standardization failed"
                                 * because Dify workflow returned errors. OrchestratorEngine's
                                 * StandardizeViaOpenAiAsync (which uses Azure OpenAI gpt-5.2) never
                                 * got a chance to run as fallback.
                                 *
                                 * PreExec_StandardizeSteps already restored backup TestStepComplete
                                 * on failure, so the case is in a safe state to continue. The
                                 * OrchestratorEngine will re-standardize from TestCaseDetail because
                                 * runMode="start" sets needsStandardization=true. */
                                LogHelper.Warn(
                                    $"[PreExec] Dify standardization failed for TestCaseId={needToRunTestCase.Data.TestCaseId}, " +
                                    $"falling back to OrchestratorEngine OpenAI standardization (runMode=start). " +
                                    $"TestStepComplete restored to backup, OrchestratorEngine will re-standardize from TestCaseDetail.");
                            }
                        }

                        /* --- 变量替换: 标准化后的 testStepComplete 需要替换变量 ---
                           Orchestrator 内部也会做一次变量替换（确保完整），此处保留是因为
                           标准化步骤本身也可能包含变量占位符 */
                        await PreExec_ReplaceVariables(context);

                        LogHelper.Info($"Debug screenNameStr： {screenNameStr}");

                        /* P8-Fix-DoubleRun: Second alreadyRunning check immediately before ExecuteViaOrchestrator.
                         *
                         * Root cause of double-execution race (evidence: runGuid=b468f43f, 2026-07-21):
                         *   - AutoJob L262 first check: 20:32:01.545 — no CurrentRunning found
                         *   - DirectRun writes CurrentRunning: 20:32:02.358 (5s later, after L262 check passed)
                         *   - AutoJob L439 ExecuteViaOrchestrator: 20:32:07.228 — alreadyRunning but not rechecked
                         *   - Result: both DirectRun and AutoJob call McpLogin → MCP session destroyed → Step 1 fails
                         *
                         * Gap between L262 and L439 (~5s) includes container create, agent account lookup,
                         * PreExec standardize/replace-variables. DirectRun writes CurrentRunning during this gap.
                         *
                         * Fix: re-check CurrentRunning for this TestCaseId right before L439. If DirectRun
                         * has already started, AutoJob should NOT start a second Orchestrator.
                         *
                         * Race window after fix: ~10ms (between this check and ExecuteViaOrchestrator entry).
                         * Acceptable — both sides write CurrentRunning synchronously before launching Orchestrator,
                         * so the loser of this race will see the winner's record on next poll. */
                        var secondAlreadyRunningCheck = await testCaseCurrentRunningBLL.GetList(
                            new TestCaseCurrentRunningListParam { TestCaseId = needToRunTestCase.Data.TestCaseId });
                        var secondCheckData = secondAlreadyRunningCheck?.Data as System.Collections.Generic.IReadOnlyList<TestCaseCurrentRunningEntity>;
                        var (shouldSkipExecute, directRunRunGuid) = ShouldSkipExecuteViaOrchestrator(secondCheckData);
                        if (shouldSkipExecute)
                        {
                            LogHelper.Warn(
                                $"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId} was picked up by DirectRun " +
                                $"during PreExec (RunGuid={directRunRunGuid}), " +
                                $"skipping ExecuteViaOrchestrator to prevent duplicate execution");
                            needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Running;
                            // P-Fix-StartRunTimeEpoch0 (2026-08-31): same repair as the first
                            // alreadyRunning guard above — enqueue-inserted rows carry epoch
                            // StartRunTime; do not persist Running together with 1970-01-01.
                            if (!needToRunTestCase.Data.StartRunTime.HasValue
                                || needToRunTestCase.Data.StartRunTime == GlobalConstant.DefaultTime)
                            {
                                needToRunTestCase.Data.StartRunTime = DateTime.Now;
                            }
                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                            // P-ConcurrentLaunch: continue to next case instead of returning
                            continue;
                        }

                        /* P1-PreFlight: Probe DB/MCP/LLM connectivity before launching
                         * ExecuteViaOrchestrator. If any probe fails, defer the case
                         * (RunStatus=Deferred) and retry on the next AutoJob tick,
                         * up to MAX_DEFER_ATTEMPTS (3). This prevents transient infra
                         * failures (DB timeouts, MCP restarts, LLM rate limits) from
                         * permanently marking cases as Failure.
                         *
                         * Evidence: 17/31 cases in a recent batch were marked Failure
                         * with generic "PreExec error" messages because DB timeouts
                         * propagated to the outer catch block. PreFlight defers these
                         * cases instead, giving them a chance to run when infra recovers.
                         *
                         * The defer counter is per-TestCaseId (not per-RunGuid) so that
                         * the retry limit spans multiple AutoJob ticks. On success or
                         * max-defer failure, the counter is cleared. */
                        var preFlight = await PreFlightGate.CheckAsync(_configuration);
                        if (!preFlight.AllOk)
                        {
                            var deferCount = _deferCountByTestCaseId.AddOrUpdate(
                                needToRunTestCase.Data.TestCaseId, 1, (_, c) => c + 1);
                            var firstDeferAt = _firstDeferAtByTestCaseId.GetOrAdd(
                                needToRunTestCase.Data.TestCaseId, DateTime.UtcNow);
                            // Give up only when BOTH the attempt limit is reached AND the
                            // minimum recovery window has elapsed — a short MCP busy spell
                            // must not kill the case (see MinDeferWindowBeforeGiveUp).
                            bool giveUp = deferCount >= MAX_DEFER_ATTEMPTS
                                && (DateTime.UtcNow - firstDeferAt) >= MinDeferWindowBeforeGiveUp;

                            if (giveUp)
                            {
                                // Max defers reached → mark as Failure (give up)
                                _deferCountByTestCaseId.TryRemove(
                                    needToRunTestCase.Data.TestCaseId, out _);
                                _firstDeferAtByTestCaseId.TryRemove(
                                    needToRunTestCase.Data.TestCaseId, out _);
                                if (needToRunTestCase.Data.RunResult != TestCaseRunResult.Cancelled)
                                {
                                    needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Finished;
                                    needToRunTestCase.Data.RunResult = TestCaseRunResult.Failure;
                                }
                                needToRunTestCase.Data.PostResult =
                                    $"PreFlight failed after {MAX_DEFER_ATTEMPTS} defers: {preFlight.FailureReason}";
                                LogHelper.Warn(
                                    $"[PreFlight] TestCaseId={needToRunTestCase.Data.TestCaseId} " +
                                    $"marked Failure after {MAX_DEFER_ATTEMPTS} defers: {preFlight.FailureReason}");
                            }
                            else
                            {
                                // Defer → KEEP RunStatus=NoStart so the next AutoJob tick re-picks it.
                                // Do NOT set RunStatus=Deferred: GetNeedToRunTestCase only selects
                                // NoStart rows, so a Deferred row has NO retry path and just waits
                                // for the 60min ForceReleaseStaleDeferred kill (DB evidence: 814
                                // cases died this way). Deferred status is reserved for real
                                // dependency waiting (LoginMutex / Downstream chains).
                                needToRunTestCase.Data.RunStatus = TestCaseRunStatus.NoStart;
                                needToRunTestCase.Data.PostResult =
                                    $"PreFlight failed: {preFlight.FailureReason}";
                                LogHelper.Warn(
                                    $"[PreFlight] TestCaseId={needToRunTestCase.Data.TestCaseId} " +
                                    $"deferred, kept NoStart for retry (attempt {deferCount}/{MAX_DEFER_ATTEMPTS}): {preFlight.FailureReason}");
                            }

                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);

                            // F3 fail-fast: when PreFlight gives up, the case reaches a FAILED terminal
                            // state (Finished+Failure) WITHOUT ever executing. Cascade-block downstream
                            // dependents immediately with the PreFlight reason, instead of letting them
                            // wait for the 60min Deferred timeout (DB evidence: 814 cases were killed
                            // by ForceReleaseStaleDeferredAsync with a generic timeout message).
                            if (giveUp)
                            {
                                try
                                {
                                    await _downstreamTriggerService.OnUpstreamFailedAsync(
                                        needToRunTestCase.Data.TestCaseId,
                                        needToRunTestCase.Data.RunBatchGuid,
                                        needToRunTestCase.Data.TestName,
                                        $"PreFlight failed after {MAX_DEFER_ATTEMPTS} defers: {preFlight.FailureReason}");
                                }
                                catch (Exception cascadeEx)
                                {
                                    LogHelper.Error($"[DownstreamTrigger] PreFlight failure cascade failed for TestCaseId={needToRunTestCase.Data.TestCaseId}: {cascadeEx.Message}");
                                }
                            }

                            // Do NOT call ExecuteViaOrchestrator; pick next case
                            continue;
                        }

                        // PreFlight passed → clear any stale defer count for this TestCaseId
                        _deferCountByTestCaseId.TryRemove(needToRunTestCase.Data.TestCaseId, out _);
                        _firstDeferAtByTestCaseId.TryRemove(needToRunTestCase.Data.TestCaseId, out _);

                        // Clear stale PostResult from previous PreFlight failures so the
                        // RunHistory row reflects a clean start for this execution attempt.
                        if (!string.IsNullOrEmpty(needToRunTestCase.Data.PostResult))
                        {
                            needToRunTestCase.Data.PostResult = null;
                            await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);
                            LogHelper.Info(
                                $"PreFlight passed for TestCaseId={needToRunTestCase.Data.TestCaseId}, " +
                                $"cleared stale PostResult from previous failure");
                        }

                        /* P-Fix-LockForward: 决策即占位 (reservation-at-decision).
                         *
                         * Root cause of concurrency overshoot (measured 6 concurrent with
                         * maxConcurrent=3): the run lock used to be acquired seconds later
                         * deep inside ExecuteCaseAsync. In that window DirectRun and AutoJob
                         * both judged the same "empty slot" and stacked their launches
                         * (TOCTOU race). The old non-acquiring peek (HasActiveRunLock)
                         * could not reserve anything.
                         *
                         * Fix: ACQUIRE the run lock HERE, synchronously at the dispatch
                         * decision point. The reservation is immediately visible to
                         * GetActiveRunCount for every dispatcher in this process (DirectRun
                         * gate + this loop's while gate), closing the race. Acquire failure
                         * doubles as the duplicate-same-case guard (replaces the old peek).
                         *
                         * Release: the background task's finally below (idempotent with
                         * ExecuteCaseAsync's own finally, which ADOPTS the pre-acquired lock
                         * via inputs["_runLockPreAcquired"] instead of re-acquiring).
                         * No early-exit path exists between here and the Task.Run below, so
                         * the lock cannot leak on this path. */
                        if (!CaseReentryLockRegistry.TryAcquireRunLock(
                                needToRunTestCase.Data.TestCaseId,
                                needToRunTestCase.Data.EnvironmentId,
                                needToRunTestCase.Data.SuiteId,
                                needToRunTestCase.Data.ProjectId))
                        {
                            LogHelper.Info(
                                $"[AutoJob] TestCaseId={needToRunTestCase.Data.TestCaseId} run lock not acquired " +
                                $"(another path is dispatching or running this case), skipping to next case");
                            continue;
                        }

                        /* P-Fix-429-PerCall: the per-case-launch TryAcquire gate was REMOVED.
                         * OrchestratorOpenAiService now calls TryAcquireWithWaitAsync before
                         * each LLM HTTP call, which is more accurate (one slot per actual
                         * call, not one slot per case launch). The old per-case-launch gate
                         * consumed a slot that wasn't actually used for an LLM call, causing
                         * double-counting and premature deferral.
                         *
                         * If the quota is exhausted when a case starts, the per-call wait
                         * in OrchestratorOpenAiService will pause LLM calls until a slot
                         * frees up (timestamps expire out of the 60s window). This naturally
                         * staggers calls without needing a pre-launch gate. */

                        /* --- 核心改动: 用 OrchestratorEngine 替代 Dify 执行工作流 ---
                           原流程: PreExec_BuildPayload → PreExec_SubmitWorkflow (调 Dify streaming, 2-10min)
                           新流程: OrchestratorEngine.ExecuteAsync (直接调 MCP + OpenAI, 无 Dify 中间层)

                           性能提升:
                           - 去掉 Dify→MCP 往返延迟
                           - 去掉 callback 回写延迟
                           - C# 侧直接控制执行流程，实时感知状态
                           - 支持 LockRoute / AIRoute / AIWithLockedRoute 三种路由

                           保留的 Dify 工作流:
                           - StandardTestCase (标准化步骤, 5-15s, 仍用 Dify)
                           - 其他非执行类工作流 (分析、生成等) */
                        // P-ConcurrentLaunch: Launch ExecuteViaOrchestrator in background (fire-and-forget)
                        // so the while loop can immediately pick the next case without waiting 1-10min.
                        // Capture variables locally to avoid closure sharing across loop iterations.
                        var capturedContext = context;
                        var capturedRunHistory = needToRunTestCase.Data;
                        var capturedTestCaseId = capturedRunHistory.TestCaseId;
                        var capturedEnvId = capturedRunHistory.EnvironmentId;
                        var capturedSuiteId = capturedRunHistory.SuiteId;
                        var capturedProjectId = capturedRunHistory.ProjectId;

                        /* P-Fix-LaunchSlotBlindness (2026-08-31): reserve the slot in
                         * StepFlagProgressTracker SYNCHRONOUSLY, before the background task runs.
                         *
                         * Root cause of sustained over-launch (2-6 cases/min despite
                         * MaxConcurrentSlots=1, batch 8d794698): the while-loop gate reads
                         * tracker counts, but the tracker entry is only created by
                         * RegisterCase AFTER PreExec + Phase2_Login complete — minutes under
                         * load, or NEVER for login-failed cases (BeginRunAsync returns before
                         * RegisterCase). Every 30s tick therefore saw Holding=0 and launched
                         * another case.
                         *
                         * The placeholder (state=Holding, empty LoginNavigateStepNos) makes the
                         * gate see the launch immediately. BeginRunAsync's RegisterCase later
                         * overwrites it with the real step data (AddOrUpdate semantics).
                         * Release happens in CaseExecutionOrchestrator.ExecuteCaseAsync's
                         * finally (P-Fix-SlotLeakOnFailure) and in the background task's
                         * finally below, so a case that never reaches the orchestrator cannot
                         * hold the slot for the 10-min stale timeout. */
                        try
                        {
                            StepFlagProgressTracker.RegisterCase(
                                capturedTestCaseId, capturedEnvId, capturedSuiteId,
                                capturedProjectId,
                                0, Enumerable.Empty<int>());
                        }
                        catch (Exception placeholderEx)
                        {
                            LogHelper.Warn($"[FlagTracker] launch-time placeholder registration failed (non-fatal): {placeholderEx.Message}");
                        }

                        _ = System.Threading.Tasks.Task.Run(async () =>
                        {
                            try
                            {
                                /* P-Fix-LockForward: runLockPreAcquired=true — the lock was
                                 * acquired synchronously at the dispatch decision point above;
                                 * ExecuteCaseAsync adopts it instead of re-acquiring. */
                                await ExecuteViaOrchestrator(capturedContext, capturedRunHistory, runLockPreAcquired: true);
                            }
                            catch (Exception bgEx)
                            {
                                LogHelper.Error($"[AutoJob] Background ExecuteViaOrchestrator failed for TestCaseId={capturedRunHistory.TestCaseId}: {bgEx.Message}", bgEx);
                                try
                                {
                                    if (capturedRunHistory.RunResult != TestCaseRunResult.Cancelled)
                                    {
                                        capturedRunHistory.RunStatus = TestCaseRunStatus.Finished;
                                        capturedRunHistory.RunResult = TestCaseRunResult.Failure;
                                    }
                                    capturedRunHistory.PostResult = $"Background execution exception: {bgEx.Message}";
                                    await testCaseRunHistoryEntityBLL.SaveForm(capturedRunHistory);
                                }
                                catch (Exception saveEx)
                                {
                                    LogHelper.Error($"[AutoJob] Failed to mark TestCaseId={capturedRunHistory.TestCaseId} as failed: {saveEx.Message}");
                                }
                                // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                                // ExecuteViaOrchestrator crashed OUTSIDE its own catch (e.g. the
                                // failure-path SaveForm above threw), so its internal downstream
                                // trigger never ran. Cascade-block Deferred dependents here so
                                // they do not wait the 60min ForceReleaseStaleDeferred kill.
                                try
                                {
                                    await _downstreamTriggerService.OnUpstreamFailedAsync(
                                        capturedRunHistory.TestCaseId,
                                        capturedRunHistory.RunBatchGuid,
                                        capturedRunHistory.TestName,
                                        capturedRunHistory.PostResult);
                                }
                                catch (Exception cascadeEx)
                                {
                                    LogHelper.Error($"[DownstreamTrigger] Background-exception cascade failed for TestCaseId={capturedRunHistory.TestCaseId}: {cascadeEx.Message}");
                                }
                            }
                            finally
                            {
                                /* P-Fix-SmoothBatchRun: 强制兜底释放 RunLock + 清理 DB CurrentRunning
                                 *
                                 * 根因：CaseExecutionOrchestrator 在自己的 finally 块释放锁，
                                 * 但如果 engine.ExecuteAsync 在到达 ExecuteCaseAsync 之前抛异常
                                 * （配置错误、OpenAI/MCP 端点不可达），锁根本没被 acquire，
                                 * Active 计数虚高但不释放。
                                 *
                                 * 兜底策略（无论锁是否被 acquire 都调用 ReleaseRunLock）：
                                 *   - 如果锁存在：被释放，GetActiveRunCount 立即反映槽位归还
                                 *   - 如果锁不存在：TryRemove 返回 false，无副作用
                                 *
                                 * 同时清理 CurrentRunning 记录，避免下次 AutoJob tick 看到 ghost。 */
                                try
                                {
                                    CaseReentryLockRegistry.ReleaseRunLock(
                                        capturedTestCaseId, capturedEnvId, capturedSuiteId);
                                }
                                catch (Exception lockEx)
                                {
                                    LogHelper.Warn($"[AutoJob] Background Task finally ReleaseRunLock failed for TestCaseId={capturedTestCaseId}: {lockEx.Message}");
                                }
                                try
                                {
                                    await testCaseCurrentRunningBLL.DeleteByRunGuid(capturedRunHistory.RunGuid);
                                }
                                catch (Exception crEx)
                                {
                                    // 非致命：CurrentRunning 已被 ClosedLoop 清理或不存在
                                    LogHelper.Warn($"[AutoJob] Background Task finally DeleteByRunGuid failed for RunGuid={capturedRunHistory.RunGuid}: {crEx.Message}");
                                }
                                /* P-Fix-LaunchSlotBlindness: release the launch-time placeholder
                                 * slot. Covers cases that failed BEFORE reaching the orchestrator
                                 * (config error, OpenAI/MCP endpoint unreachable) — those never hit
                                 * CaseExecutionOrchestrator.ExecuteCaseAsync's finally release.
                                 * Idempotent when the orchestrator path already released. */
                                try
                                {
                                    StepFlagProgressTracker.ReleaseCase(
                                        capturedTestCaseId, capturedEnvId, capturedSuiteId);
                                }
                                catch (Exception trackerEx)
                                {
                                    LogHelper.Warn($"[AutoJob] Background Task finally ReleaseCase failed for TestCaseId={capturedTestCaseId}: {trackerEx.Message}");
                                }
                            }
                        });
                        activeRunningCount++;
                        // Intent-Aware Concurrent Scheduling: increment holding locally —
                        // the tracker won't reflect this case until RegisterCase is called
                        // asynchronously by the orchestrator. totalActiveCount tracks the sum.
                        holdingCount++;
                        totalActiveCount++;
                        LogHelper.Info($"[AutoJob] Launched TestCaseId={capturedRunHistory.TestCaseId} in background, Active={activeRunningCount}/{limitedNum}, Holding={holdingCount}/{maxHoldingSlots}, Total={totalActiveCount}/{maxConcurrentSlots} (MemoryLock={CaseReentryLockRegistry.GetActiveRunCount(capturedProjectId)})");
                    }
                    else
                    {
                        obj.Message = "没有需要运行的TestCase";
                        // P-ConcurrentLaunch: no more cases to run, exit the while loop
                        break;
                    }
                }
                // Intent-Aware Concurrent Scheduling SubTask 5.3:
                // Loop exited. If Tier 1 (Holding) is full but Tier 2 (Total) still has room,
                // we're blocked waiting for a Holding case to transition to Released.
                if (holdingCount >= maxHoldingSlots && totalActiveCount < maxConcurrentSlots)
                {
                    LogHelper.Info($"[Scheduler] Holding slots full ({holdingCount}/{maxHoldingSlots}), waiting for release");
                }
                obj.Tag = 1;
                return obj;
            }
            catch (Exception ex)
            {
                Console.WriteLine(ex.ToString());
                LogHelper.Error($"[P-Fix-Diag] PostTestCaseToAIAgentJob CATCH BLOCK ENTERED: TestCaseId={needToRunTestCase?.Data?.TestCaseId}, RunGuid={needToRunTestCase?.Data?.RunGuid}, Exception={ex.GetType().FullName}: {ex.Message}", ex);
                LogHelper.Error($"PostTestCaseToAIAgentJob error: TestCaseId={needToRunTestCase?.Data?.TestCaseId}, RunGuid={needToRunTestCase?.Data?.RunGuid}, Exception={ex.GetType().FullName}: {ex.Message}", ex);
                try
                {
                    if (needToRunTestCase != null && needToRunTestCase.Data != null)
                    {
                        if (needToRunTestCase.Data.RunResult != TestCaseRunResult.Cancelled)
                        {
                            needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Finished;
                            needToRunTestCase.Data.RunResult = TestCaseRunResult.Failure;
                        }
                        // Preserve the actual exception type + message for diagnostics.
                        // The previous generic "internal error occurred" gave zero root-cause signal,
                        // making it impossible to diagnose DB timeouts, EF Core save failures, etc.
                        // Evidence: 17/28 cases in 2026-08-03 batch run had this generic message;
                        // ERROR logs showed "Execution Timeout Expired" and "An error occurred
                        // while saving the entity changes" but the PostResult didn't reflect them.
                        needToRunTestCase.Data.FailureCategory = FailureClassifier.ToDisplayString(
                            FailureClassifier.Classify(ex.Message));
                        needToRunTestCase.Data.PostResult = $"PreExec error: {ex.GetType().Name}: {ex.Message}";
                        await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);

                        var capturedSuiteId3 = needToRunTestCase.Data.SuiteId;
                        var capturedRunGuid3 = needToRunTestCase.Data.RunGuid;
                        var capturedTestCaseId3 = needToRunTestCase.Data.TestCaseId;
                        var capturedTestName3 = needToRunTestCase.Data.TestName;
                        _ = System.Threading.Tasks.Task.Run(async () =>
                        {
                            try
                            {
                                var debugBll = new YiSha.Business.AIMCPPlaywright.DebugInfoBLL();
                                await debugBll.SaveDebugInfoAsync(capturedSuiteId3, new List<YiSha.Entity.AIMCPPlaywright.DebugInfoEntry>
                                {
                                    YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.System(
                                        ex,
                                        $"PostTestCaseFailed: PreExec error for TestCaseId={capturedTestCaseId3}",
                                        testCaseId: capturedTestCaseId3)
                                }, capturedRunGuid3);
                            }
                            catch (Exception exDebug)
                            {
                                LogHelper.Error($"DebugInfo save failed for PostTestCaseFailed: {exDebug.Message}");
                            }
                        });

                        // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                        // The PreExec crash marked this case Finished+Failure — cascade-block
                        // its Deferred dependents now instead of the 60min timeout kill.
                        try
                        {
                            await _downstreamTriggerService.OnUpstreamFailedAsync(
                                needToRunTestCase.Data.TestCaseId,
                                needToRunTestCase.Data.RunBatchGuid,
                                needToRunTestCase.Data.TestName,
                                needToRunTestCase.Data.PostResult);
                        }
                        catch (Exception cascadeEx)
                        {
                            LogHelper.Error($"[DownstreamTrigger] PreExec-error cascade failed for TestCaseId={needToRunTestCase.Data.TestCaseId}: {cascadeEx.Message}");
                        }
                    }
                }
                catch (Exception saveEx)
                {
                    LogHelper.Error($"Failed to mark test case as failed: {saveEx.Message}");
                }
                return new TData { Tag = 0, Message = $"{containerScreenName} Result: An error occurred, please try again later" };
            }
        }

        private enum DependencyCheckResult
        {
            Ready,
            UpstreamPending
        }

        private async Task<DependencyCheckResult> CheckBatchDependenciesAsync(TestCaseRunHistoryEntity runHistory)
        {
            try
            {
                if (runHistory.SuiteId <= 0)
                    return DependencyCheckResult.Ready;

                var resolveResult = await _dependencyResolverService.ResolveDependencies(runHistory.SuiteId);
                if (resolveResult != null && resolveResult.HasCircularDependency)
                {
                    LogHelper.Warn($"[BatchDepCheck] Circular dependency detected in SuiteId={runHistory.SuiteId}, TestCaseId={runHistory.TestCaseId}. CyclePath={resolveResult.CyclePath}. Dependency wait may not resolve correctly.");
                }
                if (resolveResult?.Dependencies == null || resolveResult.Dependencies.Count == 0)
                    return DependencyCheckResult.Ready;

                var currentDepInfo = resolveResult.Dependencies
                    .FirstOrDefault(d => d.TestCaseId == runHistory.TestCaseId);
                if (currentDepInfo?.Dependencies == null || currentDepInfo.Dependencies.Count == 0)
                    return DependencyCheckResult.Ready;

                var upstreamTestCaseIds = currentDepInfo.Dependencies
                    .Select(d => d.TestCaseId)
                    .Distinct()
                    .ToList();

                var upstreamParam = new TestCaseRunHistoryParam
                {
                    TestCaseIdList = upstreamTestCaseIds,
                    SuiteId = runHistory.SuiteId
                };
                var upstreamResult = await testCaseRunHistoryEntityBLL.GetList(upstreamParam);
                if (upstreamResult?.Data == null)
                    return DependencyCheckResult.UpstreamPending;

                var upstreamByTestCaseId = upstreamResult.Data
                    .GroupBy(h => h.TestCaseId)
                    .ToDictionary(g => g.Key, g => g.OrderByDescending(h => h.BaseModifyTime).First());

                bool hasPending = false;

                foreach (var upstreamId in upstreamTestCaseIds)
                {
                    if (!upstreamByTestCaseId.TryGetValue(upstreamId, out var upstreamHistory))
                    {
                        hasPending = true;
                        continue;
                    }

                    if (upstreamHistory.RunStatus == TestCaseRunStatus.NoStart
                        || upstreamHistory.RunStatus == TestCaseRunStatus.Running
                        || upstreamHistory.RunStatus == TestCaseRunStatus.NoRun)
                    {
                        hasPending = true;
                        continue;
                    }
                }

                if (hasPending)
                    return DependencyCheckResult.UpstreamPending;

                _deferCountByTestCaseId.TryRemove(runHistory.TestCaseId, out _);
                return DependencyCheckResult.Ready;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"CheckBatchDependenciesAsync failed for TestCaseId={runHistory.TestCaseId} SuiteId={runHistory.SuiteId}: {ex.Message}", ex);
                var deferCount = _deferCountByTestCaseId.AddOrUpdate(runHistory.TestCaseId, 1, (_, count) => count + 1);
                if (deferCount >= MAX_DEFER_ATTEMPTS)
                {
                    _deferCountByTestCaseId.TryRemove(runHistory.TestCaseId, out _);
                    LogHelper.Warn($"TestCaseId={runHistory.TestCaseId} deferred {deferCount} times, forcing Ready to prevent permanent stuck");
                    return DependencyCheckResult.Ready;
                }
                return DependencyCheckResult.UpstreamPending;
            }
        }

        #region PreExec Pipeline

        /// <summary>
        /// P1-PreFlight: Pure decision helper for PreFlight result evaluation.
        ///
        /// Given a PreFlightResult and the current defer count, decides whether to
        /// defer the case (retry on next AutoJob tick), fail it (max defers reached),
        /// or proceed to execution. Extracted as a pure function for unit testing
        /// (mirrors the ShouldSkipExecuteViaOrchestrator pattern).
        ///
        /// Decision matrix:
        ///   PreFlight passes (or null) → (shouldDefer=false, shouldFail=false)
        ///   PreFlight fails, newCount < max  → (shouldDefer=true,  shouldFail=false)
        ///   PreFlight fails, newCount >= max → (shouldDefer=false, shouldFail=true)
        /// </summary>
        /// <param name="preFlight">PreFlight probe result (null = not run, treated as pass)</param>
        /// <param name="currentDeferCount">Current defer count for this TestCaseId (before this attempt)</param>
        /// <param name="maxDeferAttempts">Max allowed defers before marking Failure</param>
        /// <returns>(shouldDefer, shouldFail, newDeferCount)</returns>
        internal static (bool shouldDefer, bool shouldFail, int newDeferCount) EvaluatePreFlightResult(
            PreFlightResult preFlight, int currentDeferCount, int maxDeferAttempts)
        {
            if (preFlight == null || preFlight.AllOk)
                return (false, false, currentDeferCount);

            int newCount = currentDeferCount + 1;
            if (newCount >= maxDeferAttempts)
                return (false, true, newCount);
            return (true, false, newCount);
        }

        /// <summary>
        /// P-Fix-ZombieEnqueue (2026-08-09): Pure decision helper for zombie cleanup classification.
        ///
        /// Two zombie types are recognized:
        ///   Type A — case started but its last runner heartbeat exceeded timeoutSeconds.
        ///            Returned as (shouldClean=true, isTypeB=false) → caller marks Failure.
        ///   Type B — case was enqueued (BaseCreateTime set) but NEVER started (StartRunTime=null)
        ///            and the enqueue age exceeded enqueueThresholdSeconds (default 120s).
        ///            Returned as (shouldClean=true, isTypeB=true) → caller marks Blocked.
        ///
        /// Type B is the new branch added by P-Fix-ZombieEnqueue. Before this fix, only Type A
        /// was cleaned; Type B cases remained in Running state forever because:
        ///   - GetNeedToRunTestCase only selects NoStart (never re-picks Running)
        ///   - The original zombie filter excluded StartRunTime=null cases
        /// This caused batch runs to appear "stuck" with Running cases that never completed.
        ///
        /// Extracted as a pure function so the classification can be unit-tested without
        /// DB/IO (mirrors EvaluatePreFlightResult / ShouldSkipExecuteViaOrchestrator pattern).
        ///
        /// P-Fix-ZombieRace (2026-08-30): Type B now measures the never-started window from
        /// `markedRunningAt` (the moment the row LAST entered Running, i.e. BaseModifyTime)
        /// instead of BaseCreateTime. Evidence: concurrent batch 14:06 — reset/retried rows
        /// keep their original BaseCreateTime (hours old), so the moment such a row passed
        /// through any Running+StartRunTime=null window (scheduler skip paths, pre-Submit
        /// gap, or a concurrent writer's stale entity copy), Type B fired INSTANTLY with
        /// zero grace and cancelled cases that were actually executing mid-run.
        /// BaseModifyTime is bumped on every transition to Running, giving the intended
        /// 120s grace regardless of row age. Callers pass BaseModifyTime ?? BaseCreateTime
        /// as a defensive fallback for legacy rows without BaseModifyTime.
        /// </summary>
        /// <param name="startRunTime">RunHistory.StartRunTime (null = never started)</param>
        /// <param name="markedRunningAt">When the row last entered Running (BaseModifyTime; fallback BaseCreateTime)</param>
        /// <param name="now">Current time (passed in for testability)</param>
        /// <param name="timeoutSeconds">Type A inactivity threshold (default 600s = 10min)</param>
        /// <param name="enqueueThresholdSeconds">Type B threshold (default 120s = 2min)</param>
        /// <param name="lastStepTime">Latest runner heartbeat; when absent, StartRunTime is used.</param>
        /// <returns>
        ///   (shouldClean=true, isTypeB=false) — Type A: started + heartbeat timed out
        ///   (shouldClean=true, isTypeB=true)  — Type B: Running + never started beyond grace
        ///   (shouldClean=false, isTypeB=false) — not a zombie (still within thresholds)
        /// </returns>
        internal static (bool shouldClean, bool isTypeB) ClassifyZombieForCleanup(
            DateTime? startRunTime, DateTime? markedRunningAt, DateTime now,
            int timeoutSeconds, int enqueueThresholdSeconds, DateTime? lastStepTime = null)
        {
            // Type A: case started + no runner heartbeat for the inactivity timeout.
            // A Copilot-owned mobile case may legitimately stay within one step for
            // many minutes, so StartRunTime alone must not classify it as a zombie.
            var lastActivity = lastStepTime ?? startRunTime;
            if (startRunTime.HasValue
                && lastActivity.HasValue
                && lastActivity.Value < now.AddSeconds(-timeoutSeconds))
                return (true, false);

            // Type B: case never started + Running longer than the grace threshold
            // (defensive: require markedRunningAt.HasValue — rows without it are skipped)
            if (!startRunTime.HasValue
                && markedRunningAt.HasValue
                && markedRunningAt.Value < now.AddSeconds(-enqueueThresholdSeconds))
                return (true, true);

            return (false, false);
        }

        /// <summary>
        /// P1-PreFlight: infrastructure probing before ExecuteViaOrchestrator.
        /// Implementation moved to the shared PreFlightGate
        /// (YiSha.Business\AIMCPPlaywright\PreFlightGate.cs) so the DirectRun
        /// API path runs identical checks (spec: harness-phase-charter F1).
        /// </summary>

        /// <summary>
        /// 通过 OrchestratorEngine 执行测试用例 - 替代原来的 PreExec_BuildPayload + PreExec_SubmitWorkflow
        ///
        /// 原流程: 组装 InputDIC → 调 Dify streaming 工作流 → Dify 内部调 MCP → callback 回写结果
        /// 新流程: OrchestratorEngine 直接调 MCP + OpenAI → 结果直接写 DB
        ///
        /// 配置来源 (安全设计，Key 不明文写配置文件):
        ///   OpenAI BaseUrl + ApiKey → 从数据库 AIWorkFlowEntity 表取 (跟 Dify 工作流共用同一张表)
        ///     - AIRoute/AIWithLockedRoute: 用 context.WorkFlow (GenerateAndRunTestCase_MCPTool) 的 BaseUrl + ApiKey
        ///     - LockRoute: 用 RunLockedTestCase 工作流的 BaseUrl + ApiKey
        ///   MCP BaseUrl → 从 appsettings.json Orchestrator:MCP:BaseUrl 取 (数据库无此字段)
        ///
        /// Orchestrator 内部会:
        ///   1. 路由决策 (LockRoute / AIRoute / AIWithLockedRoute)
        ///   2. 变量替换 (统一替换 + 锁定脚本替换)
        ///   3. Phase1 标准化 (AIRoute) 或直接解析 (LockRoute)
        ///   4. Phase2 登录 (MCP login 工具，URL 自动路由)
        ///   5. Phase3 逐步骤执行
        ///   6. Phase4 关闭浏览器
        ///
        /// 安全降级:
        ///   如果 WorkFlow 配置缺失或 MCP:BaseUrl 未配置，自动回退到 Dify 工作流执行
        ///   如果 Orchestrator 执行过程中抛异常，也会回退到 Dify 工作流
        /// </summary>
        private async Task ExecuteViaOrchestrator(PreExecContext context, TestCaseRunHistoryEntity runHistory, bool runLockPreAcquired = false)
        {
            var orchestratorStart = DateTime.Now;

            try
            {
                /* --- OpenAI 配置 ---
                   BaseUrl: 从 appsettings.json Orchestrator:OpenAI:BaseUrl 取
                     注意: AIWorkFlowEntity.BaseUrl 是 Dify 工作流 URL (如 /v1/workflows/run)，
                           不是 OpenAI API 端点，不能直接用于 /chat/completions 调用
                   ApiKey: 仍从数据库 AIWorkFlowEntity 取 (安全设计，Key 不明文写配置文件)
                     context.WorkFlow 已在 PreExec_ResolveRoute 中赋值 */
                var workFlow = context.WorkFlow;
                var openAiBaseUrl = _configuration?["Orchestrator:OpenAI:BaseUrl"] ?? "";
                var openAiApiKey = _configuration?["Orchestrator:OpenAI:ApiKey"] ?? workFlow?.ApiKey;
                var apiType = _configuration?["Orchestrator:OpenAI:ApiType"] ?? "azure";
                var apiVersion = _configuration?["Orchestrator:OpenAI:ApiVersion"] ?? "2024-12-01-preview";
                var deploymentName = _configuration?["Orchestrator:OpenAI:DeploymentName"] ?? "gpt-4.1";

                if (string.IsNullOrEmpty(openAiBaseUrl) || string.IsNullOrEmpty(openAiApiKey))
                {
                    throw new InvalidOperationException(
                        "[ExecuteViaOrchestrator] OpenAI BaseUrl 或 ApiKey 未配置，无法执行。请在 appsettings.json 中配置 Orchestrator:OpenAI 节。");
                }

                /* MCP BaseUrl 从配置文件取 (数据库无此字段，MCP 是本地服务) */
                var mcpBaseUrl = _configuration?["Orchestrator:MCP:BaseUrl"] ?? "";

                /* 双 MCP Server 配置 (对应 appsettings.json Orchestrator:MCP 节) */
                var oneformaMcpEndpoint = _configuration?["Orchestrator:MCP:OneFormaMcpEndpoint"] ?? "";

                if (string.IsNullOrEmpty(mcpBaseUrl))
                {
                    throw new InvalidOperationException(
                        "[ExecuteViaOrchestrator] Orchestrator:MCP:BaseUrl 未配置，无法执行。请在 appsettings.json 中配置 Orchestrator:MCP 节。");
                }

                LogHelper.Info(
                    $"[ExecuteViaOrchestrator] TestCaseId={runHistory.TestCaseId}, " +
                    $"RunGuid={runHistory.RunGuid}, 开始 Orchestrator 执行 " +
                    $"(oneforma={oneformaMcpEndpoint ?? "(null)"})");

                /* P-Fix-StartRunTime: set StartRunTime at execution start for all run modes
                 * (standard/start/lock). The AutoJob's runHistory object is read from DB before
                 * OrchestratorEngine runs, so it carries StartRunTime=null (just enqueued).
                 * Without setting it here, the failure-path save below (line ~1177) overwrites
                 * the engine's StartRunTime with null, leaving DB with StartRunTime=null even
                 * though the case executed. Setting it on this object ensures subsequent saves
                 * preserve a valid StartRunTime.
                 *
                 * P-Fix-StartRunTimeEpoch0 (2026-08-31): the guard previously only covered
                 * StartRunTime==null. Rows freshly inserted by the enqueue path carry the
                 * EF-interceptor epoch sentinel 1970-01-01 (DbContextExtension.SetEntityDefaultValue
                 * fills null DateTime? on Insert), so HasValue==true and the guard was skipped.
                 * The stale epoch then flowed into the failure-path SaveForm below, overwriting
                 * the real StartRunTime the engine had already written (root cause of Finished
                 * rows with StartRunTime=1970-01-01 but a real EndRunTime). Epoch now counts
                 * as "not really started" and is replaced with the actual execution start. */
                if (!runHistory.StartRunTime.HasValue
                    || runHistory.StartRunTime == GlobalConstant.DefaultTime)
                {
                    runHistory.StartRunTime = DateTime.Now;
                    try
                    {
                        await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
                    }
                    catch (Exception startEx)
                    {
                        LogHelper.Warn($"[ExecuteViaOrchestrator] TestCaseId={runHistory.TestCaseId}, failed to persist StartRunTime: {startEx.Message}");
                    }
                }

                var webApiBaseUrl = _configuration?["Orchestrator:MCP:WebApiBaseUrl"] ?? "http://localhost:5001";

                /* Spec: unify-harness-update-flow-and-promote-intenthint Task 8 —
                 * IntentHintSource config removed. OrchestratorEngine hardcodes db
                 * mode (Spec Task 6 — IntentHintLoader always reads
                 * TestCaseEntity.IntentHints; legacy_llm/legacy_file removed). */
                using var engine = new OrchestratorEngine(
                    openAiBaseUrl, openAiApiKey, mcpBaseUrl,
                    oneformaMcpEndpoint: oneformaMcpEndpoint,
                    apiType: apiType,
                    apiVersion: apiVersion,
                    deploymentName: deploymentName,
                    webApiBaseUrl: webApiBaseUrl);

                /* 根据 runHistory 标志推断 runMode，保持与 ExecuteTestCaseDirect API 一致 */
                var autoJobRunMode = runHistory.IsLockQuery ? "lock"
                    : runHistory.IsRunFromStart ? "start"
                    : "standard";

                /* 注册 CancellationToken，支持 Force Stop 时真正取消后台任务
                 * 否则后台 Orchestrator 会继续跑、占用 HttpClient 线程等待 MCP 超时，
                 * 多次 Force Stop 后线程耗尽导致后端崩溃 */
                var runGuidForCancel = runHistory.RunGuid ?? "";
                var cancelToken = RunCancellationRegistry.Register(runGuidForCancel);

                OrchestratorEngineResult engineResult;
                try
                {
                    engineResult = await engine.ExecuteAsync(
                        runHistory.TestCaseId,
                        runHistory.SuiteId,
                        runHistory.EnvironmentId,
                        runMode: autoJobRunMode,
                        existingRunHistoryId: runHistory.Id ?? 0,
                        cancellationToken: cancelToken,
                        runLockPreAcquired: runLockPreAcquired);
                }
                finally
                {
                    RunCancellationRegistry.Release(runGuidForCancel);
                }

                /* P-Fix-RunGuidSync: sync RunGuid from engineResult to AutoJob's runHistory object.
                 *
                 * Root cause (evidence: TestCaseId=995011819024162816, 2026-07-22 09:20 run):
                 *   - OrchestratorEngine.ExecuteAsync L224 re-reads RunHistory from DB into a NEW object
                 *   - OrchestratorEngine L247 sets newRunGuid on its OWN object, L282 SaveForm writes it to DB
                 *   - But AutoJob's `runHistory` variable (passed in at L638) is still the OLD object
                 *     with the OLD RunGuid (read from DB before OrchestratorEngine ran)
                 *   - On failure path, L736 SaveForm(runHistory) overwrites DB with the OLD RunGuid
                 *   - Frontend polls API → RunHistory.RunGuid=old ≠ createTestCaseStandardRun's new RunGuid
                 *     → useRunMonitor.ts L349 isRunGuidMatch=false → L351 skip update → spinner forever
                 *
                 * Fix: sync RunGuid from engineResult (which carries OrchestratorEngine's new RunGuid)
                 * onto AutoJob's runHistory object before any SaveForm call below.
                 * This ensures L736 SaveForm writes the correct new RunGuid back to DB. */
                if (!string.IsNullOrEmpty(engineResult?.RunGuid))
                {
                    runHistory.RunGuid = engineResult.RunGuid;
                }

                if (engineResult.Success)
                {
                    LogHelper.Info(
                        $"[ExecuteViaOrchestrator] TestCaseId={runHistory.TestCaseId}, " +
                        $"RunGuid={engineResult.RunGuid}, 执行成功");
                }
                else
                {
                    LogHelper.Error(
                        $"[ExecuteViaOrchestrator] TestCaseId={runHistory.TestCaseId}, " +
                        $"执行失败: {engineResult.ErrorMessage}");

                    /* 标记 RunHistory 为失败 */
                    if (runHistory.RunResult != TestCaseRunResult.Cancelled)
                    {
                        runHistory.RunStatus = TestCaseRunStatus.Finished;
                        runHistory.RunResult = TestCaseRunResult.Failure;
                        // P-Fix-EndRunTimeNull: Sync EndRunTime on stale local object.
                        // Evidence: V9 batch 50 failed cases all have EndRunTime=NULL
                        // despite RunStatus=3 RunResult=2. Root cause: runHistory is
                        // the OLD object loaded before engine execution (see line 1543-
                        // 1556 comment). Engine's FinalizeRunStatus (OrchestratorResult-
                        // Service.cs L430) writes EndRunTime to a NEW object and saves
                        // to DB, but this SaveForm at L1581 overwrites DB with the stale
                        // object's EndRunTime=NULL. Symmetric with P-Fix-RunGuidSync at
                        // L1557-1560 (which syncs RunGuid the same way).
                        runHistory.EndRunTime = DateTime.Now;
                        // P-Fix-FailureCategoryNull: Sync FailureCategory on stale
                        // local object. Same root cause as EndRunTime — FinalizeRunStatus
                        // (OrchestratorResultService.cs L495) sets FailureCategory on
                        // a NEW DB object, but this SaveForm overwrites with the stale
                        // object's FailureCategory=NONE. V9 batch showed all 50 failed
                        // cases had FailureCategory=NONE despite PostResult being set.
                        runHistory.FailureCategory = FailureClassifier.ToDisplayString(
                            FailureClassifier.Classify(engineResult.ErrorMessage));
                    }
                    runHistory.PostResult = engineResult.ErrorMessage;
                    await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
                }

                // Trigger downstream: success → release downstream, failure → cascade block
                // Use RunResult as the source of truth (not engineResult.Success),
                // because FinalizeRunStatus may mark the case as Failure even when engineResult.Success=true
                // (e.g. login failed but orchestrator reported success based on step counts)
                // F3: Blocked is also a FAILED terminal state for the dependency chain —
                // a Blocked upstream produced no output variables, so its dependents must
                // be cascade-blocked, never released to NoStart.
                var upstreamSuccess = engineResult.Success
                    && runHistory.RunResult != TestCaseRunResult.Failure
                    && runHistory.RunResult != TestCaseRunResult.Blocked;
                var downstreamTiming = Stopwatch.StartNew();
                try
                {
                    // Re-read runHistory to get the latest RunResult set by FinalizeRunStatus
                    var rereadTiming = Stopwatch.StartNew();
                    var latestRunHistory = await testCaseRunHistoryEntityBLL.GetEntity(runHistory.Id ?? 0);
                    var actualRunResult = latestRunHistory?.Data?.RunResult ?? runHistory.RunResult;
                    // F3: Blocked counts as failure for the downstream decision (see comment above).
                    upstreamSuccess = engineResult.Success
                        && actualRunResult != TestCaseRunResult.Failure
                        && actualRunResult != TestCaseRunResult.Blocked;
                    LogHelper.Info(
                        $"[ClosedLoopTiming] runGuid={runHistory.RunGuid}, RunHistory re-read for downstream " +
                        $"in {rereadTiming.ElapsedMilliseconds}ms");

                    LogHelper.Info(
                        $"[DownstreamTrigger] TestCaseId={runHistory.TestCaseId}, " +
                        $"engineResult.Success={engineResult.Success}, RunResult={actualRunResult}, " +
                        $"upstreamSuccess={upstreamSuccess}");

                    await debugBll.SaveDebugInfoAsync(runHistory.SuiteId, new List<DebugInfoEntry> {
                        new DebugInfoEntry { TestCaseId = runHistory.TestCaseId, Category = "Dependency", Severity = upstreamSuccess ? (int)DebugInfoSeverity.Info : (int)DebugInfoSeverity.Error, Message = $"AutoJob: TestCaseId={runHistory.TestCaseId}, engineResult.Success={engineResult.Success}, RunResult={actualRunResult}, upstreamSuccess={upstreamSuccess}, TestName={runHistory.TestName}" }
                    }, runHistory.RunBatchGuid);

                    var releaseTiming = Stopwatch.StartNew();
                    await _downstreamTriggerService.OnUpstreamCompletedAsync(
                        runHistory.TestCaseId, runHistory.RunBatchGuid,
                        upstreamSuccess: upstreamSuccess,
                        upstreamCaseName: runHistory.TestName);
                    LogHelper.Info(
                        $"[ClosedLoopTiming] runGuid={runHistory.RunGuid}, downstream release/cascade " +
                        $"completed in {releaseTiming.ElapsedMilliseconds}ms; " +
                        $"downstream phase total={downstreamTiming.ElapsedMilliseconds}ms");
                }
                catch (Exception triggerEx)
                {
                    LogHelper.Error($"[DownstreamTrigger] Failed after TestCaseId={runHistory.TestCaseId}: {triggerEx.Message}");
                }

                // LoginMutex 释放：case 完成后释放同 LoginKey 的后继 case。
                // 注意：与 DownstreamTriggerService 不同，LoginMutex 不级联失败
                // （前序 session 已注销，后继可重新登录执行，无论前序成功失败都释放）
                // P-Fix-MutexGateAsymmetry (2026-09-22): release is now UNCONDITIONAL.
                // Previously gated on the GLOBAL FeatureConfig.LoginMutex.Enabled,
                // while ENQUEUE defers cases per the SUITE-level override
                // (Suite.EnableLoginMutex). With global=false + suite=true the
                // enqueue deferred cases to Deferred(LoginMutex) but the release
                // event never fired → cases stuck forever. Release must depend on
                // whether Deferred(LoginMutex) rows actually exist, not on current
                // config state (config may even flip mid-batch). With no chain
                // rows the service no-ops after two cheap queries.
                try
                    {
                        await _loginMutexTriggerService.OnCaseCompletedAsync(
                            runHistory.TestCaseId, runHistory.RunBatchGuid,
                            upstreamSuccess: upstreamSuccess);
                }
                catch (Exception mutexEx)
                {
                    LogHelper.Error($"[LoginMutexTrigger] Failed after TestCaseId={runHistory.TestCaseId}: {mutexEx.Message}");
                }

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "ExecuteViaOrchestrator", engineResult.Success ? "Success" : "Failed",
                        startTime: orchestratorStart, endTime: DateTime.Now,
                        errorMessage: engineResult.Success ? null : engineResult.ErrorMessage);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed: {traceEx.Message}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[ExecuteViaOrchestrator] TestCaseId={runHistory.TestCaseId}, " +
                    $"异常: {ex.Message}");

                if (runHistory.RunResult != TestCaseRunResult.Cancelled)
                {
                    runHistory.RunStatus = TestCaseRunStatus.Finished;
                    runHistory.RunResult = TestCaseRunResult.Failure;
                }
                runHistory.PostResult = $"Orchestrator 执行异常: {ex.Message}";
                await testCaseRunHistoryEntityBLL.SaveForm(runHistory);

                // Trigger downstream even on exception — upstream failed
                try
                {
                    await _downstreamTriggerService.OnUpstreamCompletedAsync(
                        runHistory.TestCaseId, runHistory.RunBatchGuid,
                        upstreamSuccess: false,
                        upstreamCaseName: runHistory.TestName);
                }
                catch (Exception triggerEx)
                {
                    LogHelper.Error($"[DownstreamTrigger] Failed after exception for TestCaseId={runHistory.TestCaseId}: {triggerEx.Message}");
                }

                // LoginMutex 释放：异常路径也要释放后继（前序已死，session 已释放）
                // P-Fix-MutexGateAsymmetry (2026-09-22): unconditional — see the
                // normal-path comment above for the global-vs-suite gate rationale.
                try
                    {
                        await _loginMutexTriggerService.OnCaseCompletedAsync(
                            runHistory.TestCaseId, runHistory.RunBatchGuid,
                            upstreamSuccess: false);
                }
                catch (Exception mutexEx)
                {
                    LogHelper.Error($"[LoginMutexTrigger] Failed after exception for TestCaseId={runHistory.TestCaseId}: {mutexEx.Message}");
                }
            }
        }

        private async Task PreExec_ResolveRoute(PreExecContext context, TData<List<AIWorkFlowEntity>> workFlowEntityList)
        {
            var runHistory = context.RunHistory;
            var routeStartTime = DateTime.Now;
            var route = new RouteDecision();
            TData<TestCaseEntity> testCaseEntity = null;

            try
            {
                if (runHistory.IsLockQuery)
                {
                    LogHelper.Info("进入lock脚本流程：testcaseId" + runHistory.Id.ToString());
                    LogHelper.Info($"Route resolved: testCaseId={runHistory.TestCaseId}, isLockQuery={runHistory.IsLockQuery}, routeType=LockRoute");

                    route.Type = RouteType.LockRoute;
                    context.WorkFlow = workFlowEntityList.Data
                        .Where(entity => entity.ProjectId == runHistory.ProjectId && entity.WorkFlowEnum == WorkFlowEnum.RunLockedTestCase)
                        .FirstOrDefault();
                }
                else
                {
                    LogHelper.Info("进入AI脚本流程");
                    LogHelper.Info($"Route resolved: testCaseId={runHistory.TestCaseId}, isLockQuery={runHistory.IsLockQuery}, routeType=AIRoute");

                    context.WorkFlow = workFlowEntityList.Data
                        .Where(entity => entity.ProjectId == runHistory.ProjectId && entity.WorkFlowEnum == WorkFlowEnum.GenerateAndRunTestCase_MCPTool)
                        .FirstOrDefault();

                    testCaseEntity = await testCaseBLL.GetEntity(runHistory.TestCaseId);
                    if (testCaseEntity.Data != null && testCaseEntity.Data.AutoStepLock)
                    {
                        var lockResult = await _lockStatusProvider.GetLockedStepsAsync(runHistory.TestCaseId, runHistory.SuiteId);
                        var lockedStepNos = lockResult.Data?
                            .Where(l => l.IsStepLock)
                            .Select(l => l.StepNo)
                            .ToHashSet() ?? new HashSet<int>();

                        if (lockedStepNos.Count > 0)
                        {
                            route.Type = RouteType.AIWithLockedRoute;
                            route.LockedStepNos = lockedStepNos;
                            LogHelper.Info($"AIWithLockedRoute: 测试用例 {runHistory.TestCaseId} 有 {lockedStepNos.Count} 个已锁定步骤");
                        }
                        else
                        {
                            route.Type = RouteType.AIRoute;
                        }
                    }
                    else
                    {
                        route.Type = RouteType.AIRoute;
                    }
                }

                context.Route = route;

                var lockSummary = route.Type == RouteType.LockRoute ? $"LOCKED (IsLockQuery): {route.LockedStepNos?.Count ?? 0} steps"
                    : route.Type == RouteType.AIWithLockedRoute ? $"AI+Lock (AutoStepLock): {route.LockedStepNos?.Count ?? 0} locked steps"
                    : "AI (No Lock)";
                LogHelper.Info($"[LockDecision] TestCaseId={runHistory.TestCaseId}, RouteType={route.Type}, LockedSteps={route.LockedStepNos?.Count ?? 0}, Summary={lockSummary}");

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_LockDecision", "Success",
                        startTime: routeStartTime, endTime: DateTime.Now,
                        inputSnapshot: JsonConvert.SerializeObject(new
                        {
                            isLockQuery = runHistory.IsLockQuery,
                            autoStepLock = testCaseEntity?.Data?.AutoStepLock ?? false,
                            summary = lockSummary
                        }),
                        outputSnapshot: JsonConvert.SerializeObject(new { routeType = route.Type.ToString(), lockedStepNos = route.LockedStepNos, lockedStepCount = route.LockedStepNos?.Count ?? 0 }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_LockDecision: {traceEx.Message}");
                }

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_ResolveRoute", "Success",
                        startTime: routeStartTime, endTime: DateTime.Now,
                        outputSnapshot: JsonConvert.SerializeObject(new { routeType = route.Type.ToString(), lockedStepNos = route.LockedStepNos }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_ResolveRoute: {traceEx.Message}");
                }
            }
            catch (Exception ex)
            {
                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_ResolveRoute", "Failed",
                        startTime: routeStartTime, endTime: DateTime.Now,
                        errorMessage: ex.Message);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_ResolveRoute: {traceEx.Message}");
                }
                throw;
            }
        }

        private async Task<bool> PreExec_StandardizeSteps(PreExecContext context, TData<List<AIWorkFlowEntity>> workFlowEntityList)
        {
            var runHistory = context.RunHistory;
            var standardizeStartTime = DateTime.Now;
            string responseStr = null;

            string backupTestStepComplete = null;

#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
            if (context.NeedsReStandardization && !runHistory.IsLockQuery && !string.IsNullOrEmpty(runHistory.TestStepComplete))
            {
                backupTestStepComplete = runHistory.TestStepComplete;
                runHistory.TestStepComplete = string.Empty;
#pragma warning restore CS0618
                LogHelper.Info($"[PreExec_StandardizeSteps] RunFromStart detected for testCaseId={runHistory.TestCaseId}, backing up TestStepComplete (length={backupTestStepComplete.Length})");
            }

#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
            if (!string.IsNullOrEmpty(runHistory.TestStepComplete))
#pragma warning restore CS0618
            {
                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_StandardizeSteps", "Skipped",
                        startTime: standardizeStartTime, endTime: DateTime.Now,
                        inputSnapshot: JsonConvert.SerializeObject(new { reason = "TestStepComplete already existed" }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_StandardizeSteps: {traceEx.Message}");
                }
                return true;
            }

            AIWorkFlowEntity standardWorkFlowEntity = workFlowEntityList.Data
                .Where(entity => entity.ProjectId == runHistory.ProjectId && entity.WorkFlowEnum == WorkFlowEnum.StandardTestCase)
                .FirstOrDefault();

            // 方案A: standardWorkFlowEntity 为 null 时跳过 Dify 标准化，让后续 OrchestratorEngine.StandardizeViaOpenAiAsync 处理
            if (standardWorkFlowEntity == null)
            {
                LogHelper.Info($"[PreExec_StandardizeSteps] No StandardTestCase workflow configured for projectId={runHistory.ProjectId}, skipping Dify standardization. Will be handled by OrchestratorEngine.");
                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_StandardizeSteps", "Skipped",
                        startTime: standardizeStartTime, endTime: DateTime.Now,
                        inputSnapshot: JsonConvert.SerializeObject(new { reason = "StandardTestCase workflow not configured, deferred to OrchestratorEngine" }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_StandardizeSteps: {traceEx.Message}");
                }
                return true;
            }

            DifyWorkFlowHelper standardWorkFlowHelper = new DifyWorkFlowHelper(standardWorkFlowEntity.BaseUrl, standardWorkFlowEntity.ApiKey);
            Dictionary<string, string> standardinputDIC = new()
            {
                { "module", runHistory.Module },
                { "testCase", runHistory.TestName },
                { "testSteps", runHistory.TestCaseDetail },
                { "expectResult", runHistory.ExpectedResult },
                { "precondition", runHistory.Preconditions },
                { "environmentName", context.Environment.EnvironmentName.ToLower() },
                { "roleId", context.AgentSecret.RoleId.ToLower() }
            };

            // P3.3-LLMTimeout: 为 LLM 标准化设置 60s 超时，超时后降级到原始步骤描述。
            // 设计要点：
            //   1. 旧实现 CallWorkFlowWithNoTimeLimit 依赖 _sharedClient.Timeout=InfiniteTimeSpan，
            //      Dify 卡住时整个并发槽位被占用，依赖后端僵尸清理（5min）才回收
            //   2. 新实现 CallWorkFlowWithTimeout 使用 CancellationTokenSource 60s 超时
            //   3. 超时降级：使用 backupTestStepComplete（RunFromStart 场景）或 TestStepComplete（已存在场景），
            //      若两者都空则用 TestStepComplete 兜底（原始步骤描述）
            //   4. 超时不阻塞执行，依赖后端僵尸清理机制回收槽位
            int llmTimeoutSeconds = 60;  // 默认 60s，可通过环境变量覆盖
            if (int.TryParse(Environment.GetEnvironmentVariable("LLM_STANDARDIZE_TIMEOUT_SEC"), out var envTimeout) && envTimeout > 0)
            {
                llmTimeoutSeconds = envTimeout;
            }

            var standardpostResult = await standardWorkFlowHelper.CallWorkFlowWithTimeout(new DefyTestCaseWorkFlowRequest()
            {
                response_mode = "blocking",
                user = context.AgentSecret.AccountName,
                inputs = standardinputDIC
            }, timeoutSeconds: llmTimeoutSeconds);

            responseStr = standardpostResult.ResponseStr;

            // P3.3-LLMTimeout: 超时降级处理 — 使用原始步骤描述继续执行，不阻塞队列
            if (standardpostResult.Status == "Timeout")
            {
                LogHelper.Error($"[PreExec_StandardizeSteps] LLM 标准化超时 ({llmTimeoutSeconds}s)，降级到原始步骤描述。testCaseId={runHistory.TestCaseId}");

                // 降级策略：优先使用 backupTestStepComplete，其次用原始 TestCaseDetail
                string degradedSteps = backupTestStepComplete;
                if (string.IsNullOrEmpty(degradedSteps))
                {
                    // 无 backup 时，用原始 TestCaseDetail 构造最小步骤（保证执行不阻塞）
                    degradedSteps = SecurityHelper.Base64Encoded(runHistory.TestCaseDetail ?? "");
                    LogHelper.Info($"[PreExec_StandardizeSteps] 无 backup 可用，使用原始 TestCaseDetail 作为降级步骤。testCaseId={runHistory.TestCaseId}");
                }
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                runHistory.TestStepComplete = degradedSteps;
#pragma warning restore CS0618
                await testCaseRunHistoryEntityBLL.SaveForm(runHistory);

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_StandardizeSteps", "Degraded",
                        startTime: standardizeStartTime, endTime: DateTime.Now,
                        errorMessage: $"LLM standardization timed out after {llmTimeoutSeconds}s, degraded to original steps");
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_StandardizeSteps (degraded): {traceEx.Message}");
                }
                return true;
            }

            if (standardpostResult.Status.ToLower() == "ok" && standardpostResult.ResponseStr.Contains("outputs"))
            {
                JObject jsonObject = JObject.Parse(standardpostResult.ResponseStr);
                JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                var rawOutput = outputToken?.ToString();

                if (!string.IsNullOrEmpty(rawOutput))
                {
                    // Plan-A: Preserve record_intenthint + recorded_locator + container_anchor
                    // that Dify LLM drops during standardization. The backup holds the
                    // recorder-captured fields (immutable); Dify output is missing them.
                    // Without this, FastPath and LLM routing lose access to recorded selectors.
                    // Plan-A-Fallback: when backup itself was stripped (e.g., second Run From Start),
                    // fall back to TestCaseEntity.TestStepComplete (original saved version,
                    // never LLM-polluted) to recover record_intenthint.
                    if (!string.IsNullOrEmpty(backupTestStepComplete))
                    {
                        try
                        {
                            string decodedBackup = SecurityHelper.IsBase64String(backupTestStepComplete)
                                ? SecurityHelper.Base64Decoded(backupTestStepComplete)
                                : backupTestStepComplete;
                            string decodedOutput = SecurityHelper.IsBase64String(rawOutput)
                                ? SecurityHelper.Base64Decoded(rawOutput)
                                : rawOutput;

                            /* Plan-A-Fallback: fetch TestCaseEntity.TestStepComplete as
                             * authoritative source for record_intenthint recovery. */
                            string decodedFallback = null;
                            try
                            {
                                var tcEntity = await testCaseBLL.GetEntity(runHistory.TestCaseId);
                                if (tcEntity?.Data != null && !string.IsNullOrEmpty(tcEntity.Data.TestStepComplete))
                                {
                                    var tscRaw = tcEntity.Data.TestStepComplete;
                                    decodedFallback = SecurityHelper.IsBase64String(tscRaw)
                                        ? SecurityHelper.Base64Decoded(tscRaw)
                                        : tscRaw;
                                }
                            }
                            catch (Exception tcEx)
                            {
                                LogHelper.Warn($"[PreExec_StandardizeSteps] Failed to fetch TestCaseEntity for fallback: {tcEx.Message}");
                            }

                            string mergedJson = OrchestratorEngine.PreserveRecorderFieldsThroughStandardization(
                                decodedBackup, decodedOutput, decodedFallback);
                            if (!string.IsNullOrEmpty(mergedJson) && mergedJson != decodedOutput)
                            {
                                rawOutput = SecurityHelper.Base64Encoded(mergedJson);
                                LogHelper.Info($"[PreExec_StandardizeSteps] PreserveRecorderFields: restored recorder fields from backup/fallback (testCaseId={runHistory.TestCaseId})");
                            }
                        }
                        catch (Exception preserveEx)
                        {
                            LogHelper.Warn($"[PreExec_StandardizeSteps] PreserveRecorderFields failed (non-fatal): {preserveEx.Message}");
                        }
                    }

#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                    if (SecurityHelper.IsBase64String(rawOutput))
                    {
                        runHistory.TestStepComplete = rawOutput;
                    }
                    else
                    {
                        runHistory.TestStepComplete = SecurityHelper.Base64Encoded(rawOutput);
                    }
                }

                LogHelper.Info($"[C-2] [PreExec_StandardizeSteps] testCaseId={runHistory.TestCaseId}, isBase64={SecurityHelper.IsBase64String(runHistory.TestStepComplete ?? "")}, contentLength={(runHistory.TestStepComplete ?? "").Length}");
#pragma warning restore CS0618

                await testCaseRunHistoryEntityBLL.SaveForm(runHistory);

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_StandardizeSteps", "Success",
                        startTime: standardizeStartTime, endTime: DateTime.Now);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_StandardizeSteps: {traceEx.Message}");
                }
                return true;
            }
            else
            {
                LogHelper.Error("标准化测试步骤失败：" + standardpostResult.ResponseStr);

                if (!string.IsNullOrEmpty(backupTestStepComplete))
                {
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                    runHistory.TestStepComplete = backupTestStepComplete;
#pragma warning restore CS0618
                    await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
                    LogHelper.Info($"[PreExec_StandardizeSteps] Restored backup TestStepComplete for testCaseId={runHistory.TestCaseId} after standardization failure");
                }
                else
                {
                    LogHelper.Error($"[PreExec_StandardizeSteps] Empty backup guard triggered: backup was empty for testCaseId={runHistory.TestCaseId}, cannot recover");
                }

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_StandardizeSteps", "Failed",
                        startTime: standardizeStartTime, endTime: DateTime.Now,
                        errorMessage: standardpostResult.ResponseStr);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_StandardizeSteps: {traceEx.Message}");
                }

                var capturedSuiteId = runHistory.SuiteId;
                var capturedRunGuid = runHistory.RunGuid;
                _ = Task.Run(async () =>
                {
                    try
                    {
                        var debugBll = new DebugInfoBLL();
                        await debugBll.SaveDebugInfoAsync(capturedSuiteId, new List<DebugInfoEntry>
                        {
                            DebugInfoCollector.ExecutionFailed(
                                "Standardization failed",
                                runHistory.TestCaseId, runHistory.TestName ?? "",
                                null, null, responseStr ?? "No response",
                                "Check if the test case description is clear and unambiguous")
                        }, capturedRunGuid);
                    }
                    catch (Exception exDebug)
                    {
                        LogHelper.Error($"DebugInfo save failed for PreExec_StandardizeSteps: {exDebug.Message}");
                    }
                });

                return false;
            }
        }

        private async Task PreExec_ReplaceVariables(PreExecContext context)
        {
            var runHistory = context.RunHistory;
            var replaceStartTime = DateTime.Now;

            if (context.Route.Type == RouteType.LockRoute)
            {
                await LockVarReplaceService.ReplaceVariablesInLockScriptsAsync(runHistory.TestCaseId, runHistory.SuiteId, runHistory.RunGuid, runHistory.RunBatchGuid);

                var validation = await LockVarReplaceService.ValidateReplacedVariablesAsync(runHistory.TestCaseId, runHistory.SuiteId);
                if (!validation.IsSuccess)
                {
                    LogHelper.Warn($"[PreExec] Lock script validation failed (continuing with Orchestrator): TestCaseId={runHistory.TestCaseId}, {validation.Message}");

                    try
                    {
                        await _executionTraceBLL.WriteTraceAsync(
                            runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                            "PreExec_ReplaceVariables_LockValidationWarning",
                            "Warning",
                            startTime: replaceStartTime, endTime: DateTime.Now,
                            errorMessage: validation.Message,
                            inputSnapshot: JsonConvert.SerializeObject(new { routeType = "LockRoute", validationFailed = true, note = "Continuing with Orchestrator execution" }));
                    }
                    catch (Exception traceEx)
                    {
                        LogHelper.Error($"ExecutionTrace write failed: {traceEx.Message}");
                    }
                    /* Don't abort - OrchestratorEngine handles variable resolution internally.
                       Previously this returned early and marked the case as Failed,
                       but Orchestrator (like ExecuteTestCaseDirect API) resolves variables on its own. */
                }

#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                context.TestStepComplete = runHistory.TestStepComplete ?? string.Empty;
#pragma warning restore CS0618
                var useLockTwoPhase = !string.IsNullOrEmpty(runHistory.RunGuid);
                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        useLockTwoPhase ? "PreExec_ReplaceVariables_LockTwoPhase" : "PreExec_ReplaceVariables_LockOriginal",
                        "Success",
                        startTime: replaceStartTime, endTime: DateTime.Now,
                        inputSnapshot: JsonConvert.SerializeObject(new { routeType = "LockRoute", twoPhase = useLockTwoPhase }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_ReplaceVariables: {traceEx.Message}");
                }
                return;
            }

            if (context.Route.Type == RouteType.AIWithLockedRoute)
            {
                await LockVarReplaceService.ReplaceVariablesInLockScriptsAsync(runHistory.TestCaseId, runHistory.SuiteId, runHistory.RunGuid, runHistory.RunBatchGuid);
            }

            TestCaseVariableService testCaseVariableService = new TestCaseVariableService();
            var variables = await testCaseVariableService.GetByTestCaseId(runHistory.TestCaseId, runHistory.SuiteId);

            if (variables == null || string.IsNullOrEmpty(runHistory.RunGuid))
            {
                return;
            }

            {
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                string testStepComplete = runHistory.TestStepComplete ?? string.Empty;
#pragma warning restore CS0618

                bool isBase64 = SecurityHelper.IsBase64String(testStepComplete);
                string decoded = isBase64 ? SecurityHelper.Base64Decoded(testStepComplete) : testStepComplete;

                LogHelper.Info($"[PreExec] Before UnifiedReplace: isBase64={isBase64}, decodedLength={decoded?.Length ?? 0}, TestCaseId={runHistory.TestCaseId}");

                var unifiedReplacer = new UnifiedExecutionVariableReplacer();
                string replaced = unifiedReplacer.ReplaceAll(decoded, variables.ToList(), runHistory.RunBatchGuid);

                testStepComplete = isBase64 ? SecurityHelper.Base64Encoded(replaced) : replaced;

                LogHelper.Info($"[PreExec] UnifiedExecutionVariableReplacer completed, TestCaseId={runHistory.TestCaseId}");

                context.TestStepComplete = testStepComplete;

                if (context.Route.Type == RouteType.AIWithLockedRoute && !string.IsNullOrEmpty(context.TestStepComplete))
                {
                    context.TestStepComplete = await PopulateLockedStepScriptsAsync(context.TestStepComplete, runHistory.TestCaseId, runHistory.SuiteId);
                }

                LogHelper.Info($"[PreExec] 使用 UnifiedExecutionVariableReplacer 完成变量替换, TestCaseId={runHistory.TestCaseId}, VariableCount={variables.Count}");

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_UnifiedReplaceVariables", "Success",
                        startTime: replaceStartTime, endTime: DateTime.Now,
                        inputSnapshot: JsonConvert.SerializeObject(new { resolvedCount = variables.Count, source = "UnifiedExecutionVariableReplacer" }));
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_ReplaceVariables: {traceEx.Message}");
                }
                return;
            }
        }

        private async Task PreExec_BuildPayload(PreExecContext context, string screenNameStr)
        {
            var runHistory = context.RunHistory;
            var buildStartTime = DateTime.Now;

            // AgentAccountId 已在获取 AgentAccountSecret 后立即设置并保存，此处无需重复设置

            if (string.IsNullOrEmpty(runHistory.TestStepCompleteParameter))
            {
                try
                {
                    var tcEntity = await testCaseBLL.GetEntity(runHistory.TestCaseId);
                    if (tcEntity.Data != null && !string.IsNullOrEmpty(tcEntity.Data.TestStepCompleteParameter))
                    {
                        runHistory.TestStepCompleteParameter = tcEntity.Data.TestStepCompleteParameter;
                        LogHelper.Info($"[PreExec_BuildPayload] TestStepCompleteParameter fallback loaded from TestCaseEntity for TestCaseId={runHistory.TestCaseId}");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"[PreExec_BuildPayload] Failed to load TestStepCompleteParameter fallback for TestCaseId={runHistory.TestCaseId}: {ex.Message}");
                }
            }

            var userCredentials = new
            {
                url = context.Environment.TargetServerURL,
                name = context.AgentSecret.AccountName,
                password = context.AgentSecret.Secret,
                extensionSecret = context.AgentSecret.ExtensionSecret,
                environmentId = runHistory.EnvironmentId.ToString()
            };

            Dictionary<string, string> inputDIC = new Dictionary<string, string>
            {
                { "runGuid", runHistory.RunGuid },
                { "module", SanitizeText(runHistory.Module) },
                { "testCase", SanitizeText(runHistory.TestName) },
                { "userCredentials", SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(userCredentials)) },
                { "isMonitor", "1" },
                { "testStepComplete", context.TestStepComplete },
                { "environmentId", runHistory.EnvironmentId.ToString() },
                { "testCaseId", runHistory.TestCaseId.ToString() },
                { "screenName", screenNameStr },
                { "projectId", runHistory.ProjectId.ToString() }
            };

            var failureContext = await _failureContextService.GetFailureContextAsync(runHistory.TestCaseId, runHistory.SuiteId);
            if (failureContext.HasFailureContext)
            {
                inputDIC["previousFailureSummary"] = failureContext.PreviousFailureSummary;
                inputDIC["previousFailurePhase"] = failureContext.PreviousFailurePhase;
                inputDIC["previousFailureDetails"] = failureContext.PreviousFailureDetails;
                inputDIC["previousFailedSteps"] = failureContext.PreviousFailedSteps.Any()
                    ? SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(failureContext.PreviousFailedSteps))
                    : string.Empty;
                LogHelper.Info($"[PreExec_BuildPayload] Failure context added for testCaseId={runHistory.TestCaseId}, previousRunGuid={failureContext.PreviousRunGuid}");
            }

            context.InputDIC = inputDIC;
            LogHelper.Info($"[PreExec_BuildPayload] screenNameStr: {screenNameStr}, InputDIC.screenName: {context.InputDIC["screenName"].ToString()}");

            try
            {
                var payloadSummary = new Dictionary<string, string>
                {
                    { "module", SanitizeText(runHistory.Module) },
                    { "testCase", SanitizeText(runHistory.TestName) },
                    { "screenName", screenNameStr },
                    { "environmentId", runHistory.EnvironmentId.ToString() },
                    { "projectId", runHistory.ProjectId.ToString() },
                    { "hasStepComplete", string.IsNullOrEmpty(context.TestStepComplete) ? "false" : "true" },
                    { "hasParameterComments", string.IsNullOrEmpty(runHistory.TestStepCompleteParameter) ? "false" : "true" },
                    { "hasFailureContext", failureContext.HasFailureContext ? "true" : "false" },
                    { "workflowUrl", context.WorkFlow?.BaseUrl ?? "N/A" }
                };
                await _executionTraceBLL.WriteTraceAsync(
                    runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                    "PreExec_BuildPayload", "Success",
                    startTime: buildStartTime, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(payloadSummary));
            }
            catch (Exception traceEx)
            {
                LogHelper.Error($"[PreExec_BuildPayload] ExecutionTrace write failed: {traceEx.Message}");
            }
        }

        private async Task PreExec_SubmitWorkflow(PreExecContext context, ScreenNameEnum screenName)
        {
            var runHistory = context.RunHistory;
            var submitStartTime = DateTime.Now;

            runHistory.RunStatus = TestCaseRunStatus.Running;
            runHistory.StartRunTime = DateTime.Now;
            if (runHistory.Priority == 1000)
            {
                runHistory.Priority = 1;
            }
            await testCaseRunHistoryEntityBLL.SaveForm(runHistory);
            // CurrentRunning save is best-effort: if it fails (e.g. DB timeout), the case
            // can still be executed by ExecuteViaOrchestrator (fire-and-forget Task.Run below
            // in PostTestCaseToAI does not depend on CurrentRunning). Without this try-catch,
            // a CurrentRunning save failure would propagate to the outer catch block and mark
            // the case as "PreExec error: internal error occurred" — even though StartRunTime
            // was already saved (so the case looks "started" but gets labelled as a PreExec
            // failure). Evidence: 17/28 cases in 2026-08-03 batch run had this exact pattern.
            try
            {
            await testCaseCurrentRunningBLL.SaveForm(
                new TestCaseCurrentRunningEntity()
                {
                    TestCaseId = runHistory.TestCaseId,
                    EnvironmentId = runHistory.EnvironmentId,
                    RunGuid = runHistory.RunGuid,
                    ScreenName = screenName,
                    ProjectId = runHistory.ProjectId,
                    SuiteId = runHistory.SuiteId
                });
            }
            catch (Exception crEx)
            {
                LogHelper.Error($"[PreExec_SubmitWorkflow] CurrentRunning save failed for TestCaseId={runHistory.TestCaseId} (case will still execute via fire-and-forget): {crEx.Message}", crEx);
            }

            LogHelper.Info($"[PreExec_SubmitWorkflow] Marked Running for TestCaseId={runHistory.TestCaseId}, RunHistoryId={runHistory.Id}");

            var unknownKeys = context.InputDIC.Keys
                .Where(k => !DifyWorkflowInputKeys.AllKeys.Contains(k))
                .ToList();
            if (unknownKeys.Any())
            {
                LogHelper.Warn($"[PreExec_SubmitWorkflow] Unknown input keys not declared in DifyWorkflowInputKeys: {string.Join(", ", unknownKeys)}. These keys may be silently discarded by Dify if not declared in the Workflow Start Node.");
            }

            DifyWorkFlowHelper difyWorkFlowHelper = new DifyWorkFlowHelper(context.WorkFlow.BaseUrl, context.WorkFlow.ApiKey);
            var difyTimeout = context.Route.Type == RouteType.LockRoute ? 900
                : context.Route.Type == RouteType.AIRoute ? 1200
                : 1500;
            LogHelper.Info($"[PreExec_SubmitWorkflow] RouteType={context.Route.Type}, DifyTimeout={difyTimeout}s");
            var postResult = await difyWorkFlowHelper.CallWorkFlow(new DefyTestCaseWorkFlowRequest()
            {
                response_mode = "streaming",
                user = context.WorkFlow.Name,
                inputs = context.InputDIC
            }, difyTimeout);

            runHistory.PostResult = postResult.ResponseStr;
            if (postResult.Status.ToLower() != "ok")
            {
                if (runHistory.RunResult != TestCaseRunResult.Cancelled)
                {
                    runHistory.RunStatus = TestCaseRunStatus.Finished;
                    runHistory.RunResult = TestCaseRunResult.Failure;
                }
                await testCaseRunHistoryEntityBLL.SaveForm(runHistory);

                try
                {
                    await testCaseCurrentRunningBLL.DeleteByTestCaseId(runHistory.TestCaseId, runHistory.EnvironmentId.ToString());
                    LogHelper.Info($"[PreExec_SubmitWorkflow] Dify submission failed, deleted CurrentRunning for TestCaseId={runHistory.TestCaseId}");
                }
                catch (Exception crEx)
                {
                    LogHelper.Warn($"[PreExec_SubmitWorkflow] Failed to delete CurrentRunning after Dify submission failure: {crEx.Message}");
                }

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_SubmitWorkflow", "Failed",
                        startTime: submitStartTime, endTime: DateTime.Now,
                        errorMessage: postResult.ResponseStr);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_SubmitWorkflow: {traceEx.Message}");
                }

                var capturedSuiteId = runHistory.SuiteId;
                var capturedRunGuid = runHistory.RunGuid;
                _ = Task.Run(async () =>
                {
                    try
                    {
                        var debugBll = new DebugInfoBLL();
                        await debugBll.SaveDebugInfoAsync(capturedSuiteId, new List<DebugInfoEntry>
                        {
                            DebugInfoCollector.ExecutionFailed(
                                "Dify workflow submission failed",
                                runHistory.TestCaseId, runHistory.TestName ?? "",
                                null, null, postResult.ResponseStr,
                                "Check if the Dify workflow is configured correctly and the API key is valid")
                        }, capturedRunGuid);
                    }
                    catch (Exception exDebug)
                    {
                        LogHelper.Error($"DebugInfo save failed for PreExec_SubmitWorkflow: {exDebug.Message}");
                    }
                });

                // P-Fix-F3FailFast (spec: harness-all-stage-architect-fde-review):
                // Dify submission failure finalized this case pre-execution — cascade-block
                // its Deferred dependents immediately instead of the 60min timeout kill.
                try
                {
                    await _downstreamTriggerService.OnUpstreamFailedAsync(
                        runHistory.TestCaseId,
                        runHistory.RunBatchGuid,
                        runHistory.TestName,
                        runHistory.PostResult);
                }
                catch (Exception cascadeEx)
                {
                    LogHelper.Error($"[DownstreamTrigger] Dify-failure cascade failed for TestCaseId={runHistory.TestCaseId}: {cascadeEx.Message}");
                }
            }
            else
            {
                await testCaseRunHistoryEntityBLL.SaveForm(runHistory);

                try
                {
                    await _executionTraceBLL.WriteTraceAsync(
                        runHistory.RunGuid, runHistory.SuiteId, runHistory.TestCaseId,
                        "PreExec_SubmitWorkflow", "Success",
                        startTime: submitStartTime, endTime: DateTime.Now);
                }
                catch (Exception traceEx)
                {
                    LogHelper.Error($"ExecutionTrace write failed for PreExec_SubmitWorkflow: {traceEx.Message}");
                }
            }
        }

        #endregion

        private string SanitizeText(string text)
        {
            return string.IsNullOrEmpty(text)
                ? string.Empty
                : Regex.Replace(text, "[\"\\\\]", "");
        }

        private static List<string> ExtractVariableNamesFromText(string text, Regex variableRegex)
        {
            var result = new List<string>();
            var matches = variableRegex.Matches(text);
            foreach (Match match in matches)
            {
                if (match.Groups.Count > 1)
                {
                    var varName = match.Groups[1].Value.Trim();
                    if (!string.IsNullOrEmpty(varName))
                    {
                        result.Add(varName);
                    }
                }
            }
            return result;
        }

        private string RestoreHostPlaceholder(string base64Script, string actualHostUrl)
        {
            if (string.IsNullOrEmpty(base64Script) || string.IsNullOrEmpty(actualHostUrl))
            {
                return base64Script;
            }

            try
            {
                var decoded = SecurityHelper.Base64Decoded(base64Script);
                decoded = decoded.Replace("{{host}}", actualHostUrl);
                return SecurityHelper.Base64Encoded(decoded);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"RestoreHostPlaceholder 失败: {ex.Message}", ex);
                return base64Script;
            }
        }

        private int GetScreenContainerCount(ProjectEntity project, ScreenNameEnum screenName)
        {
            // Container fields removed — return default counts (NonContainer mode is now the only mode)
            if (screenName == ScreenNameEnum.Single)
            {
                return DefaultSigleRunCount;
            }
            else if (screenName == ScreenNameEnum.Batch)
            {
                // P-Fix-BatchContainerMismatch: AutoJob must respect project.BatchRunContainers
                // (same field TestCaseController.GetProjectMaxConcurrentAsync uses for DirectRun).
                // Previously returned hardcoded DefaultBatchRunCount=2, ignoring project config,
                // causing AutoJob to underutilize concurrency (2 vs 5) and block scheduling.
                int projectLimit = project?.BatchRunContainers ?? 0;
                return projectLimit > 0 ? projectLimit : DefaultBatchRunCount;
            }
            return 0;
        }

        private async Task<string> PopulateLockedStepScriptsAsync(string testStepComplete, long testCaseId, long suiteId)
        {
            try
            {
                var lockResult = await _lockStatusProvider.GetLockedStepsAsync(testCaseId, suiteId);
                if (lockResult.Data == null || !lockResult.Data.Any())
                {
                    LogHelper.Warn($"[PopulateLockedStepScripts] No locked steps found for TestCaseId={testCaseId}");
                    return testStepComplete;
                }

                var lockedStepScripts = new Dictionary<int, string>();
                foreach (var lockEntity in lockResult.Data.Where(l => l.IsStepLock && !string.IsNullOrEmpty(l.TestScript)))
                {
                    var normalizedScript = lockEntity.TestScript;
                    if (!SecurityHelper.IsBase64String(normalizedScript))
                    {
                        LogHelper.Warn($"[PopulateLockedStepScripts] StepNo={lockEntity.StepNo}: TestScript is plaintext, encoding to Base64");
                        normalizedScript = SecurityHelper.Base64Encoded(normalizedScript);
                    }
                    lockedStepScripts[lockEntity.StepNo] = normalizedScript;
                }

                if (!lockedStepScripts.Any())
                {
                    LogHelper.Info($"[PopulateLockedStepScripts] No locked steps with TestScript for TestCaseId={testCaseId}");
                    return testStepComplete;
                }

                bool isBase64 = SecurityHelper.IsBase64String(testStepComplete);
                string json = isBase64 ? SecurityHelper.Base64Decoded(testStepComplete) : testStepComplete;

                var stepObj = JObject.Parse(json);
                var steps = stepObj["steps"] as JArray;
                if (steps == null)
                {
                    LogHelper.Warn($"[PopulateLockedStepScripts] No 'steps' array found in testStepComplete for TestCaseId={testCaseId}");
                    return testStepComplete;
                }

                int populatedCount = 0;
                foreach (var step in steps)
                {
                    int stepNo = step["step_no"]?.Value<int>() ?? 0;
                    if (stepNo > 0 && lockedStepScripts.TryGetValue(stepNo, out string lockedScript))
                    {
                        step["lockedStepScript"] = lockedScript;
                        populatedCount++;
                        LogHelper.Info($"[PopulateLockedStepScripts] Set lockedStepScript for step_no={stepNo}, TestCaseId={testCaseId}, scriptLength={lockedScript.Length}");
                    }
                }

                if (populatedCount > 0)
                {
                    string modifiedJson = stepObj.ToString(Formatting.None);
                    string result = isBase64 ? SecurityHelper.Base64Encoded(modifiedJson) : modifiedJson;
                    LogHelper.Info($"[PopulateLockedStepScripts] Populated {populatedCount} locked step scripts for TestCaseId={testCaseId}");
                    return result;
                }

                LogHelper.Info($"[PopulateLockedStepScripts] No matching steps found for locked scripts, TestCaseId={testCaseId}");
                return testStepComplete;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[PopulateLockedStepScripts] Failed for TestCaseId={testCaseId}: {ex.Message}", ex);
                return testStepComplete;
            }
        }

        /* P8-Fix-DoubleRun: Pure decision helper extracted for unit testing.
         *
         * Given the TestCaseCurrentRunningEntity list returned by the second
         * alreadyRunning check, decide whether AutoJob should skip
         * ExecuteViaOrchestrator (because DirectRun has already picked up the case).
         *
         * Returns (shouldSkip: true, runGuid) when DirectRun has already started;
         * returns (shouldSkip: false, null) when AutoJob should proceed.
         *
         * Rationale for extraction: PostTestCaseToAIAgentJob uses field-injected BLLs
         * (not DI), so the second-check logic cannot be tested via mock injection.
         * Extracting the decision as a pure function allows full edge-case coverage
         * (null list, empty list, single record, multiple records) without DB/IO. */
        internal static (bool shouldSkip, string runGuid) ShouldSkipExecuteViaOrchestrator(
            System.Collections.Generic.IReadOnlyList<TestCaseCurrentRunningEntity> secondCheckData)
        {
            if (secondCheckData == null || secondCheckData.Count == 0)
            {
                return (false, null);
            }
            /* DirectRun has already written a CurrentRunning record for this TestCaseId.
             * Take the first record's RunGuid for diagnostic logging. */
            var firstRunGuid = secondCheckData[0]?.RunGuid;
            return (true, firstRunGuid);
        }

    }
}
