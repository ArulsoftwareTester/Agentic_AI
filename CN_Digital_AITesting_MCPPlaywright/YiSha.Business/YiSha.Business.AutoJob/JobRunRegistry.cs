using System;
using System.Collections.Concurrent;
using System.Threading;
using System.Threading.Tasks;

namespace YiSha.Business.AutoJob
{
    /// <summary>
    /// 进程内 Job 运行状态注册表 — 替代 DB AutoJob.IsRunning 字段的内存锁
    /// <para>
    /// 架构演进说明（P1 修复）：
    /// ─────────────────────────
    /// 旧方案：JobExecute 每 5s 触发时，都执行 IsRunning=1→SaveForm→Start→IsRunning=0→SaveForm
    ///         即使无 pending work，也强制 2 次 DB 写入，长时间运行导致资源耗尽 + 后端崩溃。
    /// 新方案：用进程内内存锁替代 DB 字段，无工作时跳过 DB 写入。
    ///         进程重启时所有锁自然清零（与 DB IsRunning=0 一致），无副作用。
    /// </para>
    /// <para>
    /// 适用场景：Quartz IJob 触发的定时任务并发控制
    /// </para>
    /// </summary>
    public static class JobRunRegistry
    {
        private static readonly ConcurrentDictionary<long, DateTime> _runningJobs = new();

        /// <summary>
        /// 尝试获取 Job 锁（原子操作，线程安全）
        /// </summary>
        /// <param name="jobId">AutoJob.Id</param>
        /// <returns>true=获取成功（可执行任务）；false=已被其他线程持有（跳过）</returns>
        public static bool TryAcquire(long jobId)
            => _runningJobs.TryAdd(jobId, DateTime.Now);

        /// <summary>
        /// 释放 Job 锁（finally 块调用）
        /// </summary>
        public static void Release(long jobId)
            => _runningJobs.TryRemove(jobId, out _);

        /// <summary>
        /// 查询 Job 是否正在运行（不获取锁）
        /// </summary>
        public static bool IsRunning(long jobId)
            => _runningJobs.ContainsKey(jobId);

        /// <summary>
        /// 获取 Job 锁的获取时间（用于 JobDeadlockRecovery 超时判断）
        /// </summary>
        /// <returns>获取时间；若未持有锁返回 null</returns>
        public static DateTime? GetAcquireTime(long jobId)
            => _runningJobs.TryGetValue(jobId, out var t) ? t : (DateTime?)null;

        /// <summary>
        /// 强制释放（JobDeadlockRecovery 10 分钟超时后调用）
        /// </summary>
        public static void ForceRelease(long jobId)
            => _runningJobs.TryRemove(jobId, out _);
    }

    /// <summary>
    /// Job 可选实现的接口 — 提供"是否有待处理工作"检查
    /// </summary>
    /// <remarks>
    /// 实现此接口的 Job 在无工作时跳过 DB 写入，避免空转。
    /// 未实现此接口的 Job 仍按原逻辑执行（向后兼容）。
    /// </remarks>
    public interface IJobWithPendingWorkCheck
    {
        /// <summary>
        /// 检查是否有待处理的工作（如未完成的 BatchRun）
        /// </summary>
        /// <returns>true=有工作，执行 Start()；false=无工作，跳过</returns>
        Task<bool> HasPendingWork();
    }
}
