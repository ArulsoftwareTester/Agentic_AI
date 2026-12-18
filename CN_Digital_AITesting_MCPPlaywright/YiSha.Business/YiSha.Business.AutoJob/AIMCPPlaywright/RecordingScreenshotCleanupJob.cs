using System;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// Recording screenshot cleanup Job.
    ///
    /// Responsibility:
    /// - Delete recording screenshot directories (uploads/recording/{runGuid}) older than
    ///   RetentionDays (default 30), unless the runGuid is still referenced by TestCaseRunResult
    ///   records (evidence preservation).
    ///
    /// Trigger period: scheduled by JobExecute (typically once a day).
    /// Retention window: RetentionDays (default 30).
    ///
    /// Configuration (appsettings.json -> FeatureConfig.RecordingScreenshotCleanup):
    ///   "RecordingScreenshotCleanup": {
    ///     "Enabled": true,
    ///     "RetentionDays": 30
    ///   }
    /// </summary>
    public class RecordingScreenshotCleanupJob : IJobTask, IJobWithPendingWorkCheck
    {
        /// <summary>
        /// Cleanup is a periodic maintenance task — always has pending work when enabled.
        /// The actual deletion is gated by the Enabled flag in Start().
        /// </summary>
        public Task<bool> HasPendingWork()
        {
            var enabled = GlobalContext.FeatureConfig?.RecordingScreenshotCleanup?.Enabled ?? true;
            return Task.FromResult(enabled);
        }

        public async Task<TData> Start()
        {
            var obj = new TData();
            try
            {
                var enabled = GlobalContext.FeatureConfig?.RecordingScreenshotCleanup?.Enabled ?? true;
                if (!enabled)
                {
                    obj.Message = "RecordingScreenshotCleanup disabled, skipped";
                    return obj;
                }

                int retentionDays = GlobalContext.FeatureConfig?.RecordingScreenshotCleanup?.RetentionDays ?? 30;
                var startTime = DateTime.Now;

                var checker = new TestCaseRunResultReferenceChecker();
                var service = new RecordingScreenshotCleanupService(checker);
                var result = await service.CleanupAsync(retentionDays);

                var elapsed = (DateTime.Now - startTime).TotalMilliseconds;
                LogHelper.Info(
                    $"[RecordingScreenshotCleanupJob] Cleanup completed | retentionDays={retentionDays} | " +
                    $"scanned={result.ScannedCount} | deleted={result.DeletedCount} | " +
                    $"skippedReferenced={result.SkippedReferencedCount} | " +
                    $"skippedRecent={result.SkippedRecentCount} | " +
                    $"errors={result.Errors.Count} | elapsedMs={elapsed:F0}");

                obj.Tag = 1;
                obj.Message = $"Recording screenshot cleanup done " +
                              $"(deleted={result.DeletedCount}, " +
                              $"skipped={result.SkippedReferencedCount + result.SkippedRecentCount})";
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[RecordingScreenshotCleanupJob] Cleanup failed: {ex.Message}", ex);
                obj.Message = $"Cleanup failed: {ex.Message}";
            }
            return obj;
        }
    }
}
