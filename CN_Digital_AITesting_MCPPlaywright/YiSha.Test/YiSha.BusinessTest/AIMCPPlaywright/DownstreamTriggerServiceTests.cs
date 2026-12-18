using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P5 / P0 / P1: DownstreamTriggerService.ForceReleaseStaleDeferredAsync 单元测试。
    ///
    /// 核心规则：超时的 Deferred case（默认 >60min，commit 39d4933 由 90min 收敛）应被
    /// 强制释放，标记为 Finished+Blocked。
    /// P0: 同 batch 仍有活跃上游（Running/Deferred/NoStart）时跳过 ForceRelease。
    /// </summary>
    [TestFixture]
    public class DownstreamTriggerServiceTests
    {
        private Mock<DebugInfoBLL> _debugInfoBllMock;
        private Mock<TestCaseDependencyBLL> _dependencyBllMock;
        private Mock<TestCaseRunHistoryEntityBLL> _runHistoryBllMock;
        private List<TestCaseRunHistoryEntity> _historyStorage;
        private DownstreamTriggerService _service;

        [SetUp]
        public void Setup()
        {
            _historyStorage = new List<TestCaseRunHistoryEntity>();
            _debugInfoBllMock = new Mock<DebugInfoBLL>();
            _dependencyBllMock = new Mock<TestCaseDependencyBLL>();
            _runHistoryBllMock = new Mock<TestCaseRunHistoryEntityBLL>();

            /* GetList: 按 RunStatus / TestCaseId / TestCaseIdList 过滤返回内存 storage */
            _runHistoryBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunHistoryParam>()))
                .Returns<TestCaseRunHistoryParam>(p =>
                {
                    var q = _historyStorage.AsEnumerable();
                    if (p?.RunStatus != null && p.RunStatus.Count > 0)
                    {
                        q = q.Where(e => p.RunStatus.Contains(e.RunStatus));
                    }
                    if (p?.TestCaseId != null && p.TestCaseId > 0)
                    {
                        q = q.Where(e => e.TestCaseId == p.TestCaseId.Value);
                    }
                    if (p?.TestCaseIdList != null && p.TestCaseIdList.Count > 0)
                    {
                        var idSet = new HashSet<long>(p.TestCaseIdList);
                        q = q.Where(e => idSet.Contains(e.TestCaseId));
                    }
                    return Task.FromResult(new TData<List<TestCaseRunHistoryEntity>>
                    {
                        Data = q.ToList()
                    });
                });

            /* SaveForm: 更新 storage 中对应 ID 的记录 */
            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()))
                .Returns<TestCaseRunHistoryEntity>(entity =>
                {
                    var idx = _historyStorage.FindIndex(e => e.Id == entity.Id);
                    if (idx >= 0) _historyStorage[idx] = entity;
                    return Task.FromResult(new TData<string> { Data = entity.Id.ToString() });
                });

            /* DebugInfoBLL.SaveDebugInfoAsync: 不做实际操作 */
            _debugInfoBllMock
                .Setup(b => b.SaveDebugInfoAsync(It.IsAny<long>(), It.IsAny<List<DebugInfoEntry>>(), It.IsAny<string>()))
                .Returns(Task.CompletedTask);

            /* 默认无上游边，既有超时用例仍可 ForceRelease */
            _dependencyBllMock
                .Setup(b => b.GetUpstreamEdges(It.IsAny<long>(), It.IsAny<string>()))
                .ReturnsAsync(new List<TestCaseDependencyEdge>());

            _service = new DownstreamTriggerService(
                _debugInfoBllMock.Object,
                _dependencyBllMock.Object,
                _runHistoryBllMock.Object);
        }

        /// <summary>辅助：构造一个 Deferred 状态的 RunHistory</summary>
        private TestCaseRunHistoryEntity MakeDeferredHistory(
    long id, long testCaseId, DateTime modifyTime, long suiteId = 1, string runBatchGuid = null)
        {
            return new TestCaseRunHistoryEntity
            {
                Id = id,
                TestCaseId = testCaseId,
                SuiteId = suiteId,
                RunStatus = TestCaseRunStatus.Deferred,
                RunResult = TestCaseRunResult.NotRun,
                BaseModifyTime = modifyTime,
                RunGuid = $"rg-{id}",
                RunBatchGuid = runBatchGuid
            };
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_NoDeferredCases_ShouldReturnZero()
        {
            /* 无 Deferred case → 返回 0 */
            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            count.Should().Be(0);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_DeferredNotStale_ShouldReturnZero()
        {
            /* Deferred 5 分钟（< 30min 阈值）→ 不释放 */
            _historyStorage.Add(MakeDeferredHistory(
                id: 1, testCaseId: 100,
                modifyTime: DateTime.Now.AddMinutes(-5)));

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            count.Should().Be(0);
            _historyStorage[0].RunStatus.Should().Be(TestCaseRunStatus.Deferred,
                "未超时的 Deferred 应保持原状态");
            _historyStorage[0].RunResult.Should().Be(TestCaseRunResult.NotRun);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_DeferredStale_ShouldMarkAsBlocked()
        {
            /* Deferred 60 分钟（> 30min 阈值）→ 标记为 Finished+Blocked */
            _historyStorage.Add(MakeDeferredHistory(
                id: 1, testCaseId: 100,
                modifyTime: DateTime.Now.AddMinutes(-60)));

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            count.Should().Be(1, "应释放 1 个超时 Deferred");
            _historyStorage[0].RunStatus.Should().Be(TestCaseRunStatus.Finished,
                "超时 Deferred 应被标记为 Finished");
            _historyStorage[0].RunResult.Should().Be(TestCaseRunResult.Blocked,
                "超时 Deferred 应被标记为 Blocked（而非 Failure）");
            _historyStorage[0].PostResult.Should().Contain("Deferred 状态超时");
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_MixedStaleAndFresh_ShouldOnlyReleaseStale()
        {
            /* 混合场景：1 个超时 + 1 个未超时 → 只释放超时的 */
            _historyStorage.Add(MakeDeferredHistory(
                id: 1, testCaseId: 100,
                modifyTime: DateTime.Now.AddMinutes(-60)));  /* 超时 */
            _historyStorage.Add(MakeDeferredHistory(
                id: 2, testCaseId: 200,
                modifyTime: DateTime.Now.AddMinutes(-10)));  /* 未超时 */

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            count.Should().Be(1, "只释放 1 个超时的");
            _historyStorage[0].RunResult.Should().Be(TestCaseRunResult.Blocked, "超时应标 Blocked");
            _historyStorage[1].RunStatus.Should().Be(TestCaseRunStatus.Deferred, "未超时应保持 Deferred");
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_MultipleStale_ShouldReleaseAll()
        {
            /* 多个超时 Deferred 全部释放 */
            _historyStorage.Add(MakeDeferredHistory(1, 100, DateTime.Now.AddMinutes(-40)));
            _historyStorage.Add(MakeDeferredHistory(2, 200, DateTime.Now.AddMinutes(-50)));
            _historyStorage.Add(MakeDeferredHistory(3, 300, DateTime.Now.AddMinutes(-60)));

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            count.Should().Be(3);
            _historyStorage.Should().OnlyContain(e => e.RunResult == TestCaseRunResult.Blocked,
                "所有超时 Deferred 都应标为 Blocked");
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_NonDeferredStatus_ShouldNotBeAffected()
        {
            /* 非 Deferred 状态不应被影响 */
            _historyStorage.Add(new TestCaseRunHistoryEntity
            {
                Id = 1, TestCaseId = 100, SuiteId = 1,
                RunStatus = TestCaseRunStatus.Finished,
                RunResult = TestCaseRunResult.Failure,
                BaseModifyTime = DateTime.Now.AddMinutes(-60)
            });

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            count.Should().Be(0, "非 Deferred 状态不应被释放");
            _historyStorage[0].RunStatus.Should().Be(TestCaseRunStatus.Finished);
            _historyStorage[0].RunResult.Should().Be(TestCaseRunResult.Failure);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_NullBaseModifyTime_ShouldBeSkipped()
        {
            /* BaseModifyTime=null 的记录应跳过（无法判断超时） */
            _historyStorage.Add(new TestCaseRunHistoryEntity
            {
                Id = 1, TestCaseId = 100, SuiteId = 1,
                RunStatus = TestCaseRunStatus.Deferred,
                RunResult = TestCaseRunResult.NotRun,
                BaseModifyTime = null   /* null */
            });

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            count.Should().Be(0, "BaseModifyTime=null 应跳过");
            _historyStorage[0].RunStatus.Should().Be(TestCaseRunStatus.Deferred);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_CustomTimeout_ShouldRespectThreshold()
        {
            /* 自定义 timeout=10 分钟：5 分钟的不释放，15 分钟的释放 */
            _historyStorage.Add(MakeDeferredHistory(1, 100, DateTime.Now.AddMinutes(-5)));
            _historyStorage.Add(MakeDeferredHistory(2, 200, DateTime.Now.AddMinutes(-15)));

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 10);

            count.Should().Be(1);
            _historyStorage[0].RunStatus.Should().Be(TestCaseRunStatus.Deferred);
            _historyStorage[1].RunResult.Should().Be(TestCaseRunResult.Blocked);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_Released_ShouldWriteDebugInfo()
        {
            /* 释放时应写入 DebugInfo 日志 */
            _historyStorage.Add(MakeDeferredHistory(1, 100, DateTime.Now.AddMinutes(-60)));

            await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 30);

            _debugInfoBllMock.Verify(
                b => b.SaveDebugInfoAsync(
                    It.IsAny<long>(),
                    It.IsAny<List<DebugInfoEntry>>(),
                    It.IsAny<string>()),
                Times.Once,
                "释放 Deferred 时应写 DebugInfo 日志");
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_ActiveUpstreamRunning_ShouldSkip()
        {
            /* P0: 同 batch 上游 Running → 即使 Deferred 已超时也不 ForceRelease */
            const string batchGuid = "batch-p0-running";
            _historyStorage.Add(MakeDeferredHistory(
                id: 2, testCaseId: 200, modifyTime: DateTime.Now.AddMinutes(-100), runBatchGuid: batchGuid));
            _historyStorage.Add(new TestCaseRunHistoryEntity
            {
                Id = 1,
                TestCaseId = 100,
                SuiteId = 1,
                RunStatus = TestCaseRunStatus.Running,
                RunResult = TestCaseRunResult.NotRun,
                RunBatchGuid = batchGuid,
                BaseModifyTime = DateTime.Now.AddMinutes(-20),
                RunGuid = "rg-up"
            });

            _dependencyBllMock
                .Setup(b => b.GetUpstreamEdges(200, batchGuid))
                .ReturnsAsync(new List<TestCaseDependencyEdge>
                {
                    new TestCaseDependencyEdge { TestCaseId = 200, UpstreamCaseId = 100, RunBatchGuid = batchGuid }
                });

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 90);

            count.Should().Be(0);
            _historyStorage.First(h => h.TestCaseId == 200).RunStatus.Should().Be(TestCaseRunStatus.Deferred);
            _historyStorage.First(h => h.TestCaseId == 200).RunResult.Should().Be(TestCaseRunResult.NotRun);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_ActiveUpstreamDeferred_ShouldSkip()
        {
            /* P0 链：下游等中游 Deferred，中游等上游 Running —— 下游超时也不杀 */
            const string batchGuid = "batch-p0-chain";
            _historyStorage.Add(MakeDeferredHistory(
                id: 3, testCaseId: 300, modifyTime: DateTime.Now.AddMinutes(-100), runBatchGuid: batchGuid));
            _historyStorage.Add(MakeDeferredHistory(
                id: 2, testCaseId: 200, modifyTime: DateTime.Now.AddMinutes(-50), runBatchGuid: batchGuid));

            _dependencyBllMock
                .Setup(b => b.GetUpstreamEdges(300, batchGuid))
                .ReturnsAsync(new List<TestCaseDependencyEdge>
                {
                    new TestCaseDependencyEdge { TestCaseId = 300, UpstreamCaseId = 200, RunBatchGuid = batchGuid }
                });

            var count = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 90);

            count.Should().Be(0, "上游仍 Deferred 时不应 ForceRelease 下游");
            _historyStorage.First(h => h.TestCaseId == 300).RunStatus.Should().Be(TestCaseRunStatus.Deferred);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_DefaultTimeout_ShouldBeSixtyMinutes()
        {
            /* P1: 默认 60min（commit 39d4933 由 90min 收敛）—— 55min 的 Deferred 不应被释放 */
            _historyStorage.Add(MakeDeferredHistory(1, 100, DateTime.Now.AddMinutes(-55)));

            var count = await _service.ForceReleaseStaleDeferredAsync();

            count.Should().Be(0);
            _historyStorage[0].RunStatus.Should().Be(TestCaseRunStatus.Deferred);
        }

        [Test]
        public async Task ForceReleaseStaleDeferredAsync_StalePastSixty_NoUpstream_ShouldBlock()
        {
            /* P1: >60min 且无活跃上游 → 仍应 Blocked */
            _historyStorage.Add(MakeDeferredHistory(
                id: 1, testCaseId: 100, modifyTime: DateTime.Now.AddMinutes(-70), runBatchGuid: "batch-orphan"));

            var count = await _service.ForceReleaseStaleDeferredAsync();

            count.Should().Be(1);
            _historyStorage[0].RunResult.Should().Be(TestCaseRunResult.Blocked);
            _historyStorage[0].PostResult.Should().Contain(">60min");
        }
    }

    /// <summary>
    /// F3 (spec: harness-all-stage-architect-fde-review): 依赖链 fail-fast 传播单元测试。
    ///
    /// 核心规则：上游失败（Failure/Blocked 终态）时，下游 Deferred 必须立即级联转
    /// Finished+Blocked（带非空 PostResult，注明上游 TestCaseId/TestName），
    /// 而不是挂等 60min ForceReleaseStaleDeferred 兜底强杀（DB 存量证据：1323 条
    /// Blocked 均为超时兜底产生，PostResult 只有泛化超时文案，无法定位失败上游）。
    /// </summary>
    [TestFixture]
    public class DownstreamTriggerServiceF3FailFastTests
    {
        private Mock<DebugInfoBLL> _debugInfoBllMock;
        private Mock<TestCaseDependencyBLL> _dependencyBllMock;
        private Mock<TestCaseRunHistoryEntityBLL> _runHistoryBllMock;
        private List<TestCaseRunHistoryEntity> _historyStorage;
        private Dictionary<long, List<TestCaseDependencyEdge>> _downstreamEdges;
        private DownstreamTriggerService _service;

        [SetUp]
        public void Setup()
        {
            _historyStorage = new List<TestCaseRunHistoryEntity>();
            _downstreamEdges = new Dictionary<long, List<TestCaseDependencyEdge>>();
            _debugInfoBllMock = new Mock<DebugInfoBLL>();
            _dependencyBllMock = new Mock<TestCaseDependencyBLL>();
            _runHistoryBllMock = new Mock<TestCaseRunHistoryEntityBLL>();

            /* GetList: 按 RunStatus / TestCaseId / TestCaseIdList 过滤返回内存 storage */
            _runHistoryBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunHistoryParam>()))
                .Returns<TestCaseRunHistoryParam>(p =>
                {
                    var q = _historyStorage.AsEnumerable();
                    if (p?.RunStatus != null && p.RunStatus.Count > 0)
                    {
                        q = q.Where(e => p.RunStatus.Contains(e.RunStatus));
                    }
                    if (p?.TestCaseId != null && p.TestCaseId > 0)
                    {
                        q = q.Where(e => e.TestCaseId == p.TestCaseId.Value);
                    }
                    if (p?.TestCaseIdList != null && p.TestCaseIdList.Count > 0)
                    {
                        var idSet = new HashSet<long>(p.TestCaseIdList);
                        q = q.Where(e => idSet.Contains(e.TestCaseId));
                    }
                    return Task.FromResult(new TData<List<TestCaseRunHistoryEntity>>
                    {
                        Data = q.ToList()
                    });
                });

            /* SaveForm: 更新 storage 中对应 ID 的记录 */
            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()))
                .Returns<TestCaseRunHistoryEntity>(entity =>
                {
                    var idx = _historyStorage.FindIndex(e => e.Id == entity.Id);
                    if (idx >= 0) _historyStorage[idx] = entity;
                    return Task.FromResult(new TData<string> { Data = entity.Id.ToString() });
                });

            /* DebugInfoBLL.SaveDebugInfoAsync: 不做实际操作 */
            _debugInfoBllMock
                .Setup(b => b.SaveDebugInfoAsync(It.IsAny<long>(), It.IsAny<List<DebugInfoEntry>>(), It.IsAny<string>()))
                .Returns(Task.CompletedTask);

            /* GetDownstreamEdges: 按内存邻接表返回（F3 级联按 BFS 逐层查询） */
            _dependencyBllMock
                .Setup(b => b.GetDownstreamEdges(It.IsAny<long>(), It.IsAny<string>()))
                .Returns<long, string>((upstreamId, batchGuid) =>
                    Task.FromResult(_downstreamEdges.TryGetValue(upstreamId, out var edges)
                        ? edges
                        : new List<TestCaseDependencyEdge>()));

            /* GetUpstreamEdges: 默认无上游边 */
            _dependencyBllMock
                .Setup(b => b.GetUpstreamEdges(It.IsAny<long>(), It.IsAny<string>()))
                .ReturnsAsync(new List<TestCaseDependencyEdge>());

            _service = new DownstreamTriggerService(
                _debugInfoBllMock.Object,
                _dependencyBllMock.Object,
                _runHistoryBllMock.Object);
        }

        /// <summary>辅助：构造 RunHistory</summary>
        private TestCaseRunHistoryEntity MakeHistory(
            long id, long testCaseId, TestCaseRunStatus status, string runBatchGuid,
            DateTime? modifyTime = null, string testName = null)
        {
            return new TestCaseRunHistoryEntity
            {
                Id = id,
                TestCaseId = testCaseId,
                SuiteId = 1,
                TestName = testName,
                RunStatus = status,
                RunResult = TestCaseRunResult.NotRun,
                BaseModifyTime = modifyTime ?? DateTime.Now,
                RunGuid = $"rg-{id}",
                RunBatchGuid = runBatchGuid
            };
        }

        /// <summary>辅助：登记依赖边 upstream → downstream（同 batch）</summary>
        private void AddEdge(long upstreamId, long downstreamId, string batchGuid)
        {
            if (!_downstreamEdges.TryGetValue(upstreamId, out var list))
            {
                list = new List<TestCaseDependencyEdge>();
                _downstreamEdges[upstreamId] = list;
            }
            list.Add(new TestCaseDependencyEdge
            {
                TestCaseId = downstreamId,
                UpstreamCaseId = upstreamId,
                RunBatchGuid = batchGuid
            });
        }

        [Test]
        public async Task OnUpstreamFailedAsync_DeferredDownstream_ShouldBlockImmediately()
        {
            /* 上游失败 → 下游 Deferred 立即 Finished+Blocked（fail-fast） */
            const string batchGuid = "batch-f3-direct";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_Login"));
            _historyStorage.Add(MakeHistory(2, 200, TestCaseRunStatus.Deferred, batchGuid));
            AddEdge(100, 200, batchGuid);

            await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_Login", "login step failed");

            var downstream = _historyStorage.First(h => h.TestCaseId == 200);
            downstream.RunStatus.Should().Be(TestCaseRunStatus.Finished, "上游失败后下游 Deferred 应立即转 Finished");
            downstream.RunResult.Should().Be(TestCaseRunResult.Blocked, "上游失败传播的终态是 Blocked（非 Failure）");
        }

        [Test]
        public async Task OnUpstreamFailedAsync_BlockedDownstream_PostResultMustBeNonEmptyWithUpstreamSource()
        {
            /* F2: 禁止无消息的状态变更 —— Blocked 必须带非空 PostResult，
             * 且注明 upstream_failure 来源（上游 TestCaseId + TestName） */
            const string batchGuid = "batch-f3-postresult";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_Login"));
            _historyStorage.Add(MakeHistory(2, 200, TestCaseRunStatus.Deferred, batchGuid));
            AddEdge(100, 200, batchGuid);

            await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_Login", "login step failed");

            var downstream = _historyStorage.First(h => h.TestCaseId == 200);
            downstream.PostResult.Should().NotBeNullOrEmpty("Blocked 状态变更必须携带 PostResult（F2：禁止无消息变更）");
            downstream.PostResult.Should().Contain("100", "PostResult 必须注明失败上游 TestCaseId");
            downstream.PostResult.Should().Contain("TC_Login", "PostResult 必须注明失败上游 TestName");
            downstream.PostResult.Should().Contain("login step failed", "PostResult 应携带上游失败原因");
        }

        [Test]
        public async Task OnUpstreamFailedAsync_EmptyUpstreamReason_ShouldStillHaveNonEmptyPostResult()
        {
            /* 上游未提供 reason 时 PostResult 仍必须非空（不允许 NULL Blocked 行） */
            const string batchGuid = "batch-f3-noreason";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_Login"));
            _historyStorage.Add(MakeHistory(2, 200, TestCaseRunStatus.Deferred, batchGuid));
            AddEdge(100, 200, batchGuid);

            await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_Login", upstreamReason: null);

            var downstream = _historyStorage.First(h => h.TestCaseId == 200);
            downstream.RunResult.Should().Be(TestCaseRunResult.Blocked);
            downstream.PostResult.Should().NotBeNullOrEmpty("无 reason 输入时也应有兜底文案，保证 PostResult 非空");
        }

        [Test]
        public async Task OnUpstreamFailedAsync_TransitiveChain_ShouldBlockAllLevels()
        {
            /* F3 传递性：A 失败 → B Blocked → C（B 的下游）也立即 Blocked，
             * 而不是 B 被 60min 兜底强杀后 C 再各自等 60min */
            const string batchGuid = "batch-f3-chain";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_A"));
            _historyStorage.Add(MakeHistory(2, 200, TestCaseRunStatus.Deferred, batchGuid, testName: "TC_B"));
            _historyStorage.Add(MakeHistory(3, 300, TestCaseRunStatus.Deferred, batchGuid, testName: "TC_C"));
            AddEdge(100, 200, batchGuid);
            AddEdge(200, 300, batchGuid);

            await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_A", "step 3 timeout");

            var caseB = _historyStorage.First(h => h.TestCaseId == 200);
            var caseC = _historyStorage.First(h => h.TestCaseId == 300);
            caseB.RunResult.Should().Be(TestCaseRunResult.Blocked, "一级下游应立即 Blocked");
            caseC.RunResult.Should().Be(TestCaseRunResult.Blocked, "二级下游应随一级下游的 Blocked 传递性立即 Blocked");
            caseC.RunStatus.Should().Be(TestCaseRunStatus.Finished);
            caseC.PostResult.Should().NotBeNullOrEmpty("二级下游同样必须带 PostResult");
            caseC.PostResult.Should().Contain("200", "二级下游的 PostResult 应注明其直接失败上游 TestCaseId=200");
        }

        [Test]
        public async Task OnUpstreamFailedAsync_RecentDeferred_ShouldBlockWithoutWaiting60Min()
        {
            /* 不再等 60min 兜底：下游 Deferred 仅等待 5 分钟（远未超时），
             * 上游失败后立即 Blocked；随后 ForceReleaseStaleDeferred 无剩余可处理 */
            const string batchGuid = "batch-f3-nowait";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_Login"));
            _historyStorage.Add(MakeHistory(
                2, 200, TestCaseRunStatus.Deferred, batchGuid,
                modifyTime: DateTime.Now.AddMinutes(-5)));
            AddEdge(100, 200, batchGuid);

            await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_Login", "login step failed");

            var downstream = _historyStorage.First(h => h.TestCaseId == 200);
            downstream.RunResult.Should().Be(TestCaseRunResult.Blocked,
                "下游 Deferred 仅 5 分钟（未到 60min 超时），上游失败即应立即 Blocked");
            downstream.PostResult.Should().Contain("TC_Login",
                "立即 Blocked 的消息来自上游失败，而非超时兜底的泛化文案");

            /* 级联后无 Deferred 剩余 —— 60min 兜底不再是该链路的终态来源 */
            var fallbackCount = await _service.ForceReleaseStaleDeferredAsync(timeoutMinutes: 60);
            fallbackCount.Should().Be(0, "fail-fast 级联后不应再有等待 60min 兜底的 Deferred");
            _historyStorage.First(h => h.TestCaseId == 200).PostResult.Should().Contain("TC_Login",
                "兜底扫描不应改写 fail-fast 已写入的 upstream_failure 消息");
        }

        [Test]
        public async Task OnUpstreamCompletedAsync_UpstreamFailure_ShouldRouteToFailFastCascade()
        {
            /* 统一入口：upstreamSuccess=false 必须路由到失败级联（AutoJob/DirectRun 均经此入口） */
            const string batchGuid = "batch-f3-router";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_Login"));
            _historyStorage.Add(MakeHistory(2, 200, TestCaseRunStatus.Deferred, batchGuid));
            AddEdge(100, 200, batchGuid);

            var released = await _service.OnUpstreamCompletedAsync(
                100, batchGuid, upstreamSuccess: false, upstreamCaseName: "TC_Login");

            var downstream = _historyStorage.First(h => h.TestCaseId == 200);
            downstream.RunResult.Should().Be(TestCaseRunResult.Blocked, "upstreamSuccess=false 应走失败级联而非释放为 NoStart");
            released.Should().BeEmpty("Blocked 的下游不应进入 DirectRun 释放列表");
        }

        [Test]
        public async Task OnUpstreamFailedAsync_AlreadyFinishedDownstream_ShouldNotTouch()
        {
            /* 幂等：下游已是 Finished（如并发级联已处理）时不重复改写、不清空已有 PostResult */
            const string batchGuid = "batch-f3-idempotent";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_Login"));
            _historyStorage.Add(new TestCaseRunHistoryEntity
            {
                Id = 2, TestCaseId = 200, SuiteId = 1,
                RunStatus = TestCaseRunStatus.Finished,
                RunResult = TestCaseRunResult.Success,
                PostResult = "already finalized by another path",
                BaseModifyTime = DateTime.Now,
                RunGuid = "rg-2",
                RunBatchGuid = batchGuid
            });
            AddEdge(100, 200, batchGuid);

            await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_Login", "login step failed");

            var downstream = _historyStorage.First(h => h.TestCaseId == 200);
            downstream.RunResult.Should().Be(TestCaseRunResult.Success, "已 Finished 的下游不应被级联改写");
            downstream.PostResult.Should().Be("already finalized by another path");
        }

        [Test]
        public async Task OnUpstreamFailedAsync_CircularDependency_ShouldTerminate()
        {
            /* 环依赖 A→B→A：BFS visited 去重保证终止，不死循环 */
            const string batchGuid = "batch-f3-cycle";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid, testName: "TC_A"));
            _historyStorage.Add(MakeHistory(2, 200, TestCaseRunStatus.Deferred, batchGuid));
            AddEdge(100, 200, batchGuid);
            AddEdge(200, 100, batchGuid);

            var released = await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_A", "fail");

            _historyStorage.First(h => h.TestCaseId == 200).RunResult.Should().Be(TestCaseRunResult.Blocked);
            released.Should().NotBeNull("环依赖下级联应正常返回而非死循环");
        }

        [Test]
        public async Task OnUpstreamFailedAsync_NoDownstream_ShouldReturnEmpty()
        {
            /* 无下游边：正常返回空列表，无异常 */
            const string batchGuid = "batch-f3-leaf";
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, batchGuid));

            var released = await _service.OnUpstreamFailedAsync(100, batchGuid, "TC_Login", "fail");

            released.Should().BeEmpty();
        }

        [Test]
        public async Task OnUpstreamFailedAsync_NoRunBatchGuid_ShouldSkipCascade()
        {
            /* 无 RunBatchGuid（单用例直跑，无批次依赖图）：跳过级联 */
            _historyStorage.Add(MakeHistory(1, 100, TestCaseRunStatus.Finished, null));
            _historyStorage.Add(MakeHistory(2, 200, TestCaseRunStatus.Deferred, null));

            var released = await _service.OnUpstreamFailedAsync(100, null, "TC_Login", "fail");

            released.Should().BeEmpty("无批次 Guid 时不应级联");
            _historyStorage.First(h => h.TestCaseId == 200).RunStatus.Should().Be(TestCaseRunStatus.Deferred);
        }
    }

    /// <summary>
    /// P5.1: TestCaseRunResult.Blocked 枚举值契约测试。
    /// </summary>
    [TestFixture]
    public class TestCaseRunResultBlockedEnumTests
    {
        [Test]
        public void Blocked_ShouldHaveValueFour()
        {
            /* Blocked 枚举值应为 4（新增的状态，不影响已有枚举值） */
            ((int)TestCaseRunResult.Blocked).Should().Be(4);
        }

        [Test]
        public void Enum_ExistingValues_ShouldBeUnchanged()
        {
            /* 已有枚举值不应被破坏（向后兼容） */
            ((int)TestCaseRunResult.NotRun).Should().Be(0);
            ((int)TestCaseRunResult.Success).Should().Be(1);
            ((int)TestCaseRunResult.Failure).Should().Be(2);
            ((int)TestCaseRunResult.Cancelled).Should().Be(3);
        }

        [Test]
        public void Blocked_Description_ShouldBeSet()
        {
            /* Blocked 应有"已阻塞"描述（用于前端展示） */
            var field = typeof(TestCaseRunResult).GetField(nameof(TestCaseRunResult.Blocked));
            var attrs = field?.GetCustomAttributes(typeof(System.ComponentModel.DescriptionAttribute), false);
            attrs.Should().NotBeNull();
            attrs.Should().NotBeEmpty();
            var desc = (System.ComponentModel.DescriptionAttribute)attrs[0];
            desc.Description.Should().Be("已阻塞");
        }
    }
}
