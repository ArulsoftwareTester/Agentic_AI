namespace YiSha.Util.Model
{
    /// <summary>
    /// Recording screenshot cleanup configuration.
    /// Recording screenshots (uploads/recording/{runGuid}/step_N.png) are large PNG files;
    /// those older than RetentionDays are deleted unless still referenced by TestCaseRunResult
    /// records (evidence preservation).
    /// </summary>
    public class RecordingScreenshotCleanupConfig
    {
        /// <summary>
        /// Whether the daily cleanup job is enabled. Default true.
        /// </summary>
        public bool Enabled { get; set; } = true;

        /// <summary>
        /// Retention window in days. Directories older than this are candidates for deletion.
        /// Default 30 days.
        /// </summary>
        public int RetentionDays { get; set; } = 30;
    }
}
