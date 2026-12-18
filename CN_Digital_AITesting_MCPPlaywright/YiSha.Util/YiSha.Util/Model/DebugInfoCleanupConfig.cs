namespace YiSha.Util.Model
{
    /// <summary>
    /// DebugInfo 清理配置（P3-DataRetention）。
    /// 辅助信息只保留 RetentionDays 天，超期软删除，避免表无限增长。
    /// </summary>
    public class DebugInfoCleanupConfig
    {
        /// <summary>
        /// 是否启用定时清理。默认 true。
        /// </summary>
        public bool Enabled { get; set; } = true;

        /// <summary>
        /// 保留天数。默认 7 天——超期记录（无论已读/未读）软删除。
        /// </summary>
        public int RetentionDays { get; set; } = 7;
    }
}
