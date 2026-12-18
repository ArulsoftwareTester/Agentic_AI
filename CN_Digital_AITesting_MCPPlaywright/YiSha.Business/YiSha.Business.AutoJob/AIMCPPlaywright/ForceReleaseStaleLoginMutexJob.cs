using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// LoginMutex 定时安全网 Job（Spec v1.3 §3 Phase P3）。
    ///
    /// 职责：
    /// - 事件驱动是主路径（case 完成立即释放后续 Deferred(LoginMutex)，0 延迟）
    /// - 本 Job 处理 case 崩溃/进程重启等异常场景：
    ///   Deferred(LoginMutex) 状态停留超过 TimeoutMinutes（默认 30 分钟）→ 强制释放
    ///
    /// 触发周期：CheckIntervalMinutes（默认 5 分钟）
    /// 超时阈值：TimeoutMinutes（默认 30 分钟）
    ///
    /// 配置（appsettings.json → FeatureConfig.LoginMutex）：
    ///   "LoginMutex": {
    ///     "Enabled": false,             // 全局开关
    ///     "CheckIntervalMinutes": 5,    // 定时检查间隔
    ///     "TimeoutMinutes": 30          // 登录锁超时
    ///   }
    ///
    /// 注意：Enabled=false 时本 Job 直接返回，无 DB 操作（避免空转）。
    /// </summary>
    public class ForceReleaseStaleLoginMutexJob : IJobTask, IJobWithPendingWorkCheck
    {
        private readonly LoginMutexTriggerService _loginMutexTriggerService = new();

        /// <summary>
        /// 检查是否有待处理工作：
        /// P-Fix-MutexGateAsymmetry (2026-09-22): no longer gated on the GLOBAL
        /// FeatureConfig.LoginMutex.Enabled — enqueue defers cases per the
        /// SUITE-level override (Suite.EnableLoginMutex), so with global=false +
        /// suite=true Deferred(LoginMutex) rows exist while this job used to
        /// skip them entirely (the safety net never ran). Always return true:
        /// ForceReleaseStaleAsync early-returns after one cheap query when no
        /// Deferred(LoginMutex) rows exist.
        /// </summary>
        public Task<bool> HasPendingWork()
        {
            return Task.FromResult(true);
        }

        public async Task<TData> Start()
        {
            var obj = new TData();

            try
            {
                var loginMutexConfig = GlobalContext.FeatureConfig?.LoginMutex;
                var timeoutMinutes = loginMutexConfig?.TimeoutMinutes > 0
                    ? loginMutexConfig.TimeoutMinutes
                    : 30;

                var released = await _loginMutexTriggerService.ForceReleaseStaleAsync(timeoutMinutes);

                obj.Tag = 1;
                obj.Message = released.Count > 0
                    ? $"ForceRelease: released {released.Count} stale cases"
                    : "No stale cases";
            }
            catch (Exception ex)
            {
                LogHelper.Error($"ForceReleaseStaleLoginMutexJob error: {ex.Message}", ex);
                obj.Tag = 0;
                obj.Message = "An error occurred: " + ex.Message;
            }

            return obj;
        }
    }
}
