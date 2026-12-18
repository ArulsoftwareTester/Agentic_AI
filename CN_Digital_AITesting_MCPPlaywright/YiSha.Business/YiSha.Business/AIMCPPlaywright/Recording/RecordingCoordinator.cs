using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Model.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 录制协调器（Singleton）— 管理 per-runGuid 的录制状态 + 信号同步。
    ///
    /// 状态机（spec §3.4）：
    ///   (无状态) → [失败/Pause] → Recording → [前端 POST /start] → RecordingInProgress
    ///            → [前端 POST /stop] → RecordingCompleted → [Orchestrator 唤醒] → (无状态)
    ///
    /// 6 个方法（spec §2.1 / Task 1）：
    ///   1. StartAsync(runGuid)            — 前端点"开始录制"，状态 → RecordingInProgress
    ///   2. StopAsync(runGuid)             — 前端点"完成录制"，状态 → RecordingCompleted + SetSignal 唤醒 Orchestrator
    ///   3. PauseAsync(runGuid)            — v3.0：前端点"暂停"，委托 RecordingWaiter.RequestPauseAsync
    ///   4. GetRecordedStepsAsync(runGuid) — Orchestrator 唤醒后获取录制步骤
    ///   5. NotifyCasePausedAsync(runGuid, stepNo, reason) — Orchestrator 进入 Recording 时通知
    ///   6. GetStatusAsync(runGuid)        — 前端 60s 轮询查询状态
    ///
    /// Spec: interactive-case-recorder/spec.md §3.1 / §4 RecordingCoordinator Service
    /// </summary>
    public class RecordingCoordinator
    {
        private readonly RecordingWaiter _waiter;
        private readonly ConcurrentDictionary<string, RecordingState> _states =
            new ConcurrentDictionary<string, RecordingState>();

        public RecordingCoordinator(RecordingWaiter waiter)
        {
            _waiter = waiter ?? throw new ArgumentNullException(nameof(waiter));
        }

        /// <summary>
        /// 1. 前端点"开始录制" → 状态改为 RecordingInProgress。
        /// Phase 2 会在此处调 MCP start_recording 注入 JS 监听器。
        /// </summary>
        public Task<bool> StartAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return Task.FromResult(false);
            }

            var state = _states.GetOrAdd(runGuid, _ => new RecordingState
            {
                Status = RecordingStatus.Recording,
                EnteredAt = DateTime.Now
            });

            state.Status = RecordingStatus.RecordingInProgress;
            LogHelper.Info($"[RecordingCoordinator] runGuid={runGuid} StartAsync → RecordingInProgress");
            return Task.FromResult(true);
        }

        /// <summary>
        /// 2. 前端点"完成录制" → 状态改为 RecordingCompleted + SetSignal 唤醒 Orchestrator。
        /// Phase 2 会在此处调 MCP stop_recording 获取 actions 并 LLM 转 NL。
        /// </summary>
        public Task<bool> StopAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return Task.FromResult(false);
            }

            if (_states.TryGetValue(runGuid, out var state))
            {
                state.Status = RecordingStatus.RecordingCompleted;
                state.CompletedAt = DateTime.Now;
                _waiter.SetSignal(runGuid, true);
                LogHelper.Info(
                    $"[RecordingCoordinator] runGuid={runGuid} StopAsync → RecordingCompleted, signal set");
                return Task.FromResult(true);
            }

            LogHelper.Warn(
                $"[RecordingCoordinator] runGuid={runGuid} StopAsync: no state found (not in recording)");
            return Task.FromResult(false);
        }

        /// <summary>
        /// 3. v3.0：前端点"暂停" → 委托 RecordingWaiter.RequestPauseAsync。
        /// OrchestratorStepExecutor 在下一个 step 边界检查 IsPauseRequested → 进入 Recording 状态。
        /// </summary>
        public Task RequestPauseAsync(string runGuid)
        {
            return _waiter.RequestPauseAsync(runGuid);
        }

        /// <summary>
        /// 4. Orchestrator 唤醒后获取录制步骤（前端通过 GET /api/recording/steps 也会调）。
        /// </summary>
        public Task<List<RecordedStepItem>> GetRecordedStepsAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid) ||
                !_states.TryGetValue(runGuid, out var state))
            {
                return Task.FromResult(new List<RecordedStepItem>());
            }
            return Task.FromResult(state.RecordedSteps ?? new List<RecordedStepItem>());
        }

        /// <summary>
        /// 5. Orchestrator 进入 Recording 状态时调用（失败触发 / 暂停触发统一入口）。
        /// 记录触发的 stepNo + reason，供前端轮询时区分文案（"Step N 失败" vs "Case 已暂停"）。
        /// </summary>
        public Task NotifyCasePausedAsync(string runGuid, int stepNo, string reason, string triggerType)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return Task.CompletedTask;
            }

            var state = _states.GetOrAdd(runGuid, _ => new RecordingState
            {
                EnteredAt = DateTime.Now
            });
            state.Status = RecordingStatus.Recording;
            state.TriggerStepNo = stepNo;
            state.TriggerReason = reason ?? "";
            state.TriggerType = triggerType ?? "Failure";

            LogHelper.Info(
                $"[RecordingCoordinator] runGuid={runGuid} NotifyCasePausedAsync: stepNo={stepNo}, " +
                $"trigger={triggerType}, reason={reason}");
            return Task.CompletedTask;
        }

        /// <summary>
        /// 6. 前端 60s 轮询查询状态。
        /// 返回值：Recording / RecordingInProgress / RecordingCompleted / Timeout / None
        /// </summary>
        public Task<RecordingStatusResult> GetStatusAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid) ||
                !_states.TryGetValue(runGuid, out var state))
            {
                LogHelper.Info($"[RecordingCoordinator] GetStatusAsync: runGuid={runGuid}, no state found (returning None)");
                return Task.FromResult(new RecordingStatusResult
                {
                    Status = RecordingStatus.None,
                    TriggerStepNo = 0,
                    TriggerReason = "",
                    TriggerType = ""
                });
            }

            LogHelper.Info($"[RecordingCoordinator] GetStatusAsync: runGuid={runGuid}, Status={state.Status}, TriggerType={state.TriggerType}, TriggerStepNo={state.TriggerStepNo}");
            return Task.FromResult(new RecordingStatusResult
            {
                Status = state.Status,
                TriggerStepNo = state.TriggerStepNo,
                TriggerReason = state.TriggerReason ?? "",
                TriggerType = state.TriggerType ?? ""
            });
        }

        /// <summary>
        /// 设置录制步骤（Phase 2：MCP stop_recording + LLM 转换后调用此方法写入）。
        /// Phase 1：可由 RecordingController.StopAsync 接收前端传入的 steps。
        /// </summary>
        public void SetRecordedSteps(string runGuid, List<RecordedStepItem> steps)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return;
            }
            if (_states.TryGetValue(runGuid, out var state))
            {
                state.RecordedSteps = steps ?? new List<RecordedStepItem>();
            }
        }

        /// <summary>
        /// 清理 runGuid 的录制状态（case 结束 / 超时 / Force Stop 时调用）。
        /// </summary>
        public void Clear(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return;
            }
            _states.TryRemove(runGuid, out _);
            _waiter.ClearPauseRequest(runGuid);
            _waiter.Cancel(runGuid);
        }

        /// <summary>诊断：当前活跃录制数</summary>
        public int ActiveCount => _states.Count;
    }

    /// <summary>录制状态值（spec §3.4 状态机）</summary>
    public static class RecordingStatus
    {
        public const string None = "None";
        public const string Recording = "Recording";
        public const string RecordingInProgress = "RecordingInProgress";
        public const string RecordingCompleted = "RecordingCompleted";
        public const string Timeout = "Timeout";
    }

    /// <summary>per-runGuid 录制状态</summary>
    internal class RecordingState
    {
        public string Status { get; set; } = RecordingStatus.Recording;
        /// <summary>触发录制的 step 序号（失败触发=失败步骤，暂停触发=暂停时执行的步骤）</summary>
        public int TriggerStepNo { get; set; }
        /// <summary>触发原因（失败=error message，暂停="User paused"）</summary>
        public string TriggerReason { get; set; } = "";
        /// <summary>触发类型：Failure / Pause（v3.0 区分前端弹窗文案）</summary>
        public string TriggerType { get; set; } = "Failure";
        public DateTime EnteredAt { get; set; }
        public DateTime? CompletedAt { get; set; }
        public List<RecordedStepItem> RecordedSteps { get; set; } = new List<RecordedStepItem>();
    }

    /// <summary>GetStatusAsync 返回值（前端 60s 轮询消费）</summary>
    [Serializable]
    public class RecordingStatusResult
    {
        public string Status { get; set; } = RecordingStatus.None;
        public int TriggerStepNo { get; set; }
        public string TriggerReason { get; set; } = "";
        /// <summary>Failure / Pause — 前端据此区分弹窗文案（v3.0）</summary>
        public string TriggerType { get; set; } = "";
    }
}
