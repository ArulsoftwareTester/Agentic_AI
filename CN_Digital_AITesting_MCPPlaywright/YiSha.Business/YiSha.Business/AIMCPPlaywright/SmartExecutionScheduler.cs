using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 调度计划 — 由外部（ExecutionPlanService）构建，调度器只消费
    /// </summary>
    public class ExecutionSchedule
    {
        /// <summary>
        /// 无依赖的case，可全部并行
        /// </summary>
        public List<EnqueueTestCaseRequest> IndependentCases { get; set; } = new();

        /// <summary>
        /// 有依赖的case，按拓扑序排列，必须串行执行
        /// </summary>
        public List<EnqueueTestCaseRequest> OrderedDependentCases { get; set; } = new();

        /// <summary>
        /// 是否存在循环依赖（由动态执行计划标记）
        /// </summary>
        public bool HasCircularDependency { get; set; }

        /// <summary>
        /// 循环依赖路径（由动态执行计划标记）
        /// </summary>
        public string CircularDependencyPath { get; set; }
    }

    /// <summary>
    /// 调度结果
    /// </summary>
    public class SchedulerResult
    {
        public string BatchRunId { get; set; }
        public int TotalEnqueued { get; set; }
        public int TotalFailed { get; set; }
        public List<EnqueueTestCaseResult> Results { get; set; }
    }

    /// <summary>
    /// 纯调度器 — 职责：按调度计划执行，不解析依赖，不参与业务逻辑
    /// 策略：独立case并行 + 依赖case串行
    /// </summary>
    public class SmartExecutionScheduler
    {
        private readonly Func<EnqueueTestCaseRequest, Task<EnqueueTestCaseResult>> _executeFunc;

        // 独立case并发控制
        private static readonly SemaphoreSlim _independentThrottle = new(16);

        public SmartExecutionScheduler(Func<EnqueueTestCaseRequest, Task<EnqueueTestCaseResult>> executeFunc)
        {
            _executeFunc = executeFunc ?? throw new ArgumentNullException(nameof(executeFunc));
        }

        /// <summary>
        /// 按调度计划执行 — 独立case并行，依赖case串行
        /// </summary>
        public async Task<SchedulerResult> ExecuteAsync(ExecutionSchedule schedule)
        {
            var batchRunId = Guid.NewGuid().ToString();
            var results = new ConcurrentBag<EnqueueTestCaseResult>();

            LogHelper.Info($"[Scheduler] Batch {batchRunId}: {schedule.IndependentCases.Count} independent, {schedule.OrderedDependentCases.Count} dependent (serial)");

            // 1. 独立case并行执行
            var independentTasks = schedule.IndependentCases.Select(req =>
                ExecuteWithThrottleAsync(req, results, _independentThrottle));

            // 2. 依赖case串行执行（按拓扑序，一个接一个）
            var dependentTask = ExecuteSerialAsync(schedule.OrderedDependentCases, results);

            await Task.WhenAll(independentTasks.Append(dependentTask));

            var resultList = results.ToList();
            return new SchedulerResult
            {
                BatchRunId = batchRunId,
                Results = resultList,
                TotalEnqueued = resultList.Count(r => r.Tag == 1),
                TotalFailed = resultList.Count(r => r.Tag == 0)
            };
        }

        private async Task ExecuteWithThrottleAsync(EnqueueTestCaseRequest request, ConcurrentBag<EnqueueTestCaseResult> results, SemaphoreSlim throttle)
        {
            await throttle.WaitAsync();
            try
            {
                var result = await _executeFunc(request);
                results.Add(result);
            }
            finally
            {
                throttle.Release();
            }
        }

        private async Task ExecuteSerialAsync(List<EnqueueTestCaseRequest> cases, ConcurrentBag<EnqueueTestCaseResult> results)
        {
            foreach (var req in cases)
            {
                var result = await _executeFunc(req);
                results.Add(result);

                if (result.Tag == 0)
                {
                    LogHelper.Warn($"[Scheduler] Dependent case {req.TestCaseId} failed, continuing serial execution");
                }
            }
        }
    }
}