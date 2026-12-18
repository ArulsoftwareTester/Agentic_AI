using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// P6.1 (autojob-and-queue-redesign/spec.md v1.1.2):
    /// Admin Reset-Running service — the SINGLE authorized entry point that
    /// may set EnqueueTestCaseRequest.ResetActiveRun=true.
    ///
    /// Responsibilities:
    ///   1. Rate-limit: max 1 reset per testCaseId per 60 seconds
    ///   2. Construct EnqueueTestCaseRequest with ResetActiveRun=true,
    ///      delegate to TestCaseEnqueueService.EnqueueTestCaseAsync
    ///   3. Emit audit log with caller identity, timestamp, source IP
    ///
    /// Authorization (operator role check) is performed by the Controller
    /// layer before calling this service — Business layer does not reference
    /// YiSha.Web.Code.OperatorInfo.
    ///
    /// All other paths (CLI /Cli/Trigger, batch-run API, single-case
    /// ExecuteTestCaseDirect) MUST leave ResetActiveRun=false.
    /// </summary>
    public class TestCaseResetRunningService
    {
        private readonly TestCaseEnqueueService _enqueueService;

        /// <summary>
        /// Rate limit: key = TestCaseId, value = last reset UTC timestamp.
        /// Prevents rapid re-reset of the same row.
        /// </summary>
        private static readonly ConcurrentDictionary<long, DateTime> _lastResetTime = new();

        /// <summary>
        /// Rate limit window: 60 seconds per TestCaseId.
        /// </summary>
        private const int RateLimitSeconds = 60;

        public TestCaseResetRunningService(TestCaseEnqueueService enqueueService)
        {
            _enqueueService = enqueueService ?? throw new ArgumentNullException(nameof(enqueueService));
        }

        /// <summary>
        /// Force-reset a stuck Running RunHistory row to NoStart.
        ///
        /// This is the ONLY method in the codebase that sets ResetActiveRun=true.
        /// The caller (Controller) MUST verify operator role before invoking.
        /// </summary>
        /// <param name="testCaseId">TestCase ID to reset</param>
        /// <param name="suiteId">Suite ID (0 if not suite-scoped)</param>
        /// <param name="environmentId">Environment ID</param>
        /// <param name="operatorUserName">Caller's username (for audit)</param>
        /// <param name="operatorUserId">Caller's user ID (for audit)</param>
        /// <param name="remoteIp">Caller's IP for audit</param>
        /// <returns>Result with RunHistoryId if successful</returns>
        public async Task<EnqueueTestCaseResult> ResetRunningAsync(
            long testCaseId,
            long suiteId,
            long environmentId,
            string operatorUserName,
            long? operatorUserId,
            string remoteIp)
        {
            // 1. Rate limit check — 1 reset per testCaseId per 60s
            if (_lastResetTime.TryGetValue(testCaseId, out var lastReset))
            {
                var elapsed = (DateTime.UtcNow - lastReset).TotalSeconds;
                if (elapsed < RateLimitSeconds)
                {
                    var remaining = (int)(RateLimitSeconds - elapsed);
                    LogHelper.Warn($"[ResetRunning] TestCaseId={testCaseId} rate-limited: {remaining}s remaining (caller={operatorUserName})");
                    return new EnqueueTestCaseResult
                    {
                        Tag = 0,
                        Message = $"Rate limited: retry in {remaining}s"
                    };
                }
            }

            // 2. Construct enqueue request with ResetActiveRun=true
            var request = new EnqueueTestCaseRequest
            {
                TestCaseId = testCaseId,
                SuiteId = suiteId,
                EnvironmentId = environmentId,
                ScreenName = ScreenNameEnum.Single,
                TargetRunStatus = TestCaseRunStatus.NoStart,
                ResetActiveRun = true,           // THE ONLY place this is set to true
                CleanCurrentRunning = true,
                AllowNoStartUpdate = true,
                ResetRunTimes = false,           // preserve BaseCreateTime
            };

            // 3. Emit audit log BEFORE calling (in case of crash)
            LogHelper.Warn($"[ResetRunning] TestCaseId={testCaseId} SuiteId={suiteId} EnvId={environmentId} " +
                           $"cleared by operator {operatorUserName} (UserId={operatorUserId}) " +
                           $"at {DateTime.UtcNow:yyyy-MM-ddTHH:mm:ssZ} from IP {remoteIp ?? "unknown"}");

            // 4. Delegate to TestCaseEnqueueService — the Running guard in
            //    UpdateExistingRunHistoryAsync will handle CleanupCurrentRunningAsync
            //    + CaseReentryLockRegistry.ReleaseRunLock before overwriting fields.
            var result = await _enqueueService.EnqueueTestCaseAsync(request);

            // 5. Record rate-limit timestamp on success
            if (result.Tag == 1)
            {
                _lastResetTime[testCaseId] = DateTime.UtcNow;
                LogHelper.Info($"[ResetRunning] TestCaseId={testCaseId} successfully reset to NoStart, RunHistoryId={result.RunHistoryId}");
            }
            else
            {
                LogHelper.Warn($"[ResetRunning] TestCaseId={testCaseId} reset failed: {result.Message}");
            }

            return result;
        }

        /// <summary>
        /// Batch cleanup of stale records + re-enqueue for a project.
        ///
        /// Solves the "stale records accumulation" problem: when RunHistory rows
        /// are stuck in Running (crashed executor) or NoStart (never picked up),
        /// the standard EnqueueAllForProject skips them (ForceExecution=false).
        /// This method force-resets ALL stuck records for a project and
        /// re-enqueues every case to NoStart for a clean execution slate.
        ///
        /// Steps:
        ///   1. Query all RunHistory rows for the project with RunStatus in
        ///      (Running, NoStart) — these are the "stale" records.
        ///   2. Query all TestCase IDs for the project (the full case set).
        ///   3. For each TestCase, build EnqueueTestCaseRequest with:
        ///      - ResetActiveRun=true (force-reset Running rows)
        ///      - CleanCurrentRunning=true (clear ghost TestCaseCurrentRunning)
        ///      - AllowNoStartUpdate=true (re-enqueue NoStart rows)
        ///      - ResetRunTimes=true (fresh run counters)
        ///      - TargetRunStatus=NoStart (ready for AutoJob pickup)
        ///   4. Delegate to EnqueueTestCaseBatchAsync for atomic batch processing.
        ///
        /// Authorization: the caller (Controller) MUST verify operator role.
        /// </summary>
        /// <param name="projectId">Project ID to clean + re-enqueue.</param>
        /// <param name="environmentId">Environment ID (required for execution).</param>
        /// <param name="suiteId">Suite ID (0 = no suite context).</param>
        /// <param name="operatorUserName">Caller's username (for audit).</param>
        /// <param name="operatorUserId">Caller's user ID (for audit).</param>
        /// <param name="remoteIp">Caller's IP for audit.</param>
        /// <returns>BatchEnqueueResult with per-case outcomes.</returns>
        public async Task<BatchEnqueueResult> CleanupStaleAndReenqueueBatchAsync(
            long projectId,
            long environmentId,
            long suiteId,
            string operatorUserName,
            long? operatorUserId,
            string remoteIp)
        {
            if (projectId <= 0)
                return new BatchEnqueueResult { TotalFailed = 1, Results = new List<EnqueueTestCaseResult> { new EnqueueTestCaseResult { Message = "ProjectId is required" } } };
            if (environmentId <= 0)
                return new BatchEnqueueResult { TotalFailed = 1, Results = new List<EnqueueTestCaseResult> { new EnqueueTestCaseResult { Message = "EnvironmentId is required" } } };

            var runHistoryBLL = new TestCaseRunHistoryEntityBLL();
            var testCaseBLL = new TestCaseBLL();

            // 1. Query stale RunHistory rows (Running + NoStart) for diagnostics.
            var staleParam = new TestCaseRunHistoryParam
            {
                ProjectId = projectId.ToString(),
                RunStatus = new List<TestCaseRunStatus>
                {
                    TestCaseRunStatus.Running,
                    TestCaseRunStatus.NoStart,
                },
            };
            var staleResult = await runHistoryBLL.GetList(staleParam);
            var staleRows = staleResult.Data ?? new List<TestCaseRunHistoryEntity>();
            int staleRunningCount = staleRows.Count(r => r.RunStatus == TestCaseRunStatus.Running);
            int staleNoStartCount = staleRows.Count(r => r.RunStatus == TestCaseRunStatus.NoStart);

            LogHelper.Warn(
                $"[CleanupStaleAndReenqueue] operator={operatorUserName} (UserId={operatorUserId}) IP={remoteIp ?? "unknown"} " +
                $"projectId={projectId} envId={environmentId} suiteId={suiteId} " +
                $"staleRunning={staleRunningCount} staleNoStart={staleNoStartCount} " +
                $"at {DateTime.UtcNow:yyyy-MM-ddTHH:mm:ssZ}");

            // 2. Fetch ALL test cases for the project (the full re-enqueue set).
            var tcListResult = await testCaseBLL.GetList(new TestCaseListParam
            {
                ProjectId = projectId.ToString(),
            });
            var testCases = tcListResult?.Data ?? new List<TestCaseEntity>();
            if (testCases.Count == 0)
            {
                LogHelper.Warn($"[CleanupStaleAndReenqueue] no test cases found for projectId={projectId}");
                return new BatchEnqueueResult
                {
                    TotalFailed = 1,
                    Results = new List<EnqueueTestCaseResult>
                    {
                        new EnqueueTestCaseResult { Message = "No test cases found for this project" }
                    },
                };
            }

            // 3. Build batch enqueue requests — every case gets force-reset + clean.
            var requests = testCases
                .Where(tc => tc.Id.HasValue && tc.Id.Value > 0)
                .Select(tc => new EnqueueTestCaseRequest
                {
                    TestCaseId = tc.Id.Value,
                    EnvironmentId = environmentId,
                    SuiteId = suiteId,
                    ScreenName = ScreenNameEnum.Single,
                    TargetRunStatus = TestCaseRunStatus.NoStart,
                    ResetActiveRun = true,        // force-reset Running rows
                    CleanCurrentRunning = true,    // clear ghost TestCaseCurrentRunning
                    CleanLockRecords = true,      // clear residual lock records
                    AllowNoStartUpdate = true,    // re-enqueue NoStart rows
                    ResetRunTimes = true,         // fresh run counters
                })
                .ToList();

            if (requests.Count == 0)
            {
                return new BatchEnqueueResult
                {
                    TotalFailed = 1,
                    Results = new List<EnqueueTestCaseResult>
                    {
                        new EnqueueTestCaseResult { Message = "No valid test case IDs to enqueue" }
                    },
                };
            }

            // 4. Delegate to batch enqueue — handles dedup, dependency resolution,
            //    and the per-case Running guard (CleanupCurrentRunningAsync +
            //    CaseReentryLockRegistry.ReleaseRunLock) atomically.
            var batchResult = await _enqueueService.EnqueueTestCaseBatchAsync(requests, suiteId);

            LogHelper.Info(
                $"[CleanupStaleAndReenqueue] exit — projectId={projectId} " +
                $"staleCleaned={staleRunningCount + staleNoStartCount} " +
                $"enqueued={batchResult.TotalEnqueued} failed={batchResult.TotalFailed} " +
                $"batchRunId={batchResult.BatchRunId}");

            return batchResult;
        }
    }
}
