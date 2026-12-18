using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Phase 3 — Case Health Score Tracker.
    /// Queries recent <see cref="TestCaseRunHistoryEntity"/> records to compute
    /// health metrics (success ratio, consecutive failures) and reclassify
    /// persistent harness-related failures (element/table/button not found)
    /// from EXEC to HARNESS.
    ///
    /// Spec: harness-execution-failure-classification-and-feedback Phase 3.
    /// </summary>
    public class CaseHealthTracker
    {
        private const int RecentWindowSize = 5;
        private const int HarnessConsecutiveThreshold = 3;

        /// <summary>
        /// Task 8: When a case has this many or more same-category failures in
        /// its recent window, AutoJob lowers its scheduling priority so newer
        /// NoStart cases run first.
        /// </summary>
        public const int SameCategoryFailureThreshold = 3;

        // Patterns that indicate a harness-level issue (case logic, not env/data).
        // Matched case-insensitively against PostResult of failed runs.
        private static readonly string[] HarnessPatterns =
        {
            "element not found",
            "no table found",
            "button not found"
        };

        private readonly TestCaseRunHistoryEntityBLL _runHistoryBLL;

        public CaseHealthTracker(TestCaseRunHistoryEntityBLL runHistoryBLL)
        {
            _runHistoryBLL = runHistoryBLL ?? throw new ArgumentNullException(nameof(runHistoryBLL));
        }

        /// <summary>
        /// Returns the ratio of successful runs in the last 5 runs for a TestCaseId.
        /// 1.0 = all succeeded, 0.0 = all failed. Returns 1.0 when no history exists.
        /// </summary>
        public async Task<double> GetHealthScore(long testCaseId)
        {
            var recent = await GetRecentRuns(testCaseId);
            if (recent.Count == 0) return 1.0;
            int successCount = recent.Count(r => r.RunResult == TestCaseRunResult.Success);
            return (double)successCount / recent.Count;
        }

        /// <summary>
        /// Returns the number of consecutive failures from the most recent run backwards.
        /// Returns 0 if the most recent run is not a failure.
        /// </summary>
        public async Task<int> GetConsecutiveFailureCount(long testCaseId)
        {
            var recent = await GetRecentRuns(testCaseId);
            return CountConsecutiveFailures(recent);
        }

        /// <summary>
        /// Task 8.1 (failure-aware scheduling): Returns the count of recent failures
        /// that share the same <see cref="TestCaseRunHistoryEntity.FailureCategory"/>
        /// as the most recent failure. This is broader than consecutive failures —
        /// it catches intermittent failures that always fall into the same category
        /// (e.g., 3 EXEC failures out of 5 runs, not necessarily consecutive).
        ///
        /// Returns 0 if:
        /// - No recent runs exist
        /// - Most recent run is not a failure
        /// - Most recent failure has no FailureCategory (null/empty/NONE)
        ///
        /// Used by AutoJob to lower scheduling priority when a case repeatedly
        /// fails in the same category (3+ threshold), giving newer NoStart cases
        /// a chance to run first.
        /// </summary>
        public async Task<int> GetSameCategoryFailureCount(long testCaseId)
        {
            var recent = await GetRecentRuns(testCaseId);
            if (recent.Count == 0) return 0;

            // recent is ordered DESC: first = most recent run.
            // If the most recent run is NOT a failure, the case is currently
            // healthy — return 0 (no priority adjustment needed).
            var mostRecent = recent[0];
            if (mostRecent.RunResult != TestCaseRunResult.Failure) return 0;

            string category = mostRecent.FailureCategory;
            if (string.IsNullOrEmpty(category) ||
                category.Equals("NONE", StringComparison.OrdinalIgnoreCase))
            {
                return 0;
            }

            // Count all recent failures sharing the same category
            return recent.Count(r =>
                r.RunResult == TestCaseRunResult.Failure &&
                !string.IsNullOrEmpty(r.FailureCategory) &&
                r.FailureCategory.Equals(category, StringComparison.OrdinalIgnoreCase));
        }

        /// <summary>
        /// Returns true if a case should be classified as HARNESS:
        /// - consecutive failures >= 3
        /// - AND failure PostResult contains harness patterns
        ///   (element not found / no table found / button not found, case-insensitive)
        /// </summary>
        public async Task<bool> ShouldClassifyAsHarness(long testCaseId)
        {
            var recent = await GetRecentRuns(testCaseId);
            int consecutiveFailures = CountConsecutiveFailures(recent);
            if (consecutiveFailures < HarnessConsecutiveThreshold) return false;

            // Examine only the consecutive failure chain (most recent N failures)
            var failureChain = recent.Take(consecutiveFailures);
            foreach (var run in failureChain)
            {
                if (ContainsHarnessPattern(run.PostResult))
                    return true;
            }
            return false;
        }

        /// <summary>
        /// When <see cref="ShouldClassifyAsHarness"/> returns true, updates recent
        /// TestCaseRunHistoryEntity records (currently EXEC) in the consecutive
        /// failure chain to FailureCategory = "HARNESS".
        /// Returns the count of records updated.
        /// </summary>
        public async Task<int> ReclassifyAsHarnessIfNeeded(long testCaseId)
        {
            if (!await ShouldClassifyAsHarness(testCaseId)) return 0;

            var recent = await GetRecentRuns(testCaseId);
            int consecutiveFailures = CountConsecutiveFailures(recent);

            var toReclassify = recent
                .Take(consecutiveFailures)
                .Where(r => r.FailureCategory == "EXEC")
                .ToList();

            int updated = 0;
            foreach (var run in toReclassify)
            {
                run.FailureCategory = "HARNESS";
                await _runHistoryBLL.SaveForm(run);
                updated++;
            }

            if (updated > 0)
            {
                LogHelper.Info(
                    $"[CaseHealthTracker] TestCaseId={testCaseId}: Reclassified {updated} EXEC -> HARNESS " +
                    $"records (consecutive failures={consecutiveFailures})");
            }
            return updated;
        }

        /// <summary>
        /// Fetches the most recent runs (up to <see cref="RecentWindowSize"/>)
        /// ordered by BaseModifyTime DESC.
        /// </summary>
        private async Task<List<TestCaseRunHistoryEntity>> GetRecentRuns(long testCaseId)
        {
            var param = new TestCaseRunHistoryParam { TestCaseId = testCaseId };
            var result = await _runHistoryBLL.GetList(param);
            var list = result?.Data ?? new List<TestCaseRunHistoryEntity>();
            return list
                .OrderByDescending(r => r.BaseModifyTime)
                .Take(RecentWindowSize)
                .ToList();
        }

        private static int CountConsecutiveFailures(List<TestCaseRunHistoryEntity> recent)
        {
            int count = 0;
            foreach (var run in recent) // recent is ordered DESC: first = most recent
            {
                if (run.RunResult == TestCaseRunResult.Failure)
                    count++;
                else
                    break;
            }
            return count;
        }

        private static bool ContainsHarnessPattern(string text)
        {
            if (string.IsNullOrEmpty(text)) return false;
            foreach (var pattern in HarnessPatterns)
            {
                if (text.Contains(pattern, StringComparison.OrdinalIgnoreCase))
                    return true;
            }
            return false;
        }
    }
}
