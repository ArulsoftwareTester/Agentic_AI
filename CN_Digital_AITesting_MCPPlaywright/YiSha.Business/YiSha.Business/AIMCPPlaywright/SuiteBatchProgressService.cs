using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// P7 (autojob-and-queue-redesign/spec.md v1.1.2):
    /// Suite batch progress service — aggregates RunHistory data for
    /// Suite-level batch progress visualization.
    ///
    /// Returns:
    ///   - Aggregate counts (total, running, noStart, deferred, pass, fail, blocked, cancelled)
    ///   - Per-case list sorted Running-first
    ///
    /// Used by SuiteController.GetSuiteBatchProgress endpoint and
    /// SuiteDetail.cshtml frontend page.
    /// </summary>
    public class SuiteBatchProgressService
    {
        private readonly TestCaseRunHistoryEntityService _runHistoryService;

        public SuiteBatchProgressService(TestCaseRunHistoryEntityService runHistoryService)
        {
            _runHistoryService = runHistoryService ?? throw new ArgumentNullException(nameof(runHistoryService));
        }

        /// <summary>
        /// Get full batch progress payload for a Suite.
        /// </summary>
        public async Task<SuiteBatchProgressPayload> GetSuiteBatchProgressAsync(long suiteId)
        {
            if (suiteId <= 0)
                return new SuiteBatchProgressPayload { SuiteId = suiteId, Total = 0 };

            var aggregates = await _runHistoryService.GetSuiteBatchProgressAsync(suiteId);
            var cases = await _runHistoryService.GetSuiteBatchCasesAsync(suiteId);

            var payload = new SuiteBatchProgressPayload
            {
                SuiteId = suiteId,
                Cases = cases.Select(c => new SuiteBatchCaseDto
                {
                    TestCaseId = c.TestCaseId,
                    TestName = c.TestName ?? $"TestCase_{c.TestCaseId}",
                    RunStatus = c.RunStatus,
                    RunResult = c.RunResult,
                    StartRunTime = c.StartRunTime,
                    LastStepTime = c.BaseModifyTime,
                    DurationSeconds = ComputeDurationSeconds(c.StartRunTime, c.EndRunTime)
                }).ToList()
            };

            // Aggregate counts from the grouped query
            foreach (var agg in aggregates)
            {
                payload.Total += agg.Cnt;
                switch (agg.RunStatus)
                {
                    case 0: payload.NoRun += agg.Cnt; break;
                    case 1: payload.NoStart += agg.Cnt; break;
                    case 2: payload.Running += agg.Cnt; break;
                    case 3: // Finished
                        switch (agg.RunResult)
                        {
                            case 1: payload.Pass += agg.Cnt; break;
                            case 2: payload.Fail += agg.Cnt; break;
                            case 3: payload.Cancelled += agg.Cnt; break;
                            case 4: payload.Blocked += agg.Cnt; break;
                            default: payload.Fail += agg.Cnt; break;
                        }
                        break;
                    case 4: payload.Deferred += agg.Cnt; break;
                    case 5: payload.Recording += agg.Cnt; break;
                }
            }

            payload.Completed = payload.Pass + payload.Fail + payload.Blocked + payload.Cancelled;
            payload.LastRefreshedAt = DateTime.UtcNow;

            return payload;
        }

        private static int? ComputeDurationSeconds(DateTime? start, DateTime? end)
        {
            if (!start.HasValue) return null;
            var endTime = end ?? DateTime.UtcNow;
            return (int)(endTime - start.Value).TotalSeconds;
        }

        /// <summary>
        /// Task 6 (batch-run-zero-pass-rate-fix/specs tasks.md):
        /// Returns aggregate batch progress across ALL suites (no SuiteId filter).
        /// Powers the SuiteIndex aggregate cards (Total Suites / Active Batch Runs /
        /// Pass / Fail / Running / NoStart). Same RunStatus/RunResult mapping as the
        /// per-suite variant.
        ///
        /// totalSuites is provided by the caller (SuiteBLL.GetList count) so this
        /// service stays decoupled from SuiteService.
        /// </summary>
        public async Task<AllSuitesBatchProgressPayload> GetAllSuitesBatchProgressAsync(int totalSuites)
        {
            var aggregates = await _runHistoryService.GetAllSuitesBatchProgressAsync();
            var activeBatchRuns = await _runHistoryService.GetActiveBatchRunsCountAsync();

            var payload = new AllSuitesBatchProgressPayload
            {
                TotalSuites = totalSuites,
                ActiveBatchRuns = activeBatchRuns
            };

            // Aggregate counts from the cross-suite grouped query.
            // Same switch mapping as GetSuiteBatchProgressAsync (verified by
            // SuiteBatchProgressServiceTests.ProgressService_AggregationSwitch_MustMap_AllStatuses).
            foreach (var agg in aggregates)
            {
                payload.TotalCases += agg.Cnt;
                switch (agg.RunStatus)
                {
                    case 0: payload.NoRun += agg.Cnt; break;
                    case 1: payload.NoStart += agg.Cnt; break;
                    case 2: payload.Running += agg.Cnt; break;
                    case 3: // Finished
                        switch (agg.RunResult)
                        {
                            case 1: payload.Pass += agg.Cnt; break;
                            case 2: payload.Fail += agg.Cnt; break;
                            case 3: payload.Cancelled += agg.Cnt; break;
                            case 4: payload.Blocked += agg.Cnt; break;
                            default: payload.Fail += agg.Cnt; break;
                        }
                        break;
                    case 4: payload.Deferred += agg.Cnt; break;
                    case 5: payload.Recording += agg.Cnt; break;
                }
            }

            payload.Completed = payload.Pass + payload.Fail + payload.Blocked + payload.Cancelled;
            payload.LastRefreshedAt = DateTime.UtcNow;

            return payload;
        }
    }

    /// <summary>
    /// Task 6: Aggregate payload returned by GET
    /// ~/AIMCPPlaywright/Suite/GetAllSuitesBatchProgressJson. Cross-suite totals
    /// used by the SuiteIndex aggregate cards.
    /// </summary>
    public class AllSuitesBatchProgressPayload
    {
        /// <summary>Count of SuiteEntity records (card 1: Total Suites).</summary>
        public int TotalSuites { get; set; }
        /// <summary>Count of distinct suites with at least one Running case (card 2: Active Batch Runs).</summary>
        public int ActiveBatchRuns { get; set; }
        /// <summary>Total TestCaseRunHistory rows across all suites.</summary>
        public int TotalCases { get; set; }
        public int NoRun { get; set; }
        public int NoStart { get; set; }
        public int Running { get; set; }
        public int Deferred { get; set; }
        public int Recording { get; set; }
        public int Pass { get; set; }
        public int Fail { get; set; }
        public int Blocked { get; set; }
        public int Cancelled { get; set; }
        public int Completed { get; set; }
        public DateTime LastRefreshedAt { get; set; }
    }

    /// <summary>
    /// P7: Full payload returned by GET /api/Suite/GetSuiteBatchProgress.
    /// </summary>
    public class SuiteBatchProgressPayload
    {
        public long SuiteId { get; set; }
        public int Total { get; set; }
        public int NoRun { get; set; }
        public int NoStart { get; set; }
        public int Running { get; set; }
        public int Deferred { get; set; }
        public int Recording { get; set; }
        public int Pass { get; set; }
        public int Fail { get; set; }
        public int Blocked { get; set; }
        public int Cancelled { get; set; }
        public int Completed { get; set; }
        public DateTime LastRefreshedAt { get; set; }
        public List<SuiteBatchCaseDto> Cases { get; set; } = new List<SuiteBatchCaseDto>();
    }

    /// <summary>
    /// P7: Per-case DTO in the Suite batch progress case list.
    /// </summary>
    public class SuiteBatchCaseDto
    {
        public long TestCaseId { get; set; }
        public string TestName { get; set; }
        public int RunStatus { get; set; }
        public int RunResult { get; set; }
        public DateTime? StartRunTime { get; set; }
        public DateTime? LastStepTime { get; set; }
        public int? DurationSeconds { get; set; }
    }
}
