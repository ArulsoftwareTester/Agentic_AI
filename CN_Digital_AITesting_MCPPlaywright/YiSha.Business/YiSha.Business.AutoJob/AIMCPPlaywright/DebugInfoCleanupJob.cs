using System;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// DebugInfo 定时清理 Job（P3-DataRetention）。
    ///
    /// 职责：
    /// - 删除超过保留期的 DebugInfo 记录（软删除，BaseIsDelete=1）
    /// - 无论已读/未读，超期即清理——避免 DebugInfo 表无限增长
    ///
    /// 触发周期：由 JobExecute 调度（通常每日凌晨执行一次）
    /// 保留期：RetentionDays（默认 7 天）
    ///
    /// 配置（appsettings.json → FeatureConfig.DebugInfoCleanup）：
    ///   "DebugInfoCleanup": {
    ///     "Enabled": true,
    ///     "RetentionDays": 7
    ///   }
    /// </summary>
    public class DebugInfoCleanupJob : IJobTask, IJobWithPendingWorkCheck
    {
        private readonly DebugInfoBLL _debugInfoBll = new();

        /// <summary>
        /// 始终有待处理工作——清理是定时维护任务，不依赖业务状态。
        /// 实际是否清理由 Enabled 配置控制。
        /// </summary>
        public Task<bool> HasPendingWork()
        {
            var enabled = GlobalContext.FeatureConfig?.DebugInfoCleanup?.Enabled ?? true;
            return Task.FromResult(enabled);
        }

        public async Task<TData> Start()
        {
            var obj = new TData();
            try
            {
                var enabled = GlobalContext.FeatureConfig?.DebugInfoCleanup?.Enabled ?? true;
                if (!enabled)
                {
                    obj.Message = "DebugInfoCleanup disabled, skipped";
                    return obj;
                }

                int retentionDays = GlobalContext.FeatureConfig?.DebugInfoCleanup?.RetentionDays ?? 7;
                var startTime = DateTime.Now;

                await _debugInfoBll.CleanupOldEntriesAsync(retentionDays);

                var elapsed = (DateTime.Now - startTime).TotalMilliseconds;
                LogHelper.Info($"[DebugInfoCleanupJob] Cleanup completed | retentionDays={retentionDays} | elapsedMs={elapsed:F0}");
                obj.Message = $"DebugInfo cleanup done (retention={retentionDays}d)";
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[DebugInfoCleanupJob] Cleanup failed: {ex.Message}", ex);
                obj.Message = $"Cleanup failed: {ex.Message}";
            }
            return obj;
        }
    }
}
