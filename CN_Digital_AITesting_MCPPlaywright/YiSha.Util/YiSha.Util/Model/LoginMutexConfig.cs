namespace YiSha.Util.Model
{
    /// <summary>
    /// Login Mutex Scheduling 配置 — 防止 Flow 平台同账号并发登录互踢。
    /// 通过将相同 LoginKey (RoleId) 的 case 串行执行，避免 session 互踢。
    ///
    /// 释放策略：事件驱动为主（case 完成立即释放后续），定时兜底为辅（防 case 崩溃）。
    /// </summary>
    public class LoginMutexConfig
    {
        /// <summary>
        /// 是否启用 Login Mutex 调度。默认 false，行为与现状完全一致。
        /// </summary>
        public bool Enabled { get; set; } = false;

        /// <summary>
        /// 定时任务检查间隔（分钟）。默认 5 分钟。
        /// 事件驱动是主路径（0 延迟释放），定时任务仅处理 case 崩溃场景（低频）。
        /// </summary>
        public int CheckIntervalMinutes { get; set; } = 5;

        /// <summary>
        /// 登录锁超时时间（分钟）。默认 30 分钟（保守值，避免误杀长 case）。
        /// 超时后强制释放登录锁，防止死锁。
        /// </summary>
        public int TimeoutMinutes { get; set; } = 30;
    }
}
