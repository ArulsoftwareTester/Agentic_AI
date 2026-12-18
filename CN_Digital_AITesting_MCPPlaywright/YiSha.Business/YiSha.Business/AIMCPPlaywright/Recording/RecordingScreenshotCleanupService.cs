using System;
using System.Collections.Generic;
using System.IO;
using System.Threading.Tasks;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Checks whether a runGuid is referenced by any TestCaseRunResult record.
    /// Used by the screenshot cleanup job to preserve evidence screenshots.
    /// </summary>
    public interface IRecordingScreenshotReferenceChecker
    {
        /// <summary>
        /// Returns true when at least one TestCaseRunResult row references the given runGuid
        /// (i.e. the screenshots are still needed as evidence).
        /// </summary>
        Task<bool> IsReferencedAsync(string runGuid);
    }

    /// <summary>
    /// Production implementation — queries TestCaseRunResultService by RunGuid.
    /// </summary>
    public class TestCaseRunResultReferenceChecker : IRecordingScreenshotReferenceChecker
    {
        private readonly TestCaseRunResultService _runResultService;

        public TestCaseRunResultReferenceChecker(TestCaseRunResultService runResultService = null)
        {
            _runResultService = runResultService ?? new TestCaseRunResultService();
        }

        public async Task<bool> IsReferencedAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return false;
            }

            var param = new TestCaseRunResultListParam { RunGuid = runGuid };
            var list = await _runResultService.GetList(param);
            return list != null && list.Count > 0;
        }
    }

    /// <summary>
    /// Result of a recording screenshot cleanup run.
    /// </summary>
    public class RecordingScreenshotCleanupResult
    {
        /// <summary>Number of runGuid subdirectories examined.</summary>
        public int ScannedCount { get; set; }

        /// <summary>Number of directories deleted (old + not referenced).</summary>
        public int DeletedCount { get; set; }

        /// <summary>Number of old directories preserved because they are still referenced.</summary>
        public int SkippedReferencedCount { get; set; }

        /// <summary>Number of directories preserved because they are newer than the retention window.</summary>
        public int SkippedRecentCount { get; set; }

        /// <summary>Per-directory errors encountered during cleanup (does not abort the run).</summary>
        public List<string> Errors { get; set; } = new List<string>();
    }

    /// <summary>
    /// Cleans up old recording screenshot files under Resource/ScreenShot/.
    /// Files are flat ({runGuid}_step_{N}.png) in the same directory as execution
    /// screenshots (jietu_*.jpg), so cleanup only targets files matching the
    /// {runGuid}_step_*.png pattern to avoid touching execution screenshots.
    ///
    /// Cleanup policy:
    ///   1. Enumerate {runGuid}_step_*.png files in Resource/ScreenShot/.
    ///   2. Group by runGuid (extracted from filename prefix before "_step_").
    ///   3. A runGuid group is "old" when its oldest file is older than retentionDays.
    ///   4. For old groups, check whether any TestCaseRunResult still references the runGuid.
    ///      - Referenced  -> preserve (evidence)
    ///      - Unreferenced -> delete all files in the group
    ///   5. Recent groups are always preserved.
    ///
    /// Failures are recorded per-file in <see cref="RecordingScreenshotCleanupResult.Errors"/>
    /// and do not abort the cleanup run.
    /// </summary>
    public class RecordingScreenshotCleanupService
    {
        private readonly IRecordingScreenshotReferenceChecker _referenceChecker;

        public RecordingScreenshotCleanupService(IRecordingScreenshotReferenceChecker referenceChecker)
        {
            _referenceChecker = referenceChecker
                ?? throw new ArgumentNullException(nameof(referenceChecker));
        }

        /// <summary>
        /// Run the cleanup pass.
        /// </summary>
        /// <param name="retentionDays">Files older than this many days are deletion candidates.</param>
        /// <param name="baseRootPath">
        /// Optional override for the content root (used by tests). When null, the path is resolved
        /// via <see cref="RecordingScreenshotStorage.ResolveBaseRootPath"/>.
        /// </param>
        public async Task<RecordingScreenshotCleanupResult> CleanupAsync(int retentionDays, string baseRootPath = null)
        {
            var result = new RecordingScreenshotCleanupResult();

            if (retentionDays <= 0)
            {
                return result;
            }

            var screenshotDir = RecordingScreenshotStorage.GetRecordingRootDirectory(baseRootPath);
            if (!Directory.Exists(screenshotDir))
            {
                return result;
            }

            string[] files;
            try
            {
                files = Directory.GetFiles(screenshotDir, "*_step_*.png");
            }
            catch (Exception ex)
            {
                result.Errors.Add($"Failed to enumerate {screenshotDir}: {ex.Message}");
                return result;
            }

            // Group files by runGuid (filename prefix before "_step_").
            var groups = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);
            foreach (var file in files)
            {
                var name = Path.GetFileName(file);
                var idx = name.IndexOf("_step_", StringComparison.OrdinalIgnoreCase);
                if (idx <= 0) continue;
                var runGuid = name.Substring(0, idx);
                if (!groups.TryGetValue(runGuid, out var list))
                {
                    list = new List<string>();
                    groups[runGuid] = list;
                }
                list.Add(file);
            }

            var cutoff = DateTime.Now.AddDays(-retentionDays);

            foreach (var kv in groups)
            {
                var runGuid = kv.Key;
                var fileList = kv.Value;
                result.ScannedCount++;
                try
                {
                    // Old = oldest file in group is past cutoff.
                    var oldestWrite = DateTime.MaxValue;
                    foreach (var f in fileList)
                    {
                        var w = File.GetLastWriteTime(f);
                        if (w < oldestWrite) oldestWrite = w;
                    }
                    if (oldestWrite >= cutoff)
                    {
                        result.SkippedRecentCount++;
                        continue;
                    }

                    var isReferenced = await _referenceChecker.IsReferencedAsync(runGuid);
                    if (isReferenced)
                    {
                        result.SkippedReferencedCount++;
                        LogHelper.Info(
                            $"[RecordingScreenshotCleanup] Preserved (referenced): {runGuid} ({fileList.Count} files)");
                        continue;
                    }

                    foreach (var f in fileList)
                    {
                        File.Delete(f);
                    }
                    result.DeletedCount++;
                    LogHelper.Info(
                        $"[RecordingScreenshotCleanup] Deleted: {runGuid} ({fileList.Count} files)");
                }
                catch (Exception ex)
                {
                    result.Errors.Add($"Failed to process {runGuid}: {ex.Message}");
                    LogHelper.Warn(
                        $"[RecordingScreenshotCleanup] Failed to process {runGuid}: {ex.Message}");
                }
            }

            return result;
        }
    }
}
