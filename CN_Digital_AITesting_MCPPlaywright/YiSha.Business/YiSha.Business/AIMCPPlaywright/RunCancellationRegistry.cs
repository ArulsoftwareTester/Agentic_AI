using System;
using System.Collections.Concurrent;
using System.Threading;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 运行级取消令牌注册中心
    ///
    /// 用途：在 Force Stop（CancelRunTestcase）时，能够真正取消正在后台运行的 Orchestrator 任务，
    /// 而不只是修改数据库状态。否则后台任务会继续占用 HttpClient 线程，
    /// 持续等待 MCP 超时（180s × 3 次重试 = 9 分钟），最终耗尽线程导致后端崩溃。
    ///
    /// 使用方式：
    /// 1. PostTestCaseToAIAgentJob.ExecuteViaOrchestrator 启动时 Register(runGuid)，
    ///    把返回的 Token 传给 engine.ExecuteAsync
    /// 2. Force Stop（CancelRunTestcase）调用 Cancel(runGuid) 取消后台任务
    /// 3. 后台任务结束时 Release(runGuid) 清理
    /// </summary>
    public static class RunCancellationRegistry
    {
        private static readonly ConcurrentDictionary<string, CancellationTokenSource> _sources =
            new ConcurrentDictionary<string, CancellationTokenSource>();

        /// <summary>
        /// 注册一个新的取消令牌
        /// </summary>
        public static CancellationToken Register(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return CancellationToken.None;
            }

            // 如果已存在（残余），先 Cancel 并清理
            if (_sources.TryRemove(runGuid, out var existing))
            {
                try { existing.Cancel(); } catch { /* ignore */ }
                try { existing.Dispose(); } catch { /* ignore */ }
                LogHelper.Warn($"[RunCancellationRegistry] Register: replaced existing CTS for runGuid={runGuid} (previous was orphaned)");
            }

            var cts = new CancellationTokenSource();
            _sources[runGuid] = cts;
            return cts.Token;
        }

        /// <summary>
        /// 取消指定 runGuid 的后台任务
        /// </summary>
        public static bool Cancel(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return false;
            }

            if (_sources.TryGetValue(runGuid, out var cts))
            {
                try
                {
                    cts.Cancel();
                    LogHelper.Info($"[RunCancellationRegistry] Cancel: signaled CTS for runGuid={runGuid}");
                    return true;
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"[RunCancellationRegistry] Cancel failed for runGuid={runGuid}: {ex.Message}");
                    return false;
                }
            }
            LogHelper.Warn($"[RunCancellationRegistry] Cancel: no CTS found for runGuid={runGuid} (task may have already finished)");
            return false;
        }

        /// <summary>
        /// 释放并移除已完成任务的 CTS
        /// </summary>
        public static void Release(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return;
            }

            if (_sources.TryRemove(runGuid, out var cts))
            {
                try { cts.Dispose(); } catch { /* ignore */ }
            }
        }

        /// <summary>
        /// 获取当前注册的 runGuid 数量（诊断/监控用）
        /// </summary>
        public static int Count => _sources.Count;

        /// <summary>
        /// 判断 runGuid 是否仍在运行
        /// </summary>
        public static bool IsRunning(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return false;
            return _sources.ContainsKey(runGuid);
        }
    }
}
