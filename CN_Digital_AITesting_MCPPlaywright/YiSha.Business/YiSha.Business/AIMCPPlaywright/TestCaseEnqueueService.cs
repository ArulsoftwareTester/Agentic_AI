using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.Business.AIMCPPlaywright
{
    public class EnqueueTestCaseRequest
    {
        public long TestCaseId { get; set; }
        public long EnvironmentId { get; set; }
        public long SuiteId { get; set; }
        public ScreenNameEnum ScreenName { get; set; } = ScreenNameEnum.Single;
        public int? Priority { get; set; }
        public string RunGuid { get; set; }
        public bool IsRunFromStart { get; set; }
        public string RunBatchGuid { get; set; }
        public bool ForceExecution { get; set; }

        /// <summary>
        /// P6 (autojob-and-queue-redesign/spec.md v1.1.2):
        /// Internal-only flag. When true, allows UpdateExistingRunHistoryAsync
        /// to force-reset an in-flight Running row (calls CleanupCurrentRunningAsync
        /// + CaseReentryLockRegistry.ReleaseRunLock before overwriting fields).
        ///
        /// Permission gate: CLI/batch-run API paths MUST leave this as false.
        /// The ONLY legitimate caller that may set this to true is
        /// TestCaseResetRunningService (P6.1 admin endpoint), which performs its
        /// own operator-role authorization check.
        ///
        /// Default: false — re-enqueueing a Running row without this flag returns
        /// Tag=0, Message="Case is currently Running; pass ResetActiveRun=true
        /// to force-reset".
        /// </summary>
        public bool ResetActiveRun { get; set; }

        public int? StaleThresholdMinutes { get; set; }
        public bool AllowNoStartUpdate { get; set; }
        public bool CleanCurrentRunning { get; set; }
        public bool CleanLockRecords { get; set; }
        public string VariableContracts { get; set; }
        public bool AutoGenerateVariableContracts { get; set; }
        public List<TestCaseSteps> TestStepsForVariableContracts { get; set; }
        public List<TestCaseSteps> TestStepComplete { get; set; }
        public string TestStepCompleteEncoded { get; set; }
        public List<string> ReferenceTestCaseIds { get; set; }
        public bool ResetRunTimes { get; set; }
        /// <summary>
        /// Target run status for enqueue. Determines the initial state written to RunHistory.
        /// - NoStart (default): AutoJob can immediately consume and execute.
        /// - Deferred: Case has upstream dependencies; must wait for upstream to complete
        ///   before DownstreamTriggerService releases it to NoStart.
        ///   This prevents AutoJob from picking up dependent cases before their inputs are ready.
        /// </summary>
        public TestCaseRunStatus TargetRunStatus { get; set; } = TestCaseRunStatus.NoStart;
    }

    public class EnqueueTestCaseResult
    {
        public int Tag { get; set; }
        public string Message { get; set; }
        public string RunHistoryId { get; set; }
        public long TestCaseId { get; set; }
        public bool IsNewlyCreated { get; set; }
        public TestCaseRunHistoryEntity RunHistoryEntity { get; set; }
    }

    public class BatchEnqueueResult
    {
        public string BatchRunId { get; set; }
        public List<EnqueueTestCaseResult> Results { get; set; }
        public int TotalEnqueued { get; set; }
        public int TotalFailed { get; set; }
        /// <summary>P5.4-M2: 预期入队总数（requests.Count 去重后）</summary>
        public int ExpectedCount { get; set; }
        /// <summary>P5.4-M2: 实际 DB 写入记录数（校验用）</summary>
        public int ActualEnqueuedCount { get; set; }
        /// <summary>P5.4-M2: 入队差异原因（如 "expected=73, actual=46"）</summary>
        public string EnqueueMismatchReason { get; set; }
    }

    public class TestCaseEnqueueService
    {
        private static readonly ConcurrentDictionary<string, DependencyResolveResult> _batchDependencyMetadata = new();
        private static readonly ConcurrentDictionary<string, DateTime> _metadataTimestamps = new();

        // ======= 两级并发控制 =======
        private static readonly SemaphoreSlim _globalThrottle = new(16);
        private static readonly ConcurrentDictionary<long, SemaphoreSlim> _roleThrottles = new();
        private static readonly int _maxPerRole = 5;
        // ======= 两级并发控制结束 =======

        private readonly TestCaseRunHistoryEntityBLL _runHistoryBLL = new();
        private readonly TestCaseBLL _testCaseBLL = new TestCaseBLL();
        private readonly TestCaseVariableBLL _testCaseVariableBLL = new TestCaseVariableBLL();
        private readonly TestCaseCurrentRunningBLL _currentRunningBLL = new TestCaseCurrentRunningBLL();
        private readonly TestCaseReferenceBLL _testCaseReferenceBLL = new TestCaseReferenceBLL();
        private readonly ExecutionTraceBLL _executionTraceBLL = new ExecutionTraceBLL();
        private readonly DebugInfoBLL _debugInfoBLL = new DebugInfoBLL();
        private readonly TestCaseRunResultBLL _runResultBLL = new TestCaseRunResultBLL();
        private readonly DependencyResolverService _dependencyResolverService;
        private readonly IBatchLockProcessor _batchLockProcessor = new BatchLockProcessor();
        private readonly TestCaseLoginMutexChainBLL _loginMutexChainBLL = new TestCaseLoginMutexChainBLL();

        public TestCaseEnqueueService(DependencyResolverService dependencyResolverService)
        {
            _dependencyResolverService = dependencyResolverService ?? throw new ArgumentNullException(nameof(dependencyResolverService));
        }

        public async Task<BatchEnqueueResult> EnqueueTestCaseBatchAsync(List<EnqueueTestCaseRequest> requests, long suiteId)
        {
            // Deduplicate by TestCaseId — keep first occurrence
            var seenIds = new HashSet<long>();
            requests = requests.Where(r => seenIds.Add(r.TestCaseId)).ToList();

            var batchRunId = Guid.NewGuid().ToString();

            // 1. 构建调度计划（依赖解析由 DependencyResolverService 完成）
            var schedule = await BuildExecutionScheduleAsync(requests, suiteId);

            if (schedule.HasCircularDependency)
            {
                LogHelper.Warn($"[Enqueue] Circular dependency in SuiteId={suiteId}, Path={schedule.CircularDependencyPath}. Proceeding with auto-broken cycles.");
            }

            var resolveResult = await _dependencyResolverService.ResolveDependencies(suiteId);
            _batchDependencyMetadata[batchRunId] = resolveResult;
            _metadataTimestamps[batchRunId] = DateTime.Now;

            // 2. 持久化依赖边到DB（供 DownstreamTrigger 使用）— 仅本批选中的 case
            var batchTestCaseIds = new HashSet<long>(requests.Select(r => r.TestCaseId));
            await PersistDependencyEdgesAsync(batchRunId, resolveResult, batchTestCaseIds);

            // 3. 入队：独立case → NoStart，依赖case → Deferred
            var results = new ConcurrentBag<EnqueueTestCaseResult>();

            await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> {
                new DebugInfoEntry { Category = "Dependency", Severity = (int)DebugInfoSeverity.Info, Message = $"EnqueueBatch: SuiteId={suiteId}, IndependentCases={schedule.IndependentCases.Count}, DependentCases={schedule.OrderedDependentCases.Count}" }
            }, batchRunId);

            // 3a. 独立case：通过 EnqueueWithLoginMutexAsync 入队
            //   - LoginMutex 启用：同 RoleId 串行（首个 NoStart，其余 Deferred(LoginMutex)）
            //   - LoginMutex 禁用：所有独立 case NoStart（现有行为）
            await EnqueueWithLoginMutexAsync(schedule.IndependentCases, suiteId, batchRunId, results);

            // 3b. 依赖case：标记为 Deferred，等待上游完成触发
            // P5.4-M1: 每个 case 的入队 lambda 包裹 try-catch，确保 Task.WhenAll 永不抛异常
            var dependentTasks = schedule.OrderedDependentCases.Select(async req =>
            {
                try
                {
                    req.ForceExecution = false; // P6: rely on Running guard + DetermineIfCanUpdate
                    req.RunBatchGuid = batchRunId;
                    req.TargetRunStatus = TestCaseRunStatus.Deferred;

                    await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> {
                        new DebugInfoEntry { TestCaseId = req.TestCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Info, Message = $"Dependent: TestCaseId={req.TestCaseId}, TargetRunStatus=Deferred" }
                    }, batchRunId);

                    var result = await EnqueueTestCaseAsync(req);
                    if (result.Tag == 1)
                    {
                        LogHelper.Info($"[Enqueue] TestCaseId={req.TestCaseId} set to Deferred, waiting for upstream");
                    }
                    results.Add(result);
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"[Enqueue] TestCaseId={req.TestCaseId} 入队异常（Dependent）: {ex.Message}", ex);
                    results.Add(new EnqueueTestCaseResult
                    {
                        Tag = 0,
                        Message = $"Enqueue exception (Dependent): {ex.Message}",
                        TestCaseId = req.TestCaseId
                    });
                }
            });

            await Task.WhenAll(dependentTasks);

            var resultList = results.ToList();
            var expectedCount = requests.Count;
            var actualEnqueued = resultList.Count(r => r.Tag == 1);

            // P5.4-M2: 入队后校验 expected vs actual
            string mismatchReason = null;
            if (actualEnqueued != expectedCount)
            {
                mismatchReason = $"expected={expectedCount}, actual={actualEnqueued}, failed={resultList.Count(r => r.Tag == 0)}";
                LogHelper.Warn($"[Enqueue] BatchRunId={batchRunId} 入队不一致: {mismatchReason}");

                try
                {
                    var failedDetails = resultList
                        .Where(r => r.Tag == 0)
                        .Select(r => $"TestCaseId={r.TestCaseId}: {r.Message}")
                        .Take(5);
                    await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                    {
                        new DebugInfoEntry
                        {
                            Category = "Enqueue",
                            Severity = (int)DebugInfoSeverity.Warn,
                            Message = $"BatchEnqueue mismatch: {mismatchReason}. Failures: {string.Join("; ", failedDetails)}"
                        }
                    }, batchRunId);
                }
                catch (Exception) { }
            }

            return new BatchEnqueueResult
            {
                BatchRunId = batchRunId,
                Results = resultList,
                TotalEnqueued = actualEnqueued,
                TotalFailed = resultList.Count(r => r.Tag == 0),
                ExpectedCount = expectedCount,
                ActualEnqueuedCount = actualEnqueued,
                EnqueueMismatchReason = mismatchReason
            };
        }

        /// <summary>
        /// 入队独立 case，支持 Login Mutex 调度。
        ///
        /// 行为：
        /// - LoginMutex 禁用（默认）：所有独立 case 标记为 NoStart，并行执行（现有行为）
        /// - LoginMutex 启用：按 RoleId 分组
        ///   - 多元素组：首个 NoStart，其余 Deferred(LoginMutex)，持久化链表
        ///   - 单元素组 / 无 RoleId：NoStart（无互斥需要）
        ///
        /// Rollback：设置 LoginMutex.Enabled = false，行为与现状完全一致。
        /// </summary>
        private async Task EnqueueWithLoginMutexAsync(
            List<EnqueueTestCaseRequest> independentCases,
            long suiteId,
            string batchRunId,
            ConcurrentBag<EnqueueTestCaseResult> results)
        {
            var loginMutexEnabled = await ResolveLoginMutexEnabledAsync(suiteId);

            if (!loginMutexEnabled || independentCases == null || independentCases.Count == 0)
            {
                // 现有行为：所有独立 case 标记为 NoStart，并行入队
                // P5.4-M1: 每个 case 的入队 lambda 包裹 try-catch，确保 Task.WhenAll 永不抛异常
                var tasks = (independentCases ?? new List<EnqueueTestCaseRequest>()).Select(async req =>
                {
                    try
                    {
                        req.ForceExecution = false; // P6: rely on Running guard + DetermineIfCanUpdate
                        req.RunBatchGuid = batchRunId;
                        req.TargetRunStatus = TestCaseRunStatus.NoStart;

                        await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> {
                            new DebugInfoEntry { TestCaseId = req.TestCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Info, Message = $"Independent: TestCaseId={req.TestCaseId}, TargetRunStatus=NoStart" }
                        }, batchRunId);

                        var result = await EnqueueTestCaseAsync(req);
                        results.Add(result);
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error($"[Enqueue] TestCaseId={req.TestCaseId} 入队异常（Independent）: {ex.Message}", ex);
                        results.Add(new EnqueueTestCaseResult
                        {
                            Tag = 0,
                            Message = $"Enqueue exception (Independent): {ex.Message}",
                            TestCaseId = req.TestCaseId
                        });
                    }
                });
                await Task.WhenAll(tasks);
                return;
            }

            // LoginMutex 启用：按 RoleId 分组
            // 1. 批量查询 TestCaseEntity 获取 RoleId
            var testCaseIds = independentCases.Select(r => r.TestCaseId).Distinct().ToList();
            var roleIdMap = await BuildLoginKeyMapAsync(testCaseIds);

            // 2. 纯逻辑分组（可单元测试）
            var grouping = LoginMutexGroupingLogic.GroupByLoginKey(
                independentCases,
                testCaseId => roleIdMap.TryGetValue(testCaseId, out var roleId) ? roleId : null);

            LogHelper.Info($"[Enqueue][LoginMutex] SuiteId={suiteId}, BatchRunId={batchRunId}, " +
                          $"StandaloneCases={grouping.StandaloneCases.Count}, MutexGroups={grouping.MutexGroups.Count}, " +
                          $"TotalCasesInMutex={grouping.MutexGroups.Sum(g => g.Cases.Count)}");

            // 3. 持久化互斥链表（仅多元素组）
            await PersistLoginMutexChainsAsync(grouping, suiteId, batchRunId, roleIdMap);

            // 4. 入队：独立 case NoStart + 互斥组首个 NoStart + 其余 Deferred(LoginMutex)
            var enqueueTasks = new List<Task>();

            // 4a. 独立 case（无 RoleId 或单元素组）：NoStart
            foreach (var req in grouping.StandaloneCases)
            {
                enqueueTasks.Add(Task.Run(async () =>
                {
                    req.ForceExecution = false; // P6: rely on Running guard + DetermineIfCanUpdate
                    req.RunBatchGuid = batchRunId;
                    req.TargetRunStatus = TestCaseRunStatus.NoStart;

                    await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> {
                        new DebugInfoEntry { TestCaseId = req.TestCaseId, Category = "LoginMutex", Severity = (int)DebugInfoSeverity.Info, Message = $"Standalone: TestCaseId={req.TestCaseId}, TargetRunStatus=NoStart" }
                    }, batchRunId);

                    var result = await EnqueueTestCaseAsync(req);
                    results.Add(result);
                }));
            }

            // 4b. 互斥组：首个 NoStart，其余 Deferred(LoginMutex)
            foreach (var group in grouping.MutexGroups)
            {
                for (int i = 0; i < group.Cases.Count; i++)
                {
                    var req = group.Cases[i];
                    var isFirst = (i == 0);
                    var chainOrder = i;
                    // P-Fix-MutexClosureCapture (2026-09-22): capture the
                    // predecessor Id into a local BEFORE Task.Run. The lambda
                    // below previously evaluated group.Cases[i-1] at execution
                    // time — a for-loop variable is shared across iterations, so
                    // by then i == Cases.Count and EVERY node logged the LAST
                    // case as its predecessor (the last node logged ITSELF).
                    // Cosmetic (DebugInfo only, chain rows are built
                    // synchronously) but it corrupted diagnostic evidence.
                    var predecessorTestCaseId = isFirst ? 0 : group.Cases[i - 1].TestCaseId;

                    enqueueTasks.Add(Task.Run(async () =>
                    {
                        try
                        {
                            req.ForceExecution = false; // P6: rely on Running guard + DetermineIfCanUpdate
                            req.RunBatchGuid = batchRunId;
                            req.TargetRunStatus = isFirst ? TestCaseRunStatus.NoStart : TestCaseRunStatus.Deferred;

                            await _debugInfoBLL.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry> {
                                new DebugInfoEntry {
                                    TestCaseId = req.TestCaseId,
                                    Category = "LoginMutex",
                                    Severity = (int)DebugInfoSeverity.Info,
                                    Message = $"MutexGroup: LoginKey={group.LoginKey}, ChainOrder={chainOrder}, TargetRunStatus={req.TargetRunStatus}" +
                                              (isFirst ? "" : $", PredecessorTestCaseId={predecessorTestCaseId}")
                                }
                            }, batchRunId);

                            var result = await EnqueueTestCaseAsync(req);

                            // 写入 DeferredReason 到 RunHistory（Deferred(LoginMutex)）
                            if (result.Tag == 1 && !isFirst && result.RunHistoryEntity != null)
                            {
                                result.RunHistoryEntity.DeferredReason = LoginMutexReleaseLogic.DeferredReasonLoginMutex;
                                await _runHistoryBLL.SaveForm(result.RunHistoryEntity);
                                LogHelper.Info($"[Enqueue][LoginMutex] TestCaseId={req.TestCaseId} set to Deferred(LoginMutex), " +
                                              $"LoginKey={group.LoginKey}, ChainOrder={chainOrder}, waiting for predecessor");
                            }

                            results.Add(result);
                        }
                        catch (Exception ex)
                        {
                            LogHelper.Error($"[Enqueue] TestCaseId={req.TestCaseId} 入队异常（LoginMutex）: {ex.Message}", ex);
                            results.Add(new EnqueueTestCaseResult
                            {
                                Tag = 0,
                                Message = $"Enqueue exception (LoginMutex): {ex.Message}",
                                TestCaseId = req.TestCaseId
                            });
                        }
                    }));
                }
            }

            await Task.WhenAll(enqueueTasks);
        }

        /// <summary>
        /// 解析 LoginMutex 是否启用 — Suite 级覆盖全局配置。
        ///
        /// 优先级（Spec P5 灰度发布）：
        /// 1. Suite.EnableLoginMutex != null → 使用 Suite 级配置（强制启用/禁用）
        /// 2. 否则 → 使用全局 LoginMutexConfig.Enabled
        ///
        /// 用例：
        /// - 全局 false + Suite true → 该 Suite 启用（灰度验证）
        /// - 全局 true + Suite false → 该 Suite 禁用（紧急回滚单 Suite）
        /// - 全局 true + Suite null → 该 Suite 启用（默认跟随全局）
        /// </summary>
        private async Task<bool> ResolveLoginMutexEnabledAsync(long suiteId)
        {
            var globalEnabled = GlobalContext.FeatureConfig?.LoginMutex?.Enabled ?? false;

            if (suiteId <= 0) return globalEnabled;

            try
            {
                var suiteBLL = new SuiteBLL();
                var suiteResult = await suiteBLL.GetEntity(suiteId);
                var suite = suiteResult?.Data;
                if (suite?.EnableLoginMutex.HasValue == true)
                {
                    var suiteEnabled = suite.EnableLoginMutex.Value;
                    if (suiteEnabled != globalEnabled)
                    {
                        LogHelper.Info($"[Enqueue][LoginMutex] SuiteId={suiteId} override: " +
                                      $"global={globalEnabled}, suite={suiteEnabled} → using suite config");
                    }
                    return ResolveLoginMutexEnabled(globalEnabled, suite.EnableLoginMutex);
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Enqueue][LoginMutex] ResolveLoginMutexEnabledAsync failed for SuiteId={suiteId}: {ex.Message}", ex);
                // 查询失败时回退到全局配置（安全降级，不会阻塞入队）
            }
            return globalEnabled;
        }

        /// <summary>
        /// 纯逻辑：根据全局配置和 Suite 级覆盖，决定 LoginMutex 是否启用。
        /// 提取为静态方法以便单元测试（不依赖 DB / DI）。
        ///
        /// 决策矩阵（Spec P5 验证项）：
        /// | globalEnabled | suiteOverride | result  | 场景           |
        /// |---------------|---------------|---------|----------------|
        /// | false         | null          | false   | 现有行为       |
        /// | true          | null          | true    | 全量启用       |
        /// | false         | true          | true    | 灰度验证       |
        /// | true          | false         | false   | 紧急回滚单Suite|
        /// </summary>
        public static bool ResolveLoginMutexEnabled(bool globalEnabled, bool? suiteOverride)
        {
            return suiteOverride ?? globalEnabled;
        }

        /// <summary>
        /// 批量查询 TestCaseEntity，构建 TestCaseId → RoleId 映射。
        /// </summary>
        private async Task<Dictionary<long, string>> BuildLoginKeyMapAsync(List<long> testCaseIds)
        {
            var map = new Dictionary<long, string>();
            if (testCaseIds == null || testCaseIds.Count == 0) return map;

            try
            {
                var param = new TestCaseListParam
                {
                    TestCaseIds = testCaseIds.Select(id => id.ToString()).ToList()
                };
                var tdata = await _testCaseBLL.GetList(param);
                var entities = tdata?.Data;
                if (entities != null)
                {
                    foreach (var entity in entities)
                    {
                        if (entity?.Id.HasValue == true && !string.IsNullOrWhiteSpace(entity.RoleId))
                        {
                            map[entity.Id.Value] = entity.RoleId;
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Enqueue][LoginMutex] BuildLoginKeyMapAsync failed: {ex.Message}", ex);
                // 失败时返回空 map — 所有 case 退化为无 RoleId，按独立 case 处理（安全降级）
            }
            return map;
        }

        /// <summary>
        /// 持久化 LoginMutex 链表 — 仅多元素组（互斥关系）才写入。
        /// 单元素组的 case 不需要链表记录，直接 NoStart。
        /// </summary>
        private async Task PersistLoginMutexChainsAsync(
            LoginMutexGroupingResult grouping,
            long suiteId,
            string batchRunId,
            Dictionary<long, string> roleIdMap)
        {
            try
            {
                var chains = new List<TestCaseLoginMutexChainEntity>();

                foreach (var group in grouping.MutexGroups)
                {
                    if (group.Cases.Count < 2) continue;

                    // 查询首个 case 的 ProjectId（用于 denormalized 查询）
                    long projectId = 0;
                    try
                    {
                        var firstEntity = await _testCaseBLL.GetEntity(group.Cases[0].TestCaseId);
                        if (firstEntity?.Data != null)
                        {
                            projectId = firstEntity.Data.ProjectId;
                        }
                    }
                    catch { /* 查询失败时 ProjectId=0，不影响链表功能 */ }

                    for (int i = 0; i < group.Cases.Count; i++)
                    {
                        var chain = new TestCaseLoginMutexChainEntity
                        {
                            ProjectId = projectId,
                            SuiteId = suiteId,
                            RunBatchGuid = batchRunId,
                            TestCaseId = group.Cases[i].TestCaseId,
                            PredecessorTestCaseId = i == 0 ? 0 : group.Cases[i - 1].TestCaseId,
                            ChainOrder = i,
                            LoginKey = group.LoginKey
                        };
                        // P-Fix-MutexChainSilentUpdate (2026-09-22): do NOT call
                        // chain.Create() here. SaveChainAsync → SaveForm branches on
                        // entity.Id > 0: a pre-assigned snowflake Id routed the
                        // entity into the UPDATE branch, which updated a
                        // non-existent row (0 rows affected, no exception) — so
                        // TestCaseLoginMutexChain stayed EMPTY forever and the
                        // event-driven release could never find a successor.
                        // Leaving Id=0 lets SaveForm take the Create+Insert branch.
                        chains.Add(chain);
                    }
                }

                if (chains.Count > 0)
                {
                    await _loginMutexChainBLL.SaveChainAsync(chains);
                    LogHelper.Info($"[Enqueue][LoginMutex] Persisted {chains.Count} chain nodes for BatchRunId={batchRunId}, " +
                                  $"Groups={grouping.MutexGroups.Count}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Enqueue][LoginMutex] PersistLoginMutexChainsAsync failed: {ex.Message}", ex);
                // 持久化失败不影响入队 — 释放逻辑会通过事件驱动查找 successor
                // 即使链表丢失，定时兜底任务会强制释放超时 Deferred(LoginMutex)
            }
        }

        /// <summary>
        /// 构建本批范围内的依赖边 — 下游与上游均须在本批选中的 case 集合中。
        /// </summary>
        internal static List<TestCaseDependencyEdge> BuildBatchScopedDependencyEdges(
            string batchRunId,
            DependencyResolveResult resolveResult,
            IReadOnlySet<long> batchTestCaseIds)
        {
            var edges = new List<TestCaseDependencyEdge>();
            if (resolveResult?.Dependencies == null || batchTestCaseIds == null || batchTestCaseIds.Count == 0)
                return edges;

            foreach (var depInfo in resolveResult.Dependencies)
            {
                if (!batchTestCaseIds.Contains(depInfo.TestCaseId))
                    continue;

                if (depInfo.Dependencies == null)
                    continue;

                foreach (var upstream in depInfo.Dependencies)
                {
                    if (!batchTestCaseIds.Contains(upstream.TestCaseId))
                        continue;

                    edges.Add(new TestCaseDependencyEdge
                    {
                        RunBatchGuid = batchRunId,
                        TestCaseId = depInfo.TestCaseId,
                        UpstreamCaseId = upstream.TestCaseId,
                        IsResolved = false
                    });
                }
            }

            return edges;
        }

        /// <summary>
        /// 持久化依赖边 — 供 DownstreamTrigger 查询上游是否全部完成
        /// </summary>
        private async Task PersistDependencyEdgesAsync(
            string batchRunId,
            DependencyResolveResult resolveResult,
            IReadOnlySet<long> batchTestCaseIds)
        {
            if (resolveResult?.Dependencies == null || !resolveResult.Dependencies.Any())
                return;

            try
            {
                var edges = BuildBatchScopedDependencyEdges(batchRunId, resolveResult, batchTestCaseIds);

                if (edges.Any())
                {
                    var dependencyBLL = new TestCaseDependencyBLL();
                    await dependencyBLL.SaveBatchAsync(edges);
                    LogHelper.Info($"[Enqueue] Persisted {edges.Count} dependency edges for batch {batchRunId} (scoped to {batchTestCaseIds.Count} selected cases)");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Enqueue] PersistDependencyEdges failed: {ex.Message}", ex);
            }
        }

        /// <summary>
        /// 构建调度计划 — 依赖解析在此完成，调度器只消费结果
        /// </summary>
        private async Task<ExecutionSchedule> BuildExecutionScheduleAsync(List<EnqueueTestCaseRequest> requests, long suiteId)
        {
            var schedule = new ExecutionSchedule();

            try
            {
                var resolveResult = await _dependencyResolverService.ResolveDependencies(suiteId);
                schedule.HasCircularDependency = resolveResult.HasCircularDependency;
                schedule.CircularDependencyPath = resolveResult.CyclePath;

                if (resolveResult.Dependencies == null || !resolveResult.Dependencies.Any())
                {
                    LogHelper.Warn($"[Enqueue] SuiteId={suiteId} resolveResult.Dependencies is empty! All cases will run as Independent (NoStart). Total requests: {requests.Count}");
                    schedule.IndependentCases = requests;
                    return schedule;
                }

                LogHelper.Info($"[Enqueue] SuiteId={suiteId} resolveResult: ExecutionOrder=[{string.Join(", ", resolveResult.ExecutionOrder)}], Dependencies count={resolveResult.Dependencies.Count}, HasCircular={resolveResult.HasCircularDependency}");

                // 有依赖的case ID集合
                var dependentCaseIds = new HashSet<long>();
                foreach (var depInfo in resolveResult.Dependencies)
                {
                    if (depInfo.Dependencies != null && depInfo.Dependencies.Any())
                    {
                        dependentCaseIds.Add(depInfo.TestCaseId);
                        LogHelper.Info($"[Enqueue] DependentCase: TestCaseId={depInfo.TestCaseId} depends on [{string.Join(", ", depInfo.Dependencies.Select(d => $"TestCaseId={d.TestCaseId}(var={d.VariableName})"))}]");
                    }
                    else
                    {
                        LogHelper.Info($"[Enqueue] IndependentCase (no deps): TestCaseId={depInfo.TestCaseId}");
                    }
                }

                LogHelper.Info($"[Enqueue] SuiteId={suiteId} dependentCaseIds count={dependentCaseIds.Count}, total cases={requests.Count}");

                var requestMap = requests.Where(r => r.TestCaseId > 0).ToDictionary(r => r.TestCaseId);

                // 独立case：无依赖，全部并行
                schedule.IndependentCases = requests.Where(r => !dependentCaseIds.Contains(r.TestCaseId)).ToList();

                LogHelper.Info($"[Enqueue] SuiteId={suiteId} IndependentCases count={schedule.IndependentCases.Count}, TestCaseIds=[{string.Join(", ", schedule.IndependentCases.Select(r => r.TestCaseId))}]");

                // 依赖case：按拓扑序排列，串行执行
                foreach (var testCaseId in resolveResult.ExecutionOrder)
                {
                    if (dependentCaseIds.Contains(testCaseId) && requestMap.TryGetValue(testCaseId, out var req))
                    {
                        schedule.OrderedDependentCases.Add(req);
                        requestMap.Remove(testCaseId);
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Enqueue] BuildExecutionSchedule failed, fallback to all-parallel. Error: {ex.Message}", ex);
                schedule.IndependentCases = requests;
            }

            return schedule;
        }

        public static DependencyResolveResult GetBatchDependencyMetadata(string batchRunId)
        {
            _batchDependencyMetadata.TryGetValue(batchRunId, out var result);
            return result;
        }

        public static void ClearBatchDependencyMetadata(string batchRunId)
        {
            _batchDependencyMetadata.TryRemove(batchRunId, out _);
            _metadataTimestamps.TryRemove(batchRunId, out _);
        }

        public static void CleanupOldMetadata()
        {
            var cutoff = DateTime.Now.AddMinutes(-30);
            var expiredKeys = _metadataTimestamps
                .Where(kvp => kvp.Value < cutoff)
                .Select(kvp => kvp.Key)
                .ToList();

            foreach (var key in expiredKeys)
            {
                _batchDependencyMetadata.TryRemove(key, out _);
                _metadataTimestamps.TryRemove(key, out _);
            }
        }

        public async Task<EnqueueTestCaseResult> EnqueueTestCaseAsync(EnqueueTestCaseRequest request)
        {
            if (request.EnvironmentId <= 0)
            {
                return new EnqueueTestCaseResult
                {
                    Tag = 0,
                    Message = $"Invalid EnvironmentId: {request.EnvironmentId}. An environment must be specified.",
                    TestCaseId = request.TestCaseId
                };
            }

            var activeRun = await CheckActiveRunAsync(request.TestCaseId, request.EnvironmentId, request.SuiteId);
            if (activeRun != null && !(request.ForceExecution && request.CleanCurrentRunning))
            {
                LogHelper.Warn($"Enqueue: TestCaseId={request.TestCaseId} has active RunGuid={activeRun.RunGuid}, rejecting duplicate submission");
                return new EnqueueTestCaseResult
                {
                    Tag = 0,
                    Message = "This test case is currently running. Please try again later.",
                    TestCaseId = request.TestCaseId
                };
            }
            if (activeRun != null && request.ForceExecution && request.CleanCurrentRunning)
            {
                LogHelper.Info($"[Enqueue] TestCaseId={request.TestCaseId} has active run but ForceExecution+CleanCurrentRunning, will cleanup and re-enqueue");
            }

            await SaveVariableContractsAsync(request);

            // 按 TestCaseId + EnvironmentId + SuiteId 三元组查找已有记录
            // 不同 Suite / 不同 Environment 各自维护独立的 RunHistory，互不干扰
            // 按 BaseModifyTime DESC 排序取最新记录（RunHistory 是复用 Update 的，BaseCreateTime 不变）
            TestCaseRunHistoryEntity existingItem = null;
            if (request.SuiteId > 0)
            {
                var suiteSpecificList = await _runHistoryBLL.GetList(
                    new TestCaseRunHistoryParam
                    {
                        TestCaseId = request.TestCaseId,
                        EnvironmentId = request.EnvironmentId,
                        SuiteId = request.SuiteId
                    });
                existingItem = suiteSpecificList.Data.OrderByDescending(x => x.BaseModifyTime).FirstOrDefault();
            }
            else
            {
                // SuiteId 未传时（边缘场景）按 TestCaseId + EnvironmentId 查找
                var testCaseHistoryList = await _runHistoryBLL.GetList(
                    new TestCaseRunHistoryParam
                    {
                        TestCaseId = request.TestCaseId,
                        EnvironmentId = request.EnvironmentId
                    });
                existingItem = testCaseHistoryList.Data.OrderByDescending(x => x.BaseModifyTime).FirstOrDefault();
            }

            if (existingItem == null)
            {
                return await CreateNewRunHistoryAsync(request);
            }

            var canUpdate = DetermineIfCanUpdate(existingItem, request);
            if (!canUpdate.Allowed)
            {
                return new EnqueueTestCaseResult
                {
                    Tag = 0,
                    Message = canUpdate.Reason,
                    TestCaseId = request.TestCaseId
                };
            }

            // 跨 batch 并发保护已由 CheckActiveRunAsync 按三元组（TestCaseId+EnvironmentId+SuiteId）处理
            // 不同 Suite / 不同 Environment 各自独立，无需额外跨环境检测

            return await UpdateExistingRunHistoryAsync(existingItem, request);
        }

        private (bool Allowed, string Reason) DetermineIfCanUpdate(
            TestCaseRunHistoryEntity existing,
            EnqueueTestCaseRequest request)
        {
            // P6: ResetActiveRun bypasses the Running-state check here so that
            // UpdateExistingRunHistoryAsync's Running guard can handle the
            // force-reset path (CleanupCurrentRunningAsync + ReleaseRunLock).
            if (request.ForceExecution || request.ResetActiveRun)
                return (true, null);

            if (existing.RunStatus == TestCaseRunStatus.NoRun
                || existing.RunStatus == TestCaseRunStatus.Finished)
                return (true, null);

            if (existing.RunStatus == TestCaseRunStatus.NoStart && request.AllowNoStartUpdate)
                return (true, null);

            if ((existing.RunStatus == TestCaseRunStatus.NoStart
                 || existing.RunStatus == TestCaseRunStatus.Running)
                && request.StaleThresholdMinutes.HasValue)
            {
                var staleThreshold = DateTime.Now.AddMinutes(-request.StaleThresholdMinutes.Value);
                bool isStale = existing.BaseModifyTime.HasValue
                               && existing.BaseModifyTime.Value < staleThreshold;
                if (isStale)
                    return (true, null);
            }

            return (false, "测试案例正在运行，请勿重复提交！");
        }

        private async Task SaveVariableContractsAsync(EnqueueTestCaseRequest request)
        {
            if (request.SuiteId <= 0)
                return;

            if (string.IsNullOrEmpty(request.VariableContracts) && !request.AutoGenerateVariableContracts)
                return;

            List<TestCaseSteps> steps = request.TestStepsForVariableContracts;
            if (steps == null)
            {
                steps = await _testCaseVariableBLL.DecodeStepsFromDbAsync(request.TestCaseId);
            }

            await _testCaseVariableBLL.SaveVariableContractsFromStepsAsync(
                request.TestCaseId,
                request.SuiteId,
                steps,
                request.VariableContracts ?? "",
                autoGenerate: request.AutoGenerateVariableContracts);
        }

        private async Task<EnqueueTestCaseResult> CreateNewRunHistoryAsync(EnqueueTestCaseRequest request)
        {
            var testCaseEntity = await _testCaseBLL.GetEntity(request.TestCaseId);
            if (testCaseEntity.Data == null)
            {
                return new EnqueueTestCaseResult
                {
                    Tag = 0,
                    Message = "Test case not found",
                    TestCaseId = request.TestCaseId
                };
            }

            await CleanupTraceAndDebugInfoAsync(
                request.TestCaseId, request.SuiteId, request.EnvironmentId);

            /* Run from start: 首次运行（无 RunHistory）也需清理 lock 记录
             * 与 UpdateExistingRunHistoryAsync 保持一致，确保 Run from start 语义 */
            if (request.CleanLockRecords)
            {
                var tempItem = new TestCaseRunHistoryEntity
                {
                    TestCaseId = request.TestCaseId,
                    SuiteId = request.SuiteId,
                    EnvironmentId = request.EnvironmentId
                };
                await CleanupLockRecordsAsync(tempItem);
                await CleanupVariableContractsAsync(tempItem);
            }

            string testStepCompleteEncoded = ResolveTestStepCompleteEncoded(request);

            var runHistoryEntity = RunHistoryFactory.CreateFromTestCaseEntity(
                testCaseEntity.Data,
                request.EnvironmentId,
                request.SuiteId,
                request.ScreenName,
                testStepCompleteEncoded);

            if (request.Priority.HasValue)
                runHistoryEntity.Priority = request.Priority.Value;
            runHistoryEntity.IsRunFromStart = request.IsRunFromStart;
            if (!string.IsNullOrEmpty(request.RunBatchGuid))
                runHistoryEntity.RunBatchGuid = request.RunBatchGuid;
            runHistoryEntity.RunGuid = Guid.NewGuid().ToString();
            /* P-Fix-LogicalRunGuidInherit: 新建 RunHistory 时从该 case 上一次 RunHistory 继承 LogicalRunGuid。
             * 原因：LogicalRunGuid 是"用例身份"稳定标识，同一 case 多次 run 应保持不变，
             *       这样跨 run 查询历史 RunResult（如 GenPhase_TestScript）才能找到上一次的记录。
             * 之前每次 CreateNew 都 Guid.NewGuid()，导致跨 run 查询失效（GenPhase_TestScript 永远 null）。
             * 此处只覆盖（非空才覆盖），不影响 RunHistoryFactory 已生成的兜底值。
             *
             * C1-Fix: 继承查询必须按 (TestCaseId + EnvironmentId + SuiteId) 三元组过滤，
             * 否则同 TestCaseId 跨 Suite 会共享同一 LogicalRunGuid，违反"三元组稳定不变"契约，
             * 导致跨 Suite 复用错误的 GenPhase_TestScript。
             * 与 existingItem 查询（L685-694）的过滤条件保持一致。 */
            var previousRunHistory = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
            {
                TestCaseId = request.TestCaseId,
                EnvironmentId = request.EnvironmentId,
                SuiteId = request.SuiteId
            });
            var previousWithLogical = previousRunHistory.Data
                ?.Where(r => !string.IsNullOrEmpty(r.LogicalRunGuid))
                .OrderByDescending(r => r.Id)
                .FirstOrDefault();
            if (previousWithLogical != null)
            {
                runHistoryEntity.LogicalRunGuid = previousWithLogical.LogicalRunGuid;
                LogHelper.Info($"[Enqueue] Inherit LogicalRunGuid from previous RunHistory: TestCaseId={request.TestCaseId}, PreviousRunHistoryId={previousWithLogical.Id}, LogicalRunGuid={runHistoryEntity.LogicalRunGuid}");
            }
            // Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
            // LogicalRunGuid 已在 RunHistoryFactory 中生成，这里不覆盖。RunGuid 每次 run 变化。
            // Use TargetRunStatus from request: NoStart for independent, Deferred for dependent.
            // Must be set here (not after SaveForm) to prevent AutoJob from consuming Deferred cases.
            runHistoryEntity.RunStatus = request.TargetRunStatus;

            await _debugInfoBLL.SaveDebugInfoAsync(request.SuiteId, new List<DebugInfoEntry> {
                new DebugInfoEntry { TestCaseId = request.TestCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Info, Message = $"CreateNew: TestCaseId={request.TestCaseId}, TargetRunStatus={request.TargetRunStatus}, RunBatchGuid={request.RunBatchGuid}" }
            }, request.RunBatchGuid);

            var saveResult = await _runHistoryBLL.SaveForm(runHistoryEntity);

            return new EnqueueTestCaseResult
            {
                Tag = saveResult.Tag,
                Message = saveResult.Message,
                RunHistoryId = saveResult.Data,
                TestCaseId = request.TestCaseId,
                IsNewlyCreated = true,
                RunHistoryEntity = runHistoryEntity
            };
        }

        private async Task<EnqueueTestCaseResult> UpdateExistingRunHistoryAsync(
            TestCaseRunHistoryEntity item,
            EnqueueTestCaseRequest request)
        {
            // P6: Running-state guard — prevent overwriting an in-flight Running row
            // unless the caller explicitly passes ResetActiveRun=true (admin single-case
            // reset via TestCaseResetRunningService) OR ForceExecution=true (batch run
            // cascade-cleanup via CliRunBLL.TriggerBatchRunAsync with TriggerType=manual).
            //
            // Audit trail distinguishes the two sources:
            //   - [ResetActiveRun]   = admin single-case force-reset (P6.1 endpoint)
            //   - [ForceExecution]   = batch run cascade-cleanup (manual trigger)
            if (item.RunStatus == TestCaseRunStatus.Running)
            {
                if (!request.ResetActiveRun && !request.ForceExecution)
                {
                    LogHelper.Warn($"[Reuse] TestCaseId={item.TestCaseId} is Running; rejecting re-enqueue without ResetActiveRun or ForceExecution");
                    return new EnqueueTestCaseResult
                    {
                        Tag = 0,
                        Message = "Case is currently Running; pass ResetActiveRun=true (admin reset) or ForceExecution=true (batch cascade) to force-reset",
                        TestCaseId = item.TestCaseId
                    };
                }
                // Audit log: distinguish admin single-case reset vs batch cascade cleanup
                string resetSource = request.ResetActiveRun ? "ResetActiveRun(admin)" : "ForceExecution(batch-cascade)";
                LogHelper.Warn($"[Reuse] {resetSource}; clearing in-flight run for TestCaseId={item.TestCaseId}");
                await CleanupCurrentRunningAsync(item);
                CaseReentryLockRegistry.ReleaseRunLock(item.TestCaseId, item.EnvironmentId, item.SuiteId);
            }

            // P6: Idempotent NoStart→NoStart path — if both existing and target are
            // NoStart, skip the unconditional overwrite of RunResult/StartRunTime/
            // EndRunTime/LastStepTime/PostResult (they are already in the desired state).
            // Only refresh RunBatchGuid, TestStepComplete, TestCaseDetail, etc.
            //
            // ForceExecution and ResetActiveRun both disable idempotency (force-reset
            // always wipes run-state fields, even if existing is NoStart).
            bool isIdempotentNoStart = item.RunStatus == TestCaseRunStatus.NoStart
                                    && request.TargetRunStatus == TestCaseRunStatus.NoStart
                                    && !request.ResetActiveRun
                                    && !request.ForceExecution;

            if (request.CleanCurrentRunning && !isIdempotentNoStart)
            {
                await CleanupCurrentRunningAsync(item);
            }

            if (request.CleanLockRecords)
            {
                await CleanupLockRecordsAsync(item);
                await CleanupVariableContractsAsync(item);
            }

            await CleanupTraceAndDebugInfoAsync(
                item.TestCaseId, item.SuiteId, item.EnvironmentId, item.RunGuid);

            // Use TargetRunStatus from request: NoStart for independent cases, Deferred for dependent cases.
            // This is the single source of truth — avoids the race condition where we first write NoStart
            // then try to change it to Deferred (AutoJob might consume it in between).
            var oldRunStatus = item.RunStatus;
            var oldRunResult = item.RunResult;
            item.RunStatus = request.TargetRunStatus;

            await _debugInfoBLL.SaveDebugInfoAsync(request.SuiteId, new List<DebugInfoEntry> {
                new DebugInfoEntry { TestCaseId = request.TestCaseId, Category = "Dependency", Severity = (int)DebugInfoSeverity.Info, Message = $"UpdateExisting: TestCaseId={request.TestCaseId}, TargetRunStatus={request.TargetRunStatus}, RunBatchGuid={request.RunBatchGuid}, Idempotent={isIdempotentNoStart}" }
            }, request.RunBatchGuid);

            // P6: Idempotent NoStart→NoStart path — skip clearing run-state fields
            // (they are already in the desired state). This prevents LastStepTime
            // from being wiped when a re-enqueue lands on an already-NoStart row.
            if (!isIdempotentNoStart)
            {
                item.RunResult = TestCaseRunResult.NotRun;
                item.PostResult = null;
                item.StartRunTime = null;
                item.EndRunTime = null;
                item.LastStepTime = null;
                /* P-Fix-DeferredReasonResidue (2026-08-31): clear DeferredReason on re-enqueue.
                 * A reused RunHistory previously enqueued as Deferred(LoginMutex)/Deferred(dependency)
                 * kept its DeferredReason forever — nothing else clears it. Residue matters because
                 * LoginMutexTriggerService.ReleaseDeferredLoginMutexCaseAsync matches rows by
                 * DeferredReason == "LoginMutex"; a stale value could cause false matches on the
                 * next run. Cleared together with the other run-state fields on the force-reset path. */
                item.DeferredReason = null;
            }
            else
            {
                LogHelper.Info($"[Reuse] Idempotent NoStart→NoStart: TestCaseId={item.TestCaseId}, preserving RunResult/StartRunTime/EndRunTime/LastStepTime/PostResult");
            }
            /* Spec: single-owner-session-lifecycle/spec.md Change 5
             * RunGuid is NO LONGER regenerated when reusing an existing RunHistory record.
             * Reason: Python session_pool[runGuid] is keyed by RunGuid. Regenerating it
             * creates a mismatch — the new runGuid's session hasn't been created yet,
             * while the old runGuid's session may still be in Python's pool.
             * RunGuid now remains stable for the lifetime of a RunHistory record.
             * Only "Run From Start" (creating a NEW RunHistory) generates a new RunGuid. */
            LogHelper.Info($"Reset reused RunHistory Id={item.Id}, old status={oldRunStatus}/{oldRunResult} → {item.RunStatus}/{item.RunResult}");
            // Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
            // LogicalRunGuid 保留不变（按三元组稳定的"用例身份"标识）。
            // 旧数据可能为 null（migration 前的记录），首次 update 时回填 NewGuid。
            if (string.IsNullOrEmpty(item.LogicalRunGuid))
            {
                item.LogicalRunGuid = Guid.NewGuid().ToString();
                LogHelper.Info($"[Enqueue] Backfill LogicalRunGuid for old RunHistory: Id={item.Id}, TestCaseId={item.TestCaseId}, LogicalRunGuid={item.LogicalRunGuid}");
            }

            /* Run Standard 时（CleanLockRecords=false）：Lock 表记录不删除，
             * 但要把 RunGuid 更新成新 run 的值，使 Lock 表与 RunHistory 的 RunGuid 保持一致。
             * 依据：LogicalRunGuid 按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变。
             * 场景：TestCaseService.GetTestScriptByRunGuid 用 runHistory.RunGuid 查 Lock 表，
             *   如果 Lock 表 RunGuid 没更新，会查不到记录。 */
            if (!request.CleanLockRecords && !string.IsNullOrEmpty(item.LogicalRunGuid))
            {
                try
                {
                    var lockService = new LockTestCaseQueryService();
                    int updated = await lockService.UpdateRunGuidByLogicalRunGuidAsync(item.LogicalRunGuid, item.RunGuid);
                    LogHelper.Info($"[Enqueue] Update Lock RunGuid by LogicalRunGuid: TestCaseId={item.TestCaseId}, LogicalRunGuid={item.LogicalRunGuid}, NewRunGuid={item.RunGuid}, updated={updated}");
                }
                catch (Exception lockEx)
                {
                    LogHelper.Error($"[Enqueue] Update Lock RunGuid failed: TestCaseId={item.TestCaseId}, {lockEx.Message}");
                }
            }

            if (request.Priority.HasValue)
                item.Priority = request.Priority.Value;
            item.IsRunFromStart = request.IsRunFromStart;
            if (!string.IsNullOrEmpty(request.RunBatchGuid))
                item.RunBatchGuid = request.RunBatchGuid;
            item.IsMonitor = false;

            item.ScreenName = request.ScreenName;

            if (request.SuiteId > 0)
                item.SuiteId = request.SuiteId;

            /* P-Fix-EnvBackfill: backfill EnvironmentId when reusing RunHistory.
             * Root cause: a small number of historical RunHistory records (created on 2026-07-14)
             * have EnvironmentId=0 in DB. The strict triple-query (testCaseId+environmentId+suiteId)
             * in TestCaseRunHistoryEntityService.GetEntity cannot match these records, so the API
             * returns RunGuid=null and the frontend spinner spins forever.
             * Fix: when request carries a valid EnvironmentId, always sync it onto the reused
             * RunHistory so historical Env=0 records self-heal on next Run Standard. */
            if (request.EnvironmentId > 0)
                item.EnvironmentId = request.EnvironmentId;

            if (request.ResetRunTimes)
            {
                item.BaseCreateTime = DateTime.Now;
                item.EndRunTime = null;
            }

            string testStepCompleteEncoded = ResolveTestStepCompleteEncoded(request);
            if (!string.IsNullOrEmpty(testStepCompleteEncoded))
            {
                /* 始终更新 TestStepComplete — 前端传入了最新步骤数据，
                 * 无论上次 IsLockQuery 状态如何，本次入队都应使用最新步骤 */
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                item.TestStepComplete = testStepCompleteEncoded;
#pragma warning restore CS0618
            }

            var tcEntity = await _testCaseBLL.GetEntity(request.TestCaseId);
            if (tcEntity.Data != null)
            {
                /* Tier B: 不再用 Case.IsLockQuery 覆盖 Suite 级 RunHistory.IsLockQuery。
                 * Run From Start 清锁后显式置 false；否则保留本 Suite RH 已有标记。 */
                if (request.CleanLockRecords)
                {
                    item.IsLockQuery = false;
                }

                /* 同步 TestCaseDetail from TestCaseEntity — 防止 RunHistory 保留旧的被污染数据
                 * 根因: WriteBack 曾将 TestStepComplete 反生成的 TestCaseDetail 覆盖到 TestCaseEntity，
                 *       之后用户手动修复了 TestCaseEntity.TestCaseDetail，但 RunHistory.TestCaseDetail 未同步，
                 *       导致 Run From Start 时 OpenAI 收到旧的被污染输入，每次产生相同的"幻觉"。
                 * 修复: 每次复用 RunHistory 时，从 TestCaseEntity 同步最新的 TestCaseDetail */
                item.TestCaseDetail = tcEntity.Data.TestCaseDetail;
                item.ExpectedResult = tcEntity.Data.ExpectedResult;
                item.Preconditions = tcEntity.Data.Preconditions;

                /* P-Fix-TSCFallback: When request doesn't carry TestStepComplete (e.g. RunFromStart
                 * batch run skips pre-standardize), fall back to TestCaseEntity.TestStepComplete.
                 * Root cause: 85% of RunHistory records had empty TSC because ResolveTestStepCompleteEncoded
                 * returned null and there was no fallback. This caused Orchestrator to have no structured
                 * steps → case fails or uses stale TestCaseDetail.
                 * Evidence: 53/62 runs in 3h had empty TSC, 98% case failure rate. */
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                if (string.IsNullOrEmpty(item.TestStepComplete) && !string.IsNullOrEmpty(tcEntity.Data.TestStepComplete))
                {
                    item.TestStepComplete = tcEntity.Data.TestStepComplete;
                }
#pragma warning restore CS0618

                if (string.IsNullOrEmpty(item.TestStepCompleteParameter)
                    && !string.IsNullOrEmpty(tcEntity.Data.TestStepCompleteParameter))
                {
                    item.TestStepCompleteParameter = tcEntity.Data.TestStepCompleteParameter;
                }
            }

            await _runHistoryBLL.SaveForm(item);

            if (request.ReferenceTestCaseIds != null && request.ReferenceTestCaseIds.Count > 0)
            {
                foreach (var referenceId in request.ReferenceTestCaseIds)
                {
                    await _testCaseReferenceBLL.SaveForm(new TestCaseReferenceEntity
                    {
                        TestCaseId = item.Id.Value,
                        ReferenceTestCaseId = referenceId.ParseToLong()
                    });
                }
            }

            return new EnqueueTestCaseResult
            {
                Tag = 1,
                Message = "操作成功",
                RunHistoryId = item.Id.ParseToString(),
                TestCaseId = item.TestCaseId,
                IsNewlyCreated = false,
                RunHistoryEntity = item
            };
        }

        private string ResolveTestStepCompleteEncoded(EnqueueTestCaseRequest request)
        {
            if (!string.IsNullOrEmpty(request.TestStepCompleteEncoded))
                return request.TestStepCompleteEncoded;

            if (request.TestStepComplete != null && request.TestStepComplete.Count > 0)
            {
                var testStepEntity = new TestStepEntity { steps = request.TestStepComplete };
                return SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(testStepEntity));
            }

            return null;
        }

        private async Task CleanupCurrentRunningAsync(TestCaseRunHistoryEntity item)
        {
            var currentExec = await _currentRunningBLL.GetList(
                new TestCaseCurrentRunningListParam
                {
                    TestCaseId = item.TestCaseId,
                    EnvironmentId = item.EnvironmentId,
                    SuiteId = item.SuiteId
                });
            if (currentExec?.Data != null)
            {
                foreach (var curr in currentExec.Data)
                {
                    await _currentRunningBLL.DeleteForm(curr.Id.ToString());
                }
            }
        }

        private async Task CleanupLockRecordsAsync(TestCaseRunHistoryEntity item)
        {
            try
            {
                await _batchLockProcessor.CleanupForRunFromStartAsync(
                    item.TestCaseId,
                    item.SuiteId,
                    item.EnvironmentId.ToString());
                LogHelper.Info($"测试用例 {item.TestCaseId} Run From Start 清理锁定记录完成");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"测试用例 {item.TestCaseId} Run From Start 清理锁定记录失败: {ex.Message}", ex);
            }
        }

        private async Task CleanupVariableContractsAsync(TestCaseRunHistoryEntity item)
        {
            try
            {
                var testCaseVariableBLL = new TestCaseVariableBLL();
                var variables = await testCaseVariableBLL.GetByTestCaseId(item.TestCaseId, item.SuiteId);
                if (variables?.Data != null)
                {
                    // Run From Start 只重置 ResolvedValue（保留 OriginalValue 和 ContractType）
                    // 这样 PreprocessAsync 能读到变量契约定义并重新计算 ResolvedValue
                    // GenPhase 也能读到变量契约做变量替换
                    int resetCount = 0;
                    foreach (var v in variables.Data)
                    {
                        if (!string.IsNullOrEmpty(v.ResolvedValue) || v.ResolvedValueVersion > 0)
                        {
                            v.ResolvedValue = null;
                            v.ResolvedValueVersion = 0;
                            v.ResolvedValueSource = 0;
                            await testCaseVariableBLL.SaveForm(v);
                            resetCount++;
                        }
                    }
                    LogHelper.Info($"测试用例 {item.TestCaseId} Run From Start 重置变量契约 ResolvedValue 完成，重置 {resetCount} 条（保留 {variables.Data.Count()} 条契约定义）");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"测试用例 {item.TestCaseId} Run From Start 清理变量契约失败: {ex.Message}", ex);
            }
        }

        private async Task CleanupTraceAndDebugInfoAsync(
            long testCaseId, long suiteId, long environmentId, string runGuid = null)
        {
            try
            {
                await _executionTraceBLL.DeleteByTestCaseAndSuiteAsync(testCaseId, suiteId);
                /* P-Fix-TraceCleanupByRunGuid: RunGuid 在 RunHistory 复用时保持稳定
                 * （MCPPlaywright-RunGuid-Stability-Spec.md Option C，Python session_pool 按
                 * RunGuid 键控）。历史波次的 trace 可能带着 SuiteId=0（写入期 SuiteId 漂移），
                 * 上面的 TestCaseId+SuiteId 清理永远匹配不上，导致 trace 面板同一 RunGuid
                 * 显示多波旧步骤。按 RunGuid 再清一次，对 SuiteId 漂移免疫。 */
                await _executionTraceBLL.DeleteByRunGuidAsync(runGuid);
                await _debugInfoBLL.ClearTestCaseDebugInfoAsync(testCaseId, suiteId);
                /* P-Fix-DebugCleanupByRunGuid: DebugInfo rows written with drifted
                 * SuiteId (e.g. SuiteId=0) are never matched by the TestCaseId+SuiteId
                 * cleanup above, so GetRunDebugInfoByGuid keeps serving stale rows
                 * from earlier waves and the AI Analysis Evidence Chain repeats the
                 * same failure narrative run after run. Clean by RunGuid, immune to
                 * SuiteId drift — mirrors P-Fix-TraceCleanupByRunGuid. */
                await _debugInfoBLL.ClearDebugInfoByRunGuidAsync(runGuid);
                await CleanupOldRunResultsAsync(testCaseId, suiteId, environmentId);
                LogHelper.Info($"测试用例 {testCaseId} SuiteId={suiteId} 清理旧 Trace/Debug/RunResult 信息完成");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"测试用例 {testCaseId} SuiteId={suiteId} 清理旧 Trace/Debug/RunResult 信息失败: {ex.Message}", ex);
            }
        }

        private async Task CleanupOldRunResultsAsync(
            long testCaseId, long suiteId, long environmentId)
        {
            try
            {
                var runResultService = new TestCaseRunResultService();
                int deleted = await runResultService.DeleteByScopeAsync(
                    suiteId, testCaseId, environmentId);
                if (deleted > 0)
                {
                    LogHelper.Info(
                        $"清理 SuiteId={suiteId} TestCaseId={testCaseId} " +
                        $"EnvironmentId={environmentId} 的旧 RunResult 记录 {deleted} 条");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"清理 SuiteId={suiteId} TestCaseId={testCaseId} " +
                    $"EnvironmentId={environmentId} 的旧 RunResult 记录失败: {ex.Message}", ex);
            }
        }

        /// <summary>
        /// 检查同一 TestCaseId + EnvironmentId + SuiteId 三元组下是否有活跃的 run。
        /// 不同 Suite 之间可以并发 run 同一 case（各自独立的 RunHistory），互不阻塞。
        /// </summary>
        private async Task<TestCaseRunHistoryEntity> CheckActiveRunAsync(long testCaseId, long environmentId, long suiteId)
        {
            var param = new TestCaseRunHistoryParam
            {
                TestCaseId = testCaseId,
                EnvironmentId = environmentId
            };
            if (suiteId > 0)
            {
                param.SuiteId = suiteId;
            }
            var list = await _runHistoryBLL.GetList(param);
            return list?.Data?.FirstOrDefault(item =>
                item.RunStatus != TestCaseRunStatus.Finished
                && item.RunStatus != TestCaseRunStatus.NoRun);
        }
    }
}
