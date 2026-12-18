using System;
using System.Collections.Concurrent;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 录制信号等待器（Singleton）— 跨 request 共享录制暂停/恢复信号。
    ///
    /// 职责：
    ///   1. WaitAsync/SetSignal：OrchestratorStepExecutor 阻塞等待前端"完成录制"信号
    ///   2. _pauseRequested：用户主动暂停信号（v3.0 新增），OrchestratorStepExecutor 在 step 边界检查
    ///
    /// 并发支持：3 个 case 同时进入 Recording 状态，按 runGuid 隔离，互不干扰。
    ///
    /// Spec: interactive-case-recorder/spec.md §3.1 / §4 RecordingCoordinator Service
    /// </summary>
    public class RecordingWaiter
    {
        /// <summary>每个 runGuid 的录制完成信号（true=成功完成，false=超时/取消）</summary>
        private readonly ConcurrentDictionary<string, TaskCompletionSource<bool>> _waiters =
            new ConcurrentDictionary<string, TaskCompletionSource<bool>>();

        /// <summary>用户主动暂停信号（v3.0 新增）— OrchestratorStepExecutor 在 step 边界检查</summary>
        private readonly ConcurrentDictionary<string, bool> _pauseRequested =
            new ConcurrentDictionary<string, bool>();

        /// <summary>
        /// 阻塞等待录制完成信号。
        /// OrchestratorStepExecutor 进入 Recording 状态后调用此方法，阻塞当前 step 循环。
        /// 30 分钟内未收到 SetSignal → 返回 false（超时，走 fail 逻辑）。
        /// </summary>
        /// <param name="runGuid">case 运行标识</param>
        /// <param name="timeout">超时时间（默认 30 分钟，见 spec §8 Performance Targets）</param>
        /// <returns>true=收到完成信号；false=超时</returns>
        public async Task<bool> WaitAsync(string runGuid, TimeSpan timeout)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return false;
            }

            var tcs = new TaskCompletionSource<bool>(
                TaskCreationOptions.RunContinuationsAsynchronously);
            _waiters[runGuid] = tcs;

            try
            {
                using var cts = new CancellationTokenSource(timeout);
                var delayTask = Task.Delay(timeout, cts.Token);
                var completed = await Task.WhenAny(tcs.Task, delayTask);

                if (completed == tcs.Task)
                {
                    cts.Cancel();
                    return tcs.Task.Result;
                }

                // 超时：清理并返回 false（走原 fail 逻辑）
                LogHelper.Warn(
                    $"[RecordingWaiter] runGuid={runGuid} timed out after {timeout.TotalMinutes}min, returning false");
                return false;
            }
            finally
            {
                _waiters.TryRemove(runGuid, out _);
            }
        }

        /// <summary>
        /// 唤醒对应 runGuid 的等待线程。
        /// RecordingCoordinator.StopAsync 在用户点"完成录制"后调用此方法。
        /// </summary>
        /// <param name="runGuid">case 运行标识</param>
        /// <param name="result">true=录制完成；false=取消</param>
        public void SetSignal(string runGuid, bool result = true)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return;
            }

            if (_waiters.TryRemove(runGuid, out var tcs))
            {
                tcs.TrySetResult(result);
                LogHelper.Info(
                    $"[RecordingWaiter] runGuid={runGuid} signaled with result={result}");
            }
            else
            {
                LogHelper.Warn(
                    $"[RecordingWaiter] runGuid={runGuid} SetSignal: no waiter found (may have already completed/timeout)");
            }
        }

        /// <summary>取消等待（Force Stop / CancelRunTestcase 时调用，唤醒阻塞的 Orchestrator）</summary>
        public void Cancel(string runGuid)
        {
            SetSignal(runGuid, false);
        }

        // ── v3.0: 用户主动暂停信号 ──────────────────────────────────────────

        /// <summary>
        /// 设置暂停请求（v3.0 新增）。
        /// 前端调 POST /api/recording/pause → RecordingController → RecordingCoordinator.RequestPauseAsync → 此方法。
        /// OrchestratorStepExecutor 在下一个 step 边界检查 IsPauseRequested → 进入 Recording 状态。
        /// </summary>
        public Task RequestPauseAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return Task.CompletedTask;
            }
            _pauseRequested[runGuid] = true;
            LogHelper.Info($"[RecordingWaiter] runGuid={runGuid} pause requested by user");
            return Task.CompletedTask;
        }

        /// <summary>
        /// 检查是否已请求暂停。OrchestratorStepExecutor 在每个 step 边界调用。
        /// </summary>
        public bool IsPauseRequested(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return false;
            }
            return _pauseRequested.TryGetValue(runGuid, out var paused) && paused;
        }

        /// <summary>
        /// 清除暂停请求。进入 Recording 状态后调用，避免重复触发。
        /// </summary>
        public void ClearPauseRequest(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return;
            }
            _pauseRequested.TryRemove(runGuid, out _);
        }

        /// <summary>诊断：当前等待中的录制数量</summary>
        public int WaitingCount => _waiters.Count;

        /// <summary>诊断：当前挂起的暂停请求数量</summary>
        public int PauseRequestedCount => _pauseRequested.Count;
    }
}
