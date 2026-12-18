using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
    ///
    /// 双 GUID 架构核心契约测试：
    ///   - RunGuid: 每次 run 变化，用于 trace/debug/CapabilityGap 隔离
    ///   - LogicalRunGuid: 按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变，用于前端查询/locked step
    ///
    /// OrchestratorResultService 改动点：
    ///   1. SaveRunResult 通过 runGuid 反查 RunHistory 拿 LogicalRunGuid，写入 RunResult
    ///   2. 同一次 run 内多次 SaveRunResult 复用同一 LogicalRunGuid（缓存）
    ///   3. ResolveLogicalRunGuidAsync 旧数据回填
    ///   4. FinalizeRunStatus 清理缓存（避免内存泄漏）
    /// </summary>
    [TestFixture]
    public class LogicalRunGuidStabilityTests
    {
        private Mock<TestCaseRunResultBLL> _runResultBllMock;
        private Mock<TestCaseRunHistoryEntityBLL> _runHistoryBllMock;
        private Mock<TestCaseCurrentRunningBLL> _currentRunningBllMock;
        private Mock<ExecutionTraceBLL> _executionTraceBllMock;
        private Mock<DebugInfoBLL> _debugBllMock;
        private List<TestCaseRunResultEntity> _savedRunResults;

        // 反射获取静态缓存，用于测试间清理
        private static FieldInfo CacheField =>
            typeof(OrchestratorResultService)
                .GetField("_logicalRunGuidCache",
                    BindingFlags.NonPublic | BindingFlags.Static);

        private static ConcurrentDictionary<string, string> GetCache()
        {
            return (ConcurrentDictionary<string, string>)CacheField.GetValue(null);
        }

        [SetUp]
        public void Setup()
        {
            // 清理静态缓存，避免测试间相互污染
            GetCache().Clear();

            _savedRunResults = new List<TestCaseRunResultEntity>();

            _runResultBllMock = new Mock<TestCaseRunResultBLL>();
            _runHistoryBllMock = new Mock<TestCaseRunHistoryEntityBLL>();
            _currentRunningBllMock = new Mock<TestCaseCurrentRunningBLL>();
            _executionTraceBllMock = new Mock<ExecutionTraceBLL>();
            _debugBllMock = new Mock<DebugInfoBLL>();

            // 捕获 SaveForm 写入的 RunResult，用于断言 LogicalRunGuid
            _runResultBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunResultEntity>()))
                .Callback<TestCaseRunResultEntity>(entity => _savedRunResults.Add(entity))
                .ReturnsAsync(new TData<string> { Tag = 1, Data = "1" });
        }

        private OrchestratorResultService CreateService()
        {
            return new OrchestratorResultService(
                _runResultBllMock.Object,
                _runHistoryBllMock.Object,
                _currentRunningBllMock.Object,
                _executionTraceBllMock.Object,
                _debugBllMock.Object);
        }

        private static TData<TestCaseRunHistoryEntity> BuildRunHistoryTData(
            string runGuid, string logicalRunGuid, long testCaseId = 1001, long envId = 9, long suiteId = 5)
        {
            return new TData<TestCaseRunHistoryEntity>
            {
                Tag = 1,
                Data = new TestCaseRunHistoryEntity
                {
                    Id = 9001,
                    RunGuid = runGuid,
                    LogicalRunGuid = logicalRunGuid,
                    TestCaseId = testCaseId,
                    EnvironmentId = envId,
                    SuiteId = suiteId
                }
            };
        }

        // ============================================================
        // 1. SaveRunResult: 通过 runGuid 反查并写入 LogicalRunGuid
        // ============================================================

        [Test]
        public async Task SaveRunResult_WithRunHistory_LogicalRunGuid_ShouldBe_Persisted_To_RunResult()
        {
            var runGuid = Guid.NewGuid().ToString();
            var logicalRunGuid = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(BuildRunHistoryTData(runGuid, logicalRunGuid));

            var service = CreateService();
            await service.SaveRunResult(
                runGuid, "scheme", "tc", "cert", "step1", "expected", "script",
                "actual", "", "", 1001, 9, 5);

            _savedRunResults.Should().ContainSingle();
            _savedRunResults[0].RunGuid.Should().Be(runGuid);
            _savedRunResults[0].LogicalRunGuid.Should().Be(logicalRunGuid,
                "LogicalRunGuid must be resolved from RunHistory and persisted to RunResult");
        }

        // ============================================================
        // 2. 缓存：同 runGuid 第二次调用不查 DB
        // ============================================================

        [Test]
        public async Task SaveRunResult_SameRunGuid_SecondCall_ShouldUse_Cache_And_Not_QueryDB()
        {
            var runGuid = Guid.NewGuid().ToString();
            var logicalRunGuid = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(BuildRunHistoryTData(runGuid, logicalRunGuid));

            var service = CreateService();

            // 第一次调用：缓存未命中，查 DB
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step1", "e", "script", "a", "", "", 1, 9, 5);
            // 第二次调用：缓存命中，不应再查 DB
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step2", "e", "script", "a", "", "", 1, 9, 5);

            _runHistoryBllMock.Verify(b => b.GetEntityByRunGuid(runGuid), Times.Once,
                "cached call must not hit the database again (performance contract)");
            _savedRunResults.Should().HaveCount(2);
            _savedRunResults.All(r => r.LogicalRunGuid == logicalRunGuid).Should().BeTrue(
                "all step results of the same run must share the same LogicalRunGuid");
        }

        [Test]
        public async Task SaveRunResult_DifferentRunGuids_ShouldQueryDB_For_Each()
        {
            var runGuid1 = Guid.NewGuid().ToString();
            var runGuid2 = Guid.NewGuid().ToString();
            var logical1 = Guid.NewGuid().ToString();
            var logical2 = Guid.NewGuid().ToString();

            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid1))
                .ReturnsAsync(BuildRunHistoryTData(runGuid1, logical1));
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid2))
                .ReturnsAsync(BuildRunHistoryTData(runGuid2, logical2));

            var service = CreateService();
            await service.SaveRunResult(runGuid1, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);
            await service.SaveRunResult(runGuid2, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 2, 9, 5);

            _runHistoryBllMock.Verify(b => b.GetEntityByRunGuid(It.IsAny<string>()), Times.Exactly(2));
            _savedRunResults[0].LogicalRunGuid.Should().Be(logical1);
            _savedRunResults[1].LogicalRunGuid.Should().Be(logical2);
        }

        // ============================================================
        // 3. 旧数据回填：RunHistory.LogicalRunGuid 为 null 时回填 NewGuid
        // ============================================================

        [Test]
        public async Task SaveRunResult_OldRunHistory_NullLogicalRunGuid_ShouldBackfill_NewGuid()
        {
            var runGuid = Guid.NewGuid().ToString();
            var runHistory = BuildRunHistoryTData(runGuid, logicalRunGuid: null);
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(runHistory);
            // 回填后会调 SaveForm 保存 RunHistory
            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()))
                .ReturnsAsync(new TData<string> { Tag = 1, Data = "1" });

            var service = CreateService();
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);

            _savedRunResults.Should().ContainSingle();
            var savedLogical = _savedRunResults[0].LogicalRunGuid;
            savedLogical.Should().NotBeNullOrEmpty("backfilled value must be persisted to RunResult");
            Guid.TryParse(savedLogical, out _).Should().BeTrue("backfilled value must be a valid GUID");

            // RunHistory 应被 SaveForm 保存回填后的值
            _runHistoryBllMock.Verify(
                b => b.SaveForm(It.Is<TestCaseRunHistoryEntity>(
                    e => e.LogicalRunGuid == savedLogical)),
                Times.Once, "backfilled LogicalRunGuid must be persisted to RunHistory");
        }

        [Test]
        public async Task SaveRunResult_OldRunHistory_Backfilled_LogicalRunGuid_ShouldBe_Cached()
        {
            var runGuid = Guid.NewGuid().ToString();
            var runHistory = BuildRunHistoryTData(runGuid, logicalRunGuid: null);
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(runHistory);
            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()))
                .ReturnsAsync(new TData<string> { Tag = 1, Data = "1" });

            var service = CreateService();
            await service.SaveRunResult(runGuid, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);
            // 第二次调用：应命中缓存（回填后的值），不再查 DB
            await service.SaveRunResult(runGuid, "s", "tc", "c", "step2", "e", "sc", "a", "", "", 1, 9, 5);

            _runHistoryBllMock.Verify(b => b.GetEntityByRunGuid(runGuid), Times.Once);
            _savedRunResults[0].LogicalRunGuid.Should().Be(_savedRunResults[1].LogicalRunGuid);
        }

        // ============================================================
        // 4. 边界：空 runGuid / RunHistory 不存在
        // ============================================================

        [Test]
        public async Task SaveRunResult_EmptyRunGuid_LogicalRunGuid_ShouldBeNull()
        {
            var service = CreateService();
            await service.SaveRunResult(
                "", "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);

            _savedRunResults.Should().ContainSingle();
            _savedRunResults[0].LogicalRunGuid.Should().BeNull(
                "empty runGuid cannot resolve a LogicalRunGuid");
            _runHistoryBllMock.Verify(b => b.GetEntityByRunGuid(It.IsAny<string>()), Times.Never);
        }

        [Test]
        public async Task SaveRunResult_NullRunGuid_LogicalRunGuid_ShouldBeNull()
        {
            var service = CreateService();
            await service.SaveRunResult(
                null, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);

            _savedRunResults[0].LogicalRunGuid.Should().BeNull();
        }

        [Test]
        public async Task SaveRunResult_RunHistoryNotFound_LogicalRunGuid_ShouldBeNull()
        {
            var runGuid = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(new TData<TestCaseRunHistoryEntity> { Tag = 0, Data = null });

            var service = CreateService();
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);

            _savedRunResults[0].LogicalRunGuid.Should().BeNull(
                "no RunHistory → no LogicalRunGuid; SaveRunResult must not throw");
            // 不应该回填：没有 RunHistory 对象可保存
            _runHistoryBllMock.Verify(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()), Times.Never);
        }

        [Test]
        public async Task SaveRunResult_RunHistoryBllThrows_LogicalRunGuid_ShouldBeNull_NoThrow()
        {
            var runGuid = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ThrowsAsync(new InvalidOperationException("DB down"));

            var service = CreateService();
            // 不应抛出（SaveRunResult 自己吞异常）
            Func<Task> act = async () => await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);
            await act.Should().NotThrowAsync();

            _savedRunResults.Should().ContainSingle();
            _savedRunResults[0].LogicalRunGuid.Should().BeNull();
        }

        // ============================================================
        // 5. FinalizeRunStatus 清理缓存
        // ============================================================

        [Test]
        public async Task FinalizeRunStatus_ShouldClear_Cache_For_ThatRunGuid()
        {
            var runGuid = Guid.NewGuid().ToString();
            var logicalRunGuid = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(BuildRunHistoryTData(runGuid, logicalRunGuid));

            // 模拟 RunResult 列表：包含 end 步骤，触发 finalize 逻辑
            var runResults = new List<TestCaseRunResultEntity>
            {
                new TestCaseRunResultEntity
                {
                    RunGuid = runGuid,
                    LogicalRunGuid = logicalRunGuid,
                    TestSteps = "end",
                    ActualResult = "{\"status\":\"passed\"}"
                }
            };
            _runResultBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunResultListParam>()))
                .ReturnsAsync(new TData<List<TestCaseRunResultEntity>> { Tag = 1, Data = runResults });

            var service = CreateService();
            // 先 SaveRunResult 触发缓存写入
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "end", "e", "sc", "a", "", "", 1, 9, 5);
            GetCache().ContainsKey(runGuid).Should().BeTrue("cache should be populated after SaveRunResult");

            // FinalizeRunStatus 清理缓存
            await service.FinalizeRunStatus(
                runGuid,
                BuildRunHistoryTData(runGuid, logicalRunGuid),
                testCaseId: 1, environmentId: 9, suiteId: 5,
                expectedStepCount: 1,
                allStepResults: new List<StepExecutionResult>
                {
                    new StepExecutionResult { StepNo = 1, Status = "passed" }
                });

            GetCache().ContainsKey(runGuid).Should().BeFalse(
                "FinalizeRunStatus must clear the cache to prevent memory leak across runs");
        }

        [Test]
        public async Task FinalizeRunStatus_OneRunGuidClearing_ShouldNotAffect_OtherRunGuids()
        {
            var runGuid1 = Guid.NewGuid().ToString();
            var runGuid2 = Guid.NewGuid().ToString();
            var logical1 = Guid.NewGuid().ToString();
            var logical2 = Guid.NewGuid().ToString();

            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid1))
                .ReturnsAsync(BuildRunHistoryTData(runGuid1, logical1));
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid2))
                .ReturnsAsync(BuildRunHistoryTData(runGuid2, logical2));

            _runResultBllMock
                .Setup(b => b.GetList(It.Is<TestCaseRunResultListParam>(p => p.RunGuid == runGuid1)))
                .ReturnsAsync(new TData<List<TestCaseRunResultEntity>>
                {
                    Tag = 1,
                    Data = new List<TestCaseRunResultEntity>
                    {
                        new TestCaseRunResultEntity
                        {
                            RunGuid = runGuid1, TestSteps = "end",
                            ActualResult = "{\"status\":\"passed\"}"
                        }
                    }
                });
            _runResultBllMock
                .Setup(b => b.GetList(It.Is<TestCaseRunResultListParam>(p => p.RunGuid == runGuid2)))
                .ReturnsAsync(new TData<List<TestCaseRunResultEntity>> { Tag = 1, Data = new List<TestCaseRunResultEntity>() });

            var service = CreateService();
            await service.SaveRunResult(runGuid1, "s", "tc", "c", "end", "e", "sc", "a", "", "", 1, 9, 5);
            await service.SaveRunResult(runGuid2, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 2, 9, 5);

            // 仅 finalize runGuid1
            await service.FinalizeRunStatus(
                runGuid1, BuildRunHistoryTData(runGuid1, logical1), 1, 9, 5, 1,
                new List<StepExecutionResult> { new StepExecutionResult { StepNo = 1, Status = "passed" } });

            GetCache().ContainsKey(runGuid1).Should().BeFalse("finalized run cache cleared");
            GetCache().ContainsKey(runGuid2).Should().BeTrue("other run's cache should remain intact");
        }

        // ============================================================
        // 6. 双 GUID 分工契约：RunGuid 与 LogicalRunGuid 独立
        // ============================================================

        [Test]
        public async Task SaveRunResult_RunGuid_And_LogicalRunGuid_ShouldBe_Different_Values()
        {
            var runGuid = Guid.NewGuid().ToString();
            var logicalRunGuid = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(BuildRunHistoryTData(runGuid, logicalRunGuid));

            var service = CreateService();
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);

            _savedRunResults[0].RunGuid.Should().Be(runGuid);
            _savedRunResults[0].LogicalRunGuid.Should().Be(logicalRunGuid);
            _savedRunResults[0].RunGuid.Should().NotBe(_savedRunResults[0].LogicalRunGuid,
                "RunGuid (per-run execution id) and LogicalRunGuid (per-triple stable id) must be distinct");
        }

        // ============================================================
        // 7. WriteFailedEndAndCleanup 清理缓存（P-Fix-CacheLeak）
        //    失败路径走 WriteFailedEndAndCleanup 不进 FinalizeRunStatus，
        //    必须在此清缓存，避免每次失败的 run 泄漏一项。
        // ============================================================

        [Test]
        public async Task WriteFailedEndAndCleanup_ShouldClear_Cache_For_ThatRunGuid()
        {
            var runGuid = Guid.NewGuid().ToString();
            var logicalRunGuid = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(BuildRunHistoryTData(runGuid, logicalRunGuid));

            var service = CreateService();
            // 先 SaveRunResult 触发缓存写入
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);
            GetCache().ContainsKey(runGuid).Should().BeTrue("cache should be populated after SaveRunResult");

            // WriteFailedEndAndCleanup 清理缓存（即使 runHistoryEntity 为 null 也应清）
            await service.WriteFailedEndAndCleanup(
                runGuid, null, "s", "tc", "c",
                testCaseId: 1, environmentId: 9, suiteId: 5,
                errorMessage: "execution failed", debugTitle: "test");

            GetCache().ContainsKey(runGuid).Should().BeFalse(
                "WriteFailedEndAndCleanup must clear the cache to prevent leak on failure path");
        }

        [Test]
        public async Task WriteFailedEndAndCleanup_WithRunHistory_ShouldClear_Cache()
        {
            var runGuid = Guid.NewGuid().ToString();
            var logicalRunGuid = Guid.NewGuid().ToString();
            var runHistoryTData = BuildRunHistoryTData(runGuid, logicalRunGuid);
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid))
                .ReturnsAsync(runHistoryTData);

            var service = CreateService();
            await service.SaveRunResult(
                runGuid, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);
            GetCache().ContainsKey(runGuid).Should().BeTrue();

            await service.WriteFailedEndAndCleanup(
                runGuid, runHistoryTData, "s", "tc", "c",
                testCaseId: 1, environmentId: 9, suiteId: 5,
                errorMessage: "execution failed", debugTitle: "test");

            GetCache().ContainsKey(runGuid).Should().BeFalse(
                "cache must be cleared even when RunHistory is provided");
        }

        [Test]
        public async Task WriteFailedEndAndCleanup_ClearingOneRun_ShouldNotAffect_OtherRuns()
        {
            var runGuid1 = Guid.NewGuid().ToString();
            var runGuid2 = Guid.NewGuid().ToString();
            var logical1 = Guid.NewGuid().ToString();
            var logical2 = Guid.NewGuid().ToString();
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid1))
                .ReturnsAsync(BuildRunHistoryTData(runGuid1, logical1));
            _runHistoryBllMock
                .Setup(b => b.GetEntityByRunGuid(runGuid2))
                .ReturnsAsync(BuildRunHistoryTData(runGuid2, logical2));

            var service = CreateService();
            await service.SaveRunResult(runGuid1, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 1, 9, 5);
            await service.SaveRunResult(runGuid2, "s", "tc", "c", "step1", "e", "sc", "a", "", "", 2, 9, 5);

            await service.WriteFailedEndAndCleanup(
                runGuid1, null, "s", "tc", "c", 1, 9, 5, "err", "test");

            GetCache().ContainsKey(runGuid1).Should().BeFalse("failed run cache cleared");
            GetCache().ContainsKey(runGuid2).Should().BeTrue("other run's cache intact");
        }
    }
}
