using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 释放结果 — 包含释放的 case 信息和断裂记录，便于上层观察和测试断言。
    /// </summary>
    public class LoginMutexReleaseResult
    {
        /// <summary>
        /// 被释放的 TestCaseId（Deferred(LoginMutex) → NoStart）。
        /// </summary>
        public List<long> ReleasedTestCaseIds { get; set; } = new();

        /// <summary>
        /// 链表断裂记录（被跳过的异常节点）。
        /// </summary>
        public List<ChainBreak> Breaks { get; set; } = new();

        /// <summary>
        /// 是否达到 maxIterations 安全网（疑似成环）。
        /// </summary>
        public bool MaxIterationsExceeded { get; set; }

        /// <summary>
        /// 链表尾部（无后继可释放）。
        /// </summary>
        public bool ReachedChainTail { get; set; }

        /// <summary>
        /// 起始 TestCaseId（已完成的前序 case）。
        /// </summary>
        public long StartTestCaseId { get; set; }

        /// <summary>
        /// RunBatchGuid（隔离不同 batch 的链表）。
        /// </summary>
        public string RunBatchGuid { get; set; }
    }

    /// <summary>
    /// LoginMutex 触发服务 — case 完成后调用，迭代遍历链表释放后继。
    ///
    /// 职责（Spec v1.3 §3 Phase P2）：
    /// 1. 查询已完成 case 的后继节点
    /// 2. 调用 LoginMutexReleaseLogic 纯逻辑查找可释放节点
    /// 3. 释放：Deferred(LoginMutex) → NoStart + 清空 DeferredReason + 入队
    /// 4. 不级联失败：无论前序成功或失败，后继都正常释放（与 DownstreamTriggerService 不同）
    /// 5. 链表断裂自愈：跳过状态异常的节点，继续找下一个
    ///
    /// 与 DownstreamTriggerService 的区别：
    /// - DownstreamTrigger：基于依赖图（TestCaseDependencyEdge），上游失败级联下游
    /// - LoginMutexTrigger：基于登录互斥链（TestCaseLoginMutexChain），不级联失败
    ///   前序失败也会释放后继（因为前序 session 已注销，后继可重新登录执行）
    /// </summary>
    public class LoginMutexTriggerService
    {
        private readonly TestCaseLoginMutexChainBLL _chainBLL;
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBLL;
        private readonly DebugInfoBLL _debugInfoBLL = new();
        private readonly Func<EnqueueTestCaseRequest, Task<EnqueueTestCaseResult>> _enqueueCallback;

        /// <summary>
        /// 默认构造：使用生产环境的 BLL 实例。
        /// </summary>
        public LoginMutexTriggerService()
            : this(new TestCaseLoginMutexChainBLL(),
                   new TestCaseRunHistoryEntityBLL(),
                   enqueueCallback: null)
        {
        }

        /// <summary>
        /// 测试构造：注入 BLL 和入队回调，便于单元测试。
        /// </summary>
        /// <param name="chainBLL">链表查询 BLL</param>
        /// <param name="runHistoryBLL">RunHistory 查询/更新 BLL</param>
        /// <param name="enqueueCallback">入队回调（生产环境传 null，使用 TestCaseEnqueueService.EnqueueTestCaseAsync）</param>
        public LoginMutexTriggerService(
            TestCaseLoginMutexChainBLL chainBLL,
            TestCaseRunHistoryEntityBLL runHistoryBLL,
            Func<EnqueueTestCaseRequest, Task<EnqueueTestCaseResult>> enqueueCallback = null)
        {
            _chainBLL = chainBLL ?? throw new ArgumentNullException(nameof(chainBLL));
            _runHistoryBLL = runHistoryBLL ?? throw new ArgumentNullException(nameof(runHistoryBLL));
            _enqueueCallback = enqueueCallback;
        }

        /// <summary>
        /// case 完成后调用，释放后继 Deferred(LoginMutex) case。
        ///
        /// 算法（Spec v1.3 §3 Phase P2）：
        /// 1. 通过 LoginMutexReleaseLogic 查找可释放后继（迭代+断裂自愈）
        /// 2. 对每个可释放的 TestCaseId：
        ///    a. 查询 RunHistory
        ///    b. 校验状态仍为 Deferred(LoginMutex)（防止并发问题）
        ///    c. Deferred → NoStart + 清空 DeferredReason
        ///    d. 入队（通过回调或 TestCaseEnqueueService）
        /// 3. 记录断裂信息到 DebugInfo 便于排查
        /// </summary>
        /// <param name="completedTestCaseId">已完成的 TestCaseId（前序）</param>
        /// <param name="runBatchGuid">Batch 标识（隔离不同 batch 的链表）</param>
        /// <param name="upstreamSuccess">前序是否成功（不影响 LoginMutex 释放，只用于日志）</param>
        /// <returns>释放结果</returns>
        public virtual async Task<LoginMutexReleaseResult> OnCaseCompletedAsync(
            long completedTestCaseId,
            string runBatchGuid,
            bool upstreamSuccess = true)
        {
            var result = new LoginMutexReleaseResult
            {
                StartTestCaseId = completedTestCaseId,
                RunBatchGuid = runBatchGuid
            };

            if (string.IsNullOrEmpty(runBatchGuid))
            {
                LogHelper.Warn($"[LoginMutexTrigger] TestCaseId={completedTestCaseId} has no RunBatchGuid, skipping release");
                return result;
            }

            // 1. 调用纯逻辑查找可释放后继
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: completedTestCaseId,
                getSuccessor: id => GetSuccessorSafely(id, runBatchGuid),
                getRunHistory: id => GetRunHistorySafely(id));

            result.Breaks = plan.Breaks;
            result.MaxIterationsExceeded = plan.MaxIterationsExceeded;
            result.ReachedChainTail = plan.ReachedChainTail;

            // 2. 成环检测 — 记录告警，不再尝试释放
            if (plan.MaxIterationsExceeded)
            {
                LogHelper.Error($"[LoginMutexTrigger] Chain traversal exceeded max iterations " +
                                $"for TestCaseId={completedTestCaseId}, BatchRunId={runBatchGuid}. " +
                                $"Suspected circular chain — manual intervention required.");
                await SaveDebugInfoAsync(completedTestCaseId, runBatchGuid, 0,
                    $"LoginMutexTrigger: MaxIterations exceeded, suspected circular chain. Breaks={plan.Breaks.Count}");
                return result;
            }

            // 3. 释放每个可释放的 TestCaseId
            foreach (var testCaseId in plan.TestCaseIdsToRelease)
            {
                var released = await ReleaseDeferredLoginMutexCaseAsync(testCaseId, runBatchGuid);
                if (released)
                {
                    result.ReleasedTestCaseIds.Add(testCaseId);
                }
            }

            // 4. 记录断裂信息（便于排查）
            if (plan.Breaks.Count > 0)
            {
                var breakMsg = string.Join("; ", plan.Breaks.Select(b => $"Case{b.TestCaseId}={b.RunStatus}({b.DeferredReason})"));
                LogHelper.Warn($"[LoginMutexTrigger] Chain breaks for TestCaseId={completedTestCaseId}: {breakMsg}");
                await SaveDebugInfoAsync(completedTestCaseId, runBatchGuid, 0,
                    $"LoginMutexTrigger: Chain breaks (skipped). Count={plan.Breaks.Count}. Cases=[{breakMsg}]");
            }

            LogHelper.Info($"[LoginMutexTrigger] TestCaseId={completedTestCaseId} completed " +
                          $"(upstreamSuccess={upstreamSuccess}), released {result.ReleasedTestCaseIds.Count} successors, " +
                          $"breaks={plan.Breaks.Count}, reachedTail={plan.ReachedChainTail}");

            return result;
        }

        /// <summary>
        /// 释放单个 Deferred(LoginMutex) case：状态转换 + 清空 DeferredReason + 入队。
        /// </summary>
        private async Task<bool> ReleaseDeferredLoginMutexCaseAsync(long testCaseId, string runBatchGuid)
        {
            try
            {
                // 1. 查询 RunHistory
                var listResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
                {
                    TestCaseId = testCaseId,
                    RunStatus = new List<TestCaseRunStatus> { TestCaseRunStatus.Deferred },
                    DeferredReason = LoginMutexReleaseLogic.DeferredReasonLoginMutex
                });

                var runHistory = listResult?.Data?.FirstOrDefault(rh =>
                    rh.RunStatus == TestCaseRunStatus.Deferred &&
                    string.Equals(rh.DeferredReason, LoginMutexReleaseLogic.DeferredReasonLoginMutex, StringComparison.Ordinal));

                if (runHistory == null)
                {
                    // 状态已被其他流程修改（如定时任务已释放），跳过
                    LogHelper.Info($"[LoginMutexTrigger] TestCaseId={testCaseId} no Deferred(LoginMutex) record found, skipping");
                    return false;
                }

                // 2. 状态转换：Deferred → NoStart + 清空 DeferredReason
                runHistory.RunStatus = TestCaseRunStatus.NoStart;
                runHistory.DeferredReason = null;
                await _runHistoryBLL.SaveForm(runHistory);

                // 3. 入队（通过回调或 TestCaseEnqueueService）
                await EnqueueReleasedCaseAsync(runHistory);

                LogHelper.Info($"[LoginMutexTrigger] TestCaseId={testCaseId} RunHistoryId={runHistory.Id} " +
                              "Deferred(LoginMutex) → NoStart, enqueued");

                await SaveDebugInfoAsync(testCaseId, runBatchGuid, runHistory.SuiteId,
                    $"LoginMutexTrigger: Released Deferred(LoginMutex) → NoStart, enqueued. RunHistoryId={runHistory.Id}");

                return true;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[LoginMutexTrigger] Failed to release TestCaseId={testCaseId}: {ex.Message}", ex);
                await SaveDebugInfoAsync(testCaseId, runBatchGuid, 0,
                    $"LoginMutexTrigger: Release FAILED. Error={ex.Message}");
                return false;
            }
        }

        /// <summary>
        /// 入队已释放的 case。
        /// 生产环境：通过 TestCaseEnqueueService.EnqueueTestCaseAsync 入队。
        /// 测试环境：通过 _enqueueCallback 注入。
        /// </summary>
        private async Task EnqueueReleasedCaseAsync(TestCaseRunHistoryEntity runHistory)
        {
            if (_enqueueCallback != null)
            {
                var req = new EnqueueTestCaseRequest
                {
                    TestCaseId = runHistory.TestCaseId,
                    SuiteId = runHistory.SuiteId,
                    EnvironmentId = runHistory.EnvironmentId,
                    RunBatchGuid = runHistory.RunBatchGuid,
                    ForceExecution = true,
                    TargetRunStatus = TestCaseRunStatus.NoStart
                };
                await _enqueueCallback(req);
                return;
            }

            // 生产环境：直接调用 TestCaseEnqueueService
            var enqueueService = new TestCaseEnqueueService(new DependencyResolverService(new TestCaseVariableService()));
            var request = new EnqueueTestCaseRequest
            {
                TestCaseId = runHistory.TestCaseId,
                SuiteId = runHistory.SuiteId,
                EnvironmentId = runHistory.EnvironmentId,
                RunBatchGuid = runHistory.RunBatchGuid,
                ForceExecution = true,
                TargetRunStatus = TestCaseRunStatus.NoStart
            };
            await enqueueService.EnqueueTestCaseAsync(request);
        }

        /// <summary>
        /// 安全查询后继节点（带异常保护）。
        /// </summary>
        private TestCaseLoginMutexChainEntity GetSuccessorSafely(long currentTestCaseId, string runBatchGuid)
        {
            try
            {
                // BLL 方法是异步的，这里通过 .Result 同步等待
                // 注意：仅在纯逻辑层调用，且 LoginMutexReleaseLogic 是同步的
                return _chainBLL.GetSuccessorAsync(currentTestCaseId, runBatchGuid).GetAwaiter().GetResult();
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[LoginMutexTrigger] GetSuccessorSafely failed for TestCaseId={currentTestCaseId}: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// 安全查询 RunHistory（带异常保护）。
        /// </summary>
        private TestCaseRunHistoryEntity GetRunHistorySafely(long testCaseId)
        {
            try
            {
                var listResult = _runHistoryBLL.GetList(new TestCaseRunHistoryParam
                {
                    TestCaseId = testCaseId
                }).GetAwaiter().GetResult();

                // 返回最新的一条（按 Id 降序）
                return listResult?.Data?.OrderByDescending(rh => rh.Id).FirstOrDefault();
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[LoginMutexTrigger] GetRunHistorySafely failed for TestCaseId={testCaseId}: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// 保存 DebugInfo（带异常保护，不影响主流程）。
        /// </summary>
        private async Task SaveDebugInfoAsync(long testCaseId, string runBatchGuid, long suiteId, string message)
        {
            try
            {
                await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                {
                    new DebugInfoEntry
                    {
                        TestCaseId = testCaseId,
                        Category = "LoginMutex",
                        Severity = (int)DebugInfoSeverity.Info,
                        Message = message
                    }
                }, runBatchGuid);
            }
            catch { /* DebugInfo 失败不影响主流程 */ }
        }

        /// <summary>
        /// 强制释放卡住的 Deferred(LoginMutex) case（定时安全网）。
        ///
        /// 触发场景（Spec v1.3 §3 Phase P3）：
        /// - 事件驱动是主路径（case 完成立即释放，0 延迟）
        /// - 本方法处理 case 崩溃/进程重启等异常场景：
        ///   Deferred(LoginMutex) 状态停留超过 TimeoutMinutes（默认 30 分钟）
        ///
        /// 算法：
        /// 1. 查询所有 Deferred(LoginMutex) 的 RunHistory
        /// 2. 按 BaseModifyTime 过滤：停留在该状态超过 timeoutMinutes 的视为"卡住"
        /// 3. 对每个卡住的 case：Deferred → NoStart + 清空 DeferredReason + 入队
        ///
        /// 注意：本方法不遍历链表（事件驱动已处理链表遍历），只做单点强制释放。
        /// </summary>
        /// <param name="timeoutMinutes">超时阈值（分钟），超过此时间视为卡住</param>
        /// <returns>强制释放的 TestCaseId 列表</returns>
        public virtual async Task<List<long>> ForceReleaseStaleAsync(int timeoutMinutes)
        {
            var released = new List<long>();

            try
            {
                // 1. 查询所有 Deferred(LoginMutex) 的 RunHistory
                var listResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
                {
                    RunStatus = new List<TestCaseRunStatus> { TestCaseRunStatus.Deferred },
                    DeferredReason = LoginMutexReleaseLogic.DeferredReasonLoginMutex
                });

                var staleCases = listResult?.Data;
                if (staleCases == null || staleCases.Count == 0)
                {
                    return released;
                }

                // 2. 过滤卡住的 case（BaseModifyTime 距今超过 timeoutMinutes）
                var threshold = DateTime.Now.AddMinutes(-timeoutMinutes);
                var stale = staleCases.Where(rh =>
                    rh.BaseModifyTime.HasValue && rh.BaseModifyTime.Value < threshold).ToList();

                if (stale.Count == 0)
                {
                    return released;
                }

                LogHelper.Warn($"[LoginMutexTrigger] ForceRelease: found {stale.Count} stale " +
                              $"Deferred(LoginMutex) cases (threshold={threshold:yyyy-MM-dd HH:mm:ss}, " +
                              $"timeoutMinutes={timeoutMinutes})");

                // 3. 强制释放每个卡住的 case
                foreach (var runHistory in stale)
                {
                    try
                    {
                        runHistory.RunStatus = TestCaseRunStatus.NoStart;
                        runHistory.DeferredReason = null;
                        await _runHistoryBLL.SaveForm(runHistory);

                        await EnqueueReleasedCaseAsync(runHistory);

                        released.Add(runHistory.TestCaseId);

                        LogHelper.Info($"[LoginMutexTrigger] ForceRelease: TestCaseId={runHistory.TestCaseId} " +
                                      $"RunHistoryId={runHistory.Id} Deferred(LoginMutex, since={runHistory.BaseModifyTime:yyyy-MM-dd HH:mm:ss}) " +
                                      $"→ NoStart, enqueued");

                        await SaveDebugInfoAsync(runHistory.TestCaseId, runHistory.RunBatchGuid, runHistory.SuiteId,
                            $"LoginMutexTrigger: ForceRelease stale case (stuck since {runHistory.BaseModifyTime:yyyy-MM-dd HH:mm:ss}, " +
                            $"exceeded {timeoutMinutes} min). Deferred(LoginMutex) → NoStart, enqueued.");
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error($"[LoginMutexTrigger] ForceRelease FAILED for TestCaseId={runHistory.TestCaseId}: {ex.Message}", ex);
                    }
                }

                LogHelper.Info($"[LoginMutexTrigger] ForceRelease complete: released {released.Count} stale cases");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[LoginMutexTrigger] ForceReleaseStaleAsync error: {ex.Message}", ex);
            }

            return released;
        }

        /// <summary>
        /// 查询指定 batch 的登录互斥链可视化数据（前端展示用）。
        ///
        /// 返回数据结构：
        /// - 按 LoginKey 分组
        /// - 每组按 ChainOrder 排序的 case 列表
        /// - 每个 case 包含 TestCaseId、RunHistory 状态、RunResult、PredecessorTestCaseId
        /// </summary>
        /// <param name="runBatchGuid">Batch 标识</param>
        /// <returns>分组后的链表数据</returns>
        public virtual async Task<List<LoginMutexChainView>> GetChainAsync(string runBatchGuid)
        {
            if (string.IsNullOrEmpty(runBatchGuid))
            {
                return new List<LoginMutexChainView>();
            }

            // 1. 查询该 batch 的所有链表记录
            var chains = await _chainBLL.GetBatchChainsAsync(runBatchGuid);
            if (chains == null || chains.Count == 0)
            {
                return new List<LoginMutexChainView>();
            }

            // 2. 按 LoginKey 分组，按 ChainOrder 排序
            var groups = chains
                .GroupBy(c => c.LoginKey)
                .Select(g => new LoginMutexChainView
                {
                    LoginKey = g.Key,
                    RunBatchGuid = runBatchGuid,
                    Cases = g.OrderBy(c => c.ChainOrder).Select(c => new LoginMutexChainCaseView
                    {
                        TestCaseId = c.TestCaseId,
                        PredecessorTestCaseId = c.PredecessorTestCaseId,
                        ChainOrder = c.ChainOrder
                    }).ToList()
                })
                .ToList();

            // 3. 填充 RunHistory 状态
            foreach (var group in groups)
            {
                foreach (var chainCase in group.Cases)
                {
                    try
                    {
                        var listResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
                        {
                            TestCaseId = chainCase.TestCaseId
                        });

                        var runHistory = listResult?.Data?
                            .Where(rh => rh.RunBatchGuid == runBatchGuid)
                            .OrderByDescending(rh => rh.Id)
                            .FirstOrDefault();

                        if (runHistory != null)
                        {
                            chainCase.RunStatus = runHistory.RunStatus;
                            chainCase.RunResult = runHistory.RunResult;
                            chainCase.DeferredReason = runHistory.DeferredReason;
                            chainCase.TestName = runHistory.TestName;
                            chainCase.RunHistoryId = runHistory.Id;
                        }
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error($"[LoginMutexTrigger] GetChainAsync: failed to load RunHistory " +
                                      $"for TestCaseId={chainCase.TestCaseId}: {ex.Message}");
                    }
                }
            }

            return groups;
        }
    }

    /// <summary>
    /// 登录互斥链可视化数据（前端展示用）。
    /// </summary>
    public class LoginMutexChainView
    {
        /// <summary>LoginKey (RoleId)</summary>
        public string LoginKey { get; set; }

        /// <summary>Batch 标识</summary>
        public string RunBatchGuid { get; set; }

        /// <summary>该 LoginKey 下的 case 列表（按 ChainOrder 排序）</summary>
        public List<LoginMutexChainCaseView> Cases { get; set; } = new();
    }

    /// <summary>
    /// 链表中单个 case 的展示数据。
    /// </summary>
    public class LoginMutexChainCaseView
    {
        public long TestCaseId { get; set; }
        public long? PredecessorTestCaseId { get; set; }
        public int ChainOrder { get; set; }
        public long? RunHistoryId { get; set; }
        public string TestName { get; set; }
        public TestCaseRunStatus RunStatus { get; set; }
        public TestCaseRunResult RunResult { get; set; }
        public string DeferredReason { get; set; }
    }
}
