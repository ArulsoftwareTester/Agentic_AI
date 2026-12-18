namespace YiSha.Util.Model
{
    public class FeatureConfig
    {
        public bool ThreePhaseVariableEnabled { get; set; } = true;

        /// <summary>
        /// Login Mutex Scheduling 配置。
        /// 启用后，同 LoginKey (RoleId) 的 case 将串行执行，防止 Flow 平台登录互踢。
        /// </summary>
        public LoginMutexConfig LoginMutex { get; set; } = new LoginMutexConfig();

        /// <summary>
        /// DebugInfo 定时清理配置（P3-DataRetention）。
        /// 辅助信息只保留 RetentionDays 天，超期软删除。
        /// </summary>
        public DebugInfoCleanupConfig DebugInfoCleanup { get; set; } = new DebugInfoCleanupConfig();

        /// <summary>
        /// Recording screenshot cleanup configuration.
        /// Old screenshot directories (uploads/recording/{runGuid}) are deleted after
        /// RetentionDays, unless the runGuid is still referenced by TestCaseRunResult.
        /// </summary>
        public RecordingScreenshotCleanupConfig RecordingScreenshotCleanup { get; set; } = new RecordingScreenshotCleanupConfig();
    }
}
