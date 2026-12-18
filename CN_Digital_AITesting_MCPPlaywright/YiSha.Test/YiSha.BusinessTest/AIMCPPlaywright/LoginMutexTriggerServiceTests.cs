using FluentAssertions;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// LoginMutexTriggerService 单元测试。
    ///
    /// 由于 LoginMutexTriggerService 依赖 BLL（数据库），无法直接单元测试。
    /// 通过测试构造函数注入 mock BLL 和 enqueue callback 实现可测试性。
    ///
    /// 测试目标（Spec v1.3 §3 Phase P2）：
    /// 1. 正常释放：后继 Deferred(LoginMutex) → NoStart + 入队
    /// 2. 链表断裂自愈：跳过异常节点继续找下一个
    /// 3. 不级联失败：前序失败也释放后继
    /// 4. 成环检测：MaxIterationsExceeded=true，不释放任何 case
    /// 5. 空入参（无 RunBatchGuid）：跳过释放
    /// 6. 状态已被修改：跳过释放（防并发问题）
    /// </summary>
    [TestFixture]
    public class LoginMutexTriggerServiceTests
    {
        #region Test Doubles

        /// <summary>
        /// Mock TestCaseLoginMutexChainBLL — 通过继承重写 GetSuccessorAsync。
        /// </summary>
        private class MockChainBLL : TestCaseLoginMutexChainBLL
        {
            private readonly Dictionary<long, TestCaseLoginMutexChainEntity> _successorMap;

            public MockChainBLL(Dictionary<long, TestCaseLoginMutexChainEntity> successorMap)
            {
                _successorMap = successorMap ?? new Dictionary<long, TestCaseLoginMutexChainEntity>();
            }

            public override Task<TestCaseLoginMutexChainEntity> GetSuccessorAsync(
                long currentTestCaseId, string runBatchGuid)
            {
                _successorMap.TryGetValue(currentTestCaseId, out var successor);
                return Task.FromResult(successor);
            }

            /// <summary>
            /// 默认返回空列表（子类可重写提供数据）。
            /// </summary>
            public override Task<List<TestCaseLoginMutexChainEntity>> GetBatchChainsAsync(string runBatchGuid)
            {
                return Task.FromResult(new List<TestCaseLoginMutexChainEntity>());
            }
        }

        /// <summary>
        /// Mock TestCaseRunHistoryEntityBLL — 通过继承重写 GetList 和 SaveForm。
        /// </summary>
        private class MockRunHistoryBLL : TestCaseRunHistoryEntityBLL
        {
            private readonly Dictionary<long, TestCaseRunHistoryEntity> _runHistoryMap;
            public List<long> SavedTestCaseIds { get; } = new();
            public List<TestCaseRunHistoryEntity> SavedEntities { get; } = new();

            public MockRunHistoryBLL(Dictionary<long, TestCaseRunHistoryEntity> runHistoryMap)
            {
                _runHistoryMap = runHistoryMap ?? new Dictionary<long, TestCaseRunHistoryEntity>();
            }

            public override Task<TData<List<TestCaseRunHistoryEntity>>> GetList(TestCaseRunHistoryParam param)
            {
                var data = new TData<List<TestCaseRunHistoryEntity>>();
                var list = new List<TestCaseRunHistoryEntity>();

                IEnumerable<TestCaseRunHistoryEntity> source = _runHistoryMap.Values;

                // 按 TestCaseId 过滤（若指定）
                if (param?.TestCaseId != null && param.TestCaseId > 0)
                {
                    source = source.Where(rh => rh.TestCaseId == param.TestCaseId.Value);
                }

                // 按 RunStatus 过滤（若指定）
                if (param?.RunStatus != null && param.RunStatus.Any())
                {
                    source = source.Where(rh => param.RunStatus.Contains(rh.RunStatus));
                }

                // 按 DeferredReason 过滤（若指定）
                if (param != null && !string.IsNullOrEmpty(param.DeferredReason))
                {
                    source = source.Where(rh => string.Equals(rh.DeferredReason, param.DeferredReason, StringComparison.Ordinal));
                }

                list = source.ToList();
                data.Data = list;
                return Task.FromResult(data);
            }

            public override Task<TData<string>> SaveForm(TestCaseRunHistoryEntity entity)
            {
                SavedTestCaseIds.Add(entity.TestCaseId);
                SavedEntities.Add(entity);
                // 更新 map 以反映状态变更
                _runHistoryMap[entity.TestCaseId] = entity;
                var result = new TData<string> { Data = entity.Id?.ToString(), Tag = 1 };
                return Task.FromResult(result);
            }
        }

        #endregion

        #region Helpers

        private static TestCaseLoginMutexChainEntity MakeChain(
            long testCaseId, long predecessorId)
        {
            return new TestCaseLoginMutexChainEntity
            {
                Id = testCaseId,
                TestCaseId = testCaseId,
                PredecessorTestCaseId = predecessorId,
                ChainOrder = 0,
                LoginKey = "roleA",
                RunBatchGuid = "batch-001"
            };
        }

        private static TestCaseRunHistoryEntity MakeRunHistory(
            long testCaseId, TestCaseRunStatus status, string deferredReason = null)
        {
            return new TestCaseRunHistoryEntity
            {
                Id = testCaseId,
                TestCaseId = testCaseId,
                RunStatus = status,
                DeferredReason = deferredReason,
                RunBatchGuid = "batch-001",
                SuiteId = 1,
                EnvironmentId = 1
            };
        }

        private static LoginMutexTriggerService CreateService(
            MockChainBLL chainBLL,
            MockRunHistoryBLL runHistoryBLL,
            List<long> enqueuedTestCaseIds = null)
        {
            enqueuedTestCaseIds ??= new List<long>();
            return new LoginMutexTriggerService(
                chainBLL,
                runHistoryBLL,
                enqueueCallback: req =>
                {
                    enqueuedTestCaseIds.Add(req.TestCaseId);
                    return Task.FromResult(new EnqueueTestCaseResult { Tag = 1, TestCaseId = req.TestCaseId });
                });
        }

        #endregion

        #region 1. 正常释放

        [Test]
        public async Task OnCaseCompletedAsync_DeferredLoginMutex_ReleasesAndEnqueues()
        {
            // Arrange: 101 → 102 (Deferred LoginMutex)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Deferred, "LoginMutex")
            };
            var chainBLL = new MockChainBLL(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(chainBLL, runHistoryBLL, enqueuedIds);

            // Act
            var result = await service.OnCaseCompletedAsync(101, "batch-001", upstreamSuccess: true);

            // Assert
            result.ReleasedTestCaseIds.Should().ContainSingle().Which.Should().Be(102);
            runHistoryBLL.SavedEntities.Should().ContainSingle();
            runHistoryBLL.SavedEntities[0].RunStatus.Should().Be(TestCaseRunStatus.NoStart);
            runHistoryBLL.SavedEntities[0].DeferredReason.Should().BeNull();
            enqueuedIds.Should().ContainSingle().Which.Should().Be(102);
        }

        #endregion

        #region 2. 链表断裂自愈

        [Test]
        public async Task OnCaseCompletedAsync_BrokenNodeInMiddle_SkipsAndReleasesNext()
        {
            // Arrange: 101 → 102 (NoStart 异常) → 103 (Deferred LoginMutex)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101),
                [102] = MakeChain(103, predecessorId: 102)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.NoStart),  // 异常
                [103] = MakeRunHistory(103, TestCaseRunStatus.Deferred, "LoginMutex")
            };
            var chainBLL = new MockChainBLL(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(chainBLL, runHistoryBLL, enqueuedIds);

            // Act
            var result = await service.OnCaseCompletedAsync(101, "batch-001");

            // Assert
            result.ReleasedTestCaseIds.Should().ContainSingle().Which.Should().Be(103);
            result.Breaks.Should().ContainSingle().Which.TestCaseId.Should().Be(102);
            enqueuedIds.Should().ContainSingle().Which.Should().Be(103);
        }

        #endregion

        #region 3. 不级联失败

        [Test]
        public async Task OnCaseCompletedAsync_UpstreamFailed_StillReleasesSuccessor()
        {
            // Arrange: 前序失败，但后继 Deferred(LoginMutex) 仍然释放
            // （因为前序 session 已注销，后继可重新登录）
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [201] = MakeChain(202, predecessorId: 201)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [202] = MakeRunHistory(202, TestCaseRunStatus.Deferred, "LoginMutex")
            };
            var chainBLL = new MockChainBLL(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(chainBLL, runHistoryBLL, enqueuedIds);

            // Act: upstreamSuccess=false（前序失败）
            var result = await service.OnCaseCompletedAsync(201, "batch-001", upstreamSuccess: false);

            // Assert: 后继仍然被释放（不级联失败）
            result.ReleasedTestCaseIds.Should().Contain(202);
            enqueuedIds.Should().Contain(202);
        }

        #endregion

        #region 4. 成环检测

        [Test]
        public async Task OnCaseCompletedAsync_CircularChain_DoesNotReleaseAndSetsMaxIterations()
        {
            // Arrange: 301 → 302 → 301 (环)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [301] = MakeChain(302, predecessorId: 301),
                [302] = MakeChain(301, predecessorId: 302)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [301] = MakeRunHistory(301, TestCaseRunStatus.Running),
                [302] = MakeRunHistory(302, TestCaseRunStatus.Running)
            };
            var chainBLL = new MockChainBLL(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(chainBLL, runHistoryBLL, enqueuedIds);

            // Act
            var result = await service.OnCaseCompletedAsync(301, "batch-001");

            // Assert
            result.MaxIterationsExceeded.Should().BeTrue();
            result.ReleasedTestCaseIds.Should().BeEmpty();
            enqueuedIds.Should().BeEmpty();
        }

        #endregion

        #region 5. 空入参

        [Test]
        public async Task OnCaseCompletedAsync_EmptyRunBatchGuid_SkipsRelease()
        {
            var chainBLL = new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>());
            var runHistoryBLL = new MockRunHistoryBLL(new Dictionary<long, TestCaseRunHistoryEntity>());
            var service = CreateService(chainBLL, runHistoryBLL);

            // Act
            var result = await service.OnCaseCompletedAsync(401, "", upstreamSuccess: true);

            // Assert
            result.ReleasedTestCaseIds.Should().BeEmpty();
        }

        [Test]
        public async Task OnCaseCompletedAsync_NullRunBatchGuid_SkipsRelease()
        {
            var chainBLL = new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>());
            var runHistoryBLL = new MockRunHistoryBLL(new Dictionary<long, TestCaseRunHistoryEntity>());
            var service = CreateService(chainBLL, runHistoryBLL);

            // Act
            var result = await service.OnCaseCompletedAsync(402, null, upstreamSuccess: true);

            // Assert
            result.ReleasedTestCaseIds.Should().BeEmpty();
        }

        #endregion

        #region 6. 状态已被修改（并发问题）

        [Test]
        public async Task OnCaseCompletedAsync_StatusChangedToNoStart_SkipsRelease()
        {
            // Arrange: 后继在查询前已被定时任务释放（NoStart），LoginMutexTrigger 不再释放
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [501] = MakeChain(502, predecessorId: 501)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [502] = MakeRunHistory(502, TestCaseRunStatus.NoStart)  // 已被释放
            };
            var chainBLL = new MockChainBLL(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(chainBLL, runHistoryBLL, enqueuedIds);

            // Act
            var result = await service.OnCaseCompletedAsync(501, "batch-001");

            // Assert: 502 不再释放（已不是 Deferred(LoginMutex)）
            result.ReleasedTestCaseIds.Should().BeEmpty();
            result.Breaks.Should().ContainSingle();  // 502 被记录为断裂
            enqueuedIds.Should().BeEmpty();
        }

        #endregion

        #region 7. 链表尾（无后继）

        [Test]
        public async Task OnCaseCompletedAsync_NoSuccessor_ReturnsEmptyResult()
        {
            // Arrange: 601 没有后继
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>();
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>();
            var chainBLL = new MockChainBLL(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var service = CreateService(chainBLL, runHistoryBLL);

            // Act
            var result = await service.OnCaseCompletedAsync(601, "batch-001");

            // Assert
            result.ReleasedTestCaseIds.Should().BeEmpty();
            result.Breaks.Should().BeEmpty();
            result.ReachedChainTail.Should().BeTrue();
            result.MaxIterationsExceeded.Should().BeFalse();
        }

        #endregion

        #region 8. 多个连续断裂

        [Test]
        public async Task OnCaseCompletedAsync_MultipleBrokenNodes_RecordsAllBreaksAndReleasesLast()
        {
            // Arrange: 701 → 702 (Running 异常) → 703 (NoStart 异常) → 704 (Deferred LoginMutex)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [701] = MakeChain(702, predecessorId: 701),
                [702] = MakeChain(703, predecessorId: 702),
                [703] = MakeChain(704, predecessorId: 703)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [702] = MakeRunHistory(702, TestCaseRunStatus.Running),
                [703] = MakeRunHistory(703, TestCaseRunStatus.NoStart),
                [704] = MakeRunHistory(704, TestCaseRunStatus.Deferred, "LoginMutex")
            };
            var chainBLL = new MockChainBLL(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(chainBLL, runHistoryBLL, enqueuedIds);

            // Act
            var result = await service.OnCaseCompletedAsync(701, "batch-001");

            // Assert
            result.ReleasedTestCaseIds.Should().ContainSingle().Which.Should().Be(704);
            result.Breaks.Should().HaveCount(2);
            result.Breaks.Select(b => b.TestCaseId).Should().BeEquivalentTo(new[] { 702L, 703L });
            enqueuedIds.Should().ContainSingle().Which.Should().Be(704);
        }

        #endregion

        #region 9. 构造函数参数校验

        [Test]
        public void Constructor_NullChainBLL_ThrowsArgumentNullException()
        {
            Action act = () => new LoginMutexTriggerService(
                null,
                new MockRunHistoryBLL(new Dictionary<long, TestCaseRunHistoryEntity>()));

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("chainBLL");
        }

        [Test]
        public void Constructor_NullRunHistoryBLL_ThrowsArgumentNullException()
        {
            Action act = () => new LoginMutexTriggerService(
                new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>()),
                null);

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("runHistoryBLL");
        }

        #endregion

        #region 10. ForceReleaseStaleAsync — 定时安全网

        [Test]
        public async Task ForceReleaseStaleAsync_NoDeferredCases_ReturnsEmpty()
        {
            // Arrange: 没有 Deferred(LoginMutex) 的 case
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>();
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(
                new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>()),
                runHistoryBLL,
                enqueuedIds);

            // Act
            var released = await service.ForceReleaseStaleAsync(timeoutMinutes: 30);

            // Assert
            released.Should().BeEmpty();
            enqueuedIds.Should().BeEmpty();
        }
        [Test]
        public async Task ForceReleaseStaleAsync_RecentDeferredCase_NotReleased()
        {
            // Arrange: 一个 Deferred(LoginMutex) case，但 BaseModifyTime 是 5 分钟前（未超时）
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [801] = new TestCaseRunHistoryEntity
                {
                    Id = 801,
                    TestCaseId = 801,
                    RunStatus = TestCaseRunStatus.Deferred,
                    DeferredReason = "LoginMutex",
                    BaseModifyTime = DateTime.Now.AddMinutes(-5),  // 5 分钟前
                    RunBatchGuid = "batch-001",
                    SuiteId = 1,
                    EnvironmentId = 1
                }
            };
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(
                new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>()),
                runHistoryBLL,
                enqueuedIds);

            // Act: timeoutMinutes=30（5 分钟 < 30 分钟，未超时）
            var released = await service.ForceReleaseStaleAsync(timeoutMinutes: 30);

            // Assert
            released.Should().BeEmpty();
            enqueuedIds.Should().BeEmpty();
            runHistoryBLL.SavedEntities.Should().BeEmpty();  // 未修改
        }

        [Test]
        public async Task ForceReleaseStaleAsync_StaleDeferredCase_ReleasedAndEnqueued()
        {
            // Arrange: 一个 Deferred(LoginMutex) case，BaseModifyTime 是 45 分钟前（超时）
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [901] = new TestCaseRunHistoryEntity
                {
                    Id = 901,
                    TestCaseId = 901,
                    RunStatus = TestCaseRunStatus.Deferred,
                    DeferredReason = "LoginMutex",
                    BaseModifyTime = DateTime.Now.AddMinutes(-45),  // 45 分钟前
                    RunBatchGuid = "batch-001",
                    SuiteId = 1,
                    EnvironmentId = 1
                }
            };
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(
                new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>()),
                runHistoryBLL,
                enqueuedIds);

            // Act: timeoutMinutes=30（45 分钟 > 30 分钟，超时）
            var released = await service.ForceReleaseStaleAsync(timeoutMinutes: 30);

            // Assert
            released.Should().ContainSingle().Which.Should().Be(901);
            enqueuedIds.Should().ContainSingle().Which.Should().Be(901);
            runHistoryBLL.SavedEntities.Should().ContainSingle();
            runHistoryBLL.SavedEntities[0].RunStatus.Should().Be(TestCaseRunStatus.NoStart);
            runHistoryBLL.SavedEntities[0].DeferredReason.Should().BeNull();
        }

        [Test]
        public async Task ForceReleaseStaleAsync_MixedStaleAndRecent_OnlyReleasesStale()
        {
            // Arrange: 两个 Deferred(LoginMutex) case，一个超时一个未超时
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [1001] = new TestCaseRunHistoryEntity
                {
                    Id = 1001,
                    TestCaseId = 1001,
                    RunStatus = TestCaseRunStatus.Deferred,
                    DeferredReason = "LoginMutex",
                    BaseModifyTime = DateTime.Now.AddMinutes(-45),  // 超时
                    RunBatchGuid = "batch-001",
                    SuiteId = 1,
                    EnvironmentId = 1
                },
                [1002] = new TestCaseRunHistoryEntity
                {
                    Id = 1002,
                    TestCaseId = 1002,
                    RunStatus = TestCaseRunStatus.Deferred,
                    DeferredReason = "LoginMutex",
                    BaseModifyTime = DateTime.Now.AddMinutes(-10),  // 未超时
                    RunBatchGuid = "batch-001",
                    SuiteId = 1,
                    EnvironmentId = 1
                }
            };
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var enqueuedIds = new List<long>();
            var service = CreateService(
                new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>()),
                runHistoryBLL,
                enqueuedIds);

            // Act
            var released = await service.ForceReleaseStaleAsync(timeoutMinutes: 30);

            // Assert: 只释放超时的 1001，未超时的 1002 不动
            released.Should().ContainSingle().Which.Should().Be(1001);
            enqueuedIds.Should().ContainSingle().Which.Should().Be(1001);
        }

        [Test]
        public async Task ForceReleaseStaleAsync_NullBaseModifyTime_NotReleased()
        {
            // Arrange: Deferred(LoginMutex) case 的 BaseModifyTime 为 null（异常数据）
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [1101] = new TestCaseRunHistoryEntity
                {
                    Id = 1101,
                    TestCaseId = 1101,
                    RunStatus = TestCaseRunStatus.Deferred,
                    DeferredReason = "LoginMutex",
                    BaseModifyTime = null,  // 异常：null
                    RunBatchGuid = "batch-001",
                    SuiteId = 1,
                    EnvironmentId = 1
                }
            };
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var service = CreateService(
                new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>()),
                runHistoryBLL);

            // Act
            var released = await service.ForceReleaseStaleAsync(timeoutMinutes: 30);

            // Assert: BaseModifyTime 为 null 不释放（保守策略，避免误杀）
            released.Should().BeEmpty();
        }

        #endregion

        #region 11. GetChainAsync — 链表可视化查询

        [Test]
        public async Task GetChainAsync_EmptyRunBatchGuid_ReturnsEmpty()
        {
            var chainBLL = new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>());
            var runHistoryBLL = new MockRunHistoryBLL(new Dictionary<long, TestCaseRunHistoryEntity>());
            var service = CreateService(chainBLL, runHistoryBLL);

            var result = await service.GetChainAsync("");

            result.Should().BeEmpty();
        }

        [Test]
        public async Task GetChainAsync_NoChains_ReturnsEmpty()
        {
            var chainBLL = new MockChainBLL(new Dictionary<long, TestCaseLoginMutexChainEntity>());
            var runHistoryBLL = new MockRunHistoryBLL(new Dictionary<long, TestCaseRunHistoryEntity>());
            var service = CreateService(chainBLL, runHistoryBLL);

            var result = await service.GetChainAsync("batch-001");

            result.Should().BeEmpty();
        }

        [Test]
        public async Task GetChainAsync_WithChains_ReturnsGroupedDataWithRunHistory()
        {
            // Arrange: 2 个 LoginKey 各有 2 个 case
            // roleA: 201 (NoStart) → 202 (Deferred LoginMutex)
            // roleB: 301 (Running) → 302 (Deferred LoginMutex)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [201] = new TestCaseLoginMutexChainEntity
                {
                    Id = 1, TestCaseId = 201, PredecessorTestCaseId = 0,
                    ChainOrder = 0, LoginKey = "roleA", RunBatchGuid = "batch-001"
                },
                [202] = new TestCaseLoginMutexChainEntity
                {
                    Id = 2, TestCaseId = 202, PredecessorTestCaseId = 201,
                    ChainOrder = 1, LoginKey = "roleA", RunBatchGuid = "batch-001"
                },
                [301] = new TestCaseLoginMutexChainEntity
                {
                    Id = 3, TestCaseId = 301, PredecessorTestCaseId = 0,
                    ChainOrder = 0, LoginKey = "roleB", RunBatchGuid = "batch-001"
                },
                [302] = new TestCaseLoginMutexChainEntity
                {
                    Id = 4, TestCaseId = 302, PredecessorTestCaseId = 301,
                    ChainOrder = 1, LoginKey = "roleB", RunBatchGuid = "batch-001"
                }
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [201] = MakeRunHistory(201, TestCaseRunStatus.NoStart),
                [202] = MakeRunHistory(202, TestCaseRunStatus.Deferred, "LoginMutex"),
                [301] = MakeRunHistory(301, TestCaseRunStatus.Running),
                [302] = MakeRunHistory(302, TestCaseRunStatus.Deferred, "LoginMutex")
            };
            // 注意：MockChainBLL 的 GetBatchChainsAsync 没有被重写，使用真实 DB 查询
            // 我们需要重写它 — 改为通过 successorMap 提供 chains
            var chainBLL = new MockChainBLLWithBatch(successorMap);
            var runHistoryBLL = new MockRunHistoryBLL(runHistoryMap);
            var service = CreateService(chainBLL, runHistoryBLL);

            // Act
            var result = await service.GetChainAsync("batch-001");

            // Assert
            result.Should().HaveCount(2);

            var roleAGroup = result.FirstOrDefault(g => g.LoginKey == "roleA");
            roleAGroup.Should().NotBeNull();
            roleAGroup.Cases.Should().HaveCount(2);
            roleAGroup.Cases[0].TestCaseId.Should().Be(201);
            roleAGroup.Cases[0].ChainOrder.Should().Be(0);
            roleAGroup.Cases[0].RunStatus.Should().Be(TestCaseRunStatus.NoStart);
            roleAGroup.Cases[1].TestCaseId.Should().Be(202);
            roleAGroup.Cases[1].ChainOrder.Should().Be(1);
            roleAGroup.Cases[1].RunStatus.Should().Be(TestCaseRunStatus.Deferred);
            roleAGroup.Cases[1].DeferredReason.Should().Be("LoginMutex");

            var roleBGroup = result.FirstOrDefault(g => g.LoginKey == "roleB");
            roleBGroup.Should().NotBeNull();
            roleBGroup.Cases.Should().HaveCount(2);
            roleBGroup.Cases[0].TestCaseId.Should().Be(301);
            roleBGroup.Cases[0].RunStatus.Should().Be(TestCaseRunStatus.Running);
        }

        /// <summary>
        /// 扩展 MockChainBLL，支持 GetBatchChainsAsync 重写。
        /// </summary>
        private class MockChainBLLWithBatch : MockChainBLL
        {
            private readonly Dictionary<long, TestCaseLoginMutexChainEntity> _allChains;

            public MockChainBLLWithBatch(Dictionary<long, TestCaseLoginMutexChainEntity> successorMap)
                : base(successorMap)
            {
                _allChains = successorMap;
            }

            public override Task<List<TestCaseLoginMutexChainEntity>> GetBatchChainsAsync(string runBatchGuid)
            {
                return Task.FromResult(_allChains.Values.ToList());
            }
        }

        #endregion
    }
}
