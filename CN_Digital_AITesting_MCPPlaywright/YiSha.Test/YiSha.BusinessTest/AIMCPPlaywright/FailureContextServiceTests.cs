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
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P1: FailureContextService.GetFailureContextAsync 跨 case 失败教训复用单元测试。
    ///
    /// 核心规则：
    ///   - 同 TestCaseId 历史 IssueSummary 优先（专属本 case 失败历史）
    ///   - 同 Project + 同 ErrorPattern 跨 case 复用（追加 [CrossCaseKnownGaps] 段）
    ///   - 整体 2000 字符截断保护
    ///
    /// 测试场景：
    ///   - 无 RunHistory → 返回空 context
    ///   - 无 Failed RunHistory → 返回空 context
    ///   - 有 Failed RunHistory + 无 CrossCase → 只填充 PreviousFailureSummary
    ///   - projectId=0 → 不查 CrossCase
    ///   - 有 CrossCase 数据 → 追加 [CrossCaseKnownGaps] 段
    ///   - 整体超 2000 字符 → 截断 + "..."
    ///   - CapabilityGapBLL 异常 → 不影响主流程
    /// </summary>
    [TestFixture]
    public class FailureContextServiceTests
    {
        private Mock<TestCaseRunHistoryEntityBLL> _runHistoryBllMock;
        private Mock<ExecutionTraceBLL> _traceBllMock;
        private Mock<TestCaseRunResultBLL> _runResultBllMock;
        private Mock<CapabilityGapBLL> _gapBllMock;
        private FailureContextService _service;
        private List<TestCaseRunHistoryEntity> _historyStorage;

        [SetUp]
        public void Setup()
        {
            _historyStorage = new List<TestCaseRunHistoryEntity>();

            _runHistoryBllMock = new Mock<TestCaseRunHistoryEntityBLL>();
            _traceBllMock = new Mock<ExecutionTraceBLL>();
            _runResultBllMock = new Mock<TestCaseRunResultBLL>();
            _gapBllMock = new Mock<CapabilityGapBLL>();

            /* RunHistoryBLL.GetList: 按 TestCaseId+SuiteId 过滤 */
            _runHistoryBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunHistoryParam>()))
                .Returns<TestCaseRunHistoryParam>(p =>
                {
                    var q = _historyStorage.AsEnumerable();
                    if (p?.TestCaseId > 0)
                        q = q.Where(e => e.TestCaseId == p.TestCaseId);
                    if (p?.SuiteId > 0)
                        q = q.Where(e => e.SuiteId == 0 || e.SuiteId == p.SuiteId);
                    return Task.FromResult(new TData<List<TestCaseRunHistoryEntity>>
                    {
                        Data = q.ToList()
                    });
                });

            /* ExecutionTraceBLL.GetLastFailureTraceAsync: 默认返回空 */
            _traceBllMock
                .Setup(b => b.GetLastFailureTraceAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(new TData<ExecutionTraceEntity> { Data = null });

            /* RunResultBLL.GetList: 默认返回空 */
            _runResultBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunResultListParam>()))
                .ReturnsAsync(new TData<List<TestCaseRunResultEntity>> { Data = new List<TestCaseRunResultEntity>() });

            /* CapabilityGapBLL.GetAuditClueForPromptAsync: 默认返回空 */
            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("");

            _service = new FailureContextService(
                _runHistoryBllMock.Object,
                _traceBllMock.Object,
                _runResultBllMock.Object,
                _gapBllMock.Object);
        }

        /// <summary>辅助：构造一个 RunHistory entity</summary>
        private TestCaseRunHistoryEntity MakeRunHistory(
            long id, long testCaseId, long suiteId,
            TestCaseRunStatus status, TestCaseRunResult result,
            string runGuid, string issueSummary = null,
            DateTime? createTime = null)
        {
            return new TestCaseRunHistoryEntity
            {
                Id = id,
                TestCaseId = testCaseId,
                SuiteId = suiteId,
                RunStatus = status,
                RunResult = result,
                RunGuid = runGuid,
                IssueSummary = issueSummary ?? string.Empty,
                BaseCreateTime = createTime ?? DateTime.Now
            };
        }

        [Test]
        public async Task GetFailureContextAsync_NoRunHistory_ShouldReturnEmptyContext()
        {
            /* 无 RunHistory → 返回空 context */
            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.HasFailureContext.Should().BeFalse();
            ctx.PreviousRunGuid.Should().BeEmpty();
            ctx.PreviousFailureSummary.Should().BeEmpty();
        }

        [Test]
        public async Task GetFailureContextAsync_NoFailedRunHistory_ShouldReturnEmptyContext()
        {
            /* 只有 Success 的 RunHistory → 返回空 context */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Success,
                runGuid: "rg-1"));

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.HasFailureContext.Should().BeFalse();
        }

        [Test]
        public async Task GetFailureContextAsync_WithFailedRun_ShouldFillPreviousFailureSummary()
        {
            /* 同 TestCaseId 有 Failed RunHistory → 填充 PreviousRunGuid + PreviousFailureSummary */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-fail-1",
                issueSummary: "Element not found: timeout on login button"));

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.PreviousRunGuid.Should().Be("rg-fail-1");
            ctx.PreviousFailureSummary.Should().Contain("Element not found");
            ctx.PreviousFailureSummary.Should().Contain("login button");
        }

        [Test]
        public async Task GetFailureContextAsync_MultipleFailedRuns_ShouldPickLatest()
        {
            /* 多条 Failed 记录应取 BaseCreateTime 最新的 */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-old",
                issueSummary: "old failure",
                createTime: DateTime.Now.AddHours(-2)));

            _historyStorage.Add(MakeRunHistory(
                id: 2, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-new",
                issueSummary: "new failure",
                createTime: DateTime.Now.AddHours(-1)));

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.PreviousRunGuid.Should().Be("rg-new");
            ctx.PreviousFailureSummary.Should().Contain("new failure");
        }

        [Test]
        public async Task GetFailureContextAsync_ProjectIdZero_ShouldNotQueryCrossCase()
        {
            /* projectId=0 → 不应调用 CapabilityGapBLL */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "fail"));

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            _gapBllMock.Verify(
                b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()),
                Times.Never,
                "projectId=0 时不应查询 CapabilityGap");
            ctx.PreviousFailureSummary.Should().NotContain("[CrossCaseKnownGaps]");
        }

        [Test]
        public async Task GetFailureContextAsync_WithCrossCaseData_ShouldAppendCrossCaseSection()
        {
            /* 有 CrossCase 数据 → 追加 [CrossCaseKnownGaps] 段 */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "本 case 失败"));

            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("[context=login] Timeout 5000ms (count=3)");

            var ctx = await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 42, errorPattern: "Timeout");

            ctx.PreviousFailureSummary.Should().Contain("本 case 失败");
            ctx.PreviousFailureSummary.Should().Contain("[CrossCaseKnownGaps]");
            ctx.PreviousFailureSummary.Should().Contain("Timeout 5000ms");

            _gapBllMock.Verify(
                b => b.GetAuditClueForPromptAsync("pid_42", null, "Timeout", 3),
                Times.Once);
        }

        [Test]
        public async Task GetFailureContextAsync_CrossCaseEmpty_ShouldNotAppendSection()
        {
            /* CapabilityGapBLL 返回空 → 不追加 [CrossCaseKnownGaps] 段 */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "本 case 失败"));

            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("");

            var ctx = await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 42, errorPattern: null);

            ctx.PreviousFailureSummary.Should().NotContain("[CrossCaseKnownGaps]");
            ctx.PreviousFailureSummary.Should().Be("本 case 失败");
        }

        [Test]
        public async Task GetFailureContextAsync_CrossCaseWhitespace_ShouldNotAppendSection()
        {
            /* CapabilityGapBLL 返回纯空白 → 不追加 */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "fail"));

            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("   \n  \n  ");

            var ctx = await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 42, errorPattern: null);

            ctx.PreviousFailureSummary.Should().NotContain("[CrossCaseKnownGaps]");
        }

        [Test]
        public async Task GetFailureContextAsync_CrossCaseBllThrows_ShouldNotAffectMainFlow()
        {
            /* CapabilityGapBLL 抛异常 → 主流程不受影响（仍填充 PreviousFailureSummary） */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "本 case 失败"));

            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ThrowsAsync(new Exception("db down"));

            var ctx = await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 42, errorPattern: null);

            ctx.PreviousFailureSummary.Should().Be("本 case 失败",
                "CapabilityGap 异常不应影响主流程");
            ctx.PreviousRunGuid.Should().Be("rg-1");
        }

        [Test]
        public async Task GetFailureContextAsync_LongSummary_ShouldTruncateAt2000Chars()
        {
            /* 整体超 2000 字符应截断 + "..." */
            string longSummary = new string('a', 1900);
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: longSummary));

            /* CrossCase 返回 500 字符 → 总长度 1900+500+开头标记 > 2000 → 截断 */
            string crossCase = new string('b', 500);
            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync(crossCase);

            var ctx = await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 42, errorPattern: null);

            ctx.PreviousFailureSummary.Length.Should().BeLessOrEqualTo(2000,
                "整体不应超过 2000 字符");
            ctx.PreviousFailureSummary.Should().EndWith("...");
        }

        [Test]
        public async Task GetFailureContextAsync_SummaryTooLong_NoRoomForCrossCase_ShouldSkipCrossCase()
        {
            /* PreviousFailureSummary 本身已接近 2000 字符 → 剩余空间 < 50 → 跳过 CrossCase */
            string almostFullSummary = new string('a', 1980);
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: almostFullSummary));

            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("some cross case clue");

            var ctx = await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 42, errorPattern: null);

            /* 剩余空间 = 2000 - 1980 = 20 < 50 → 不追加 */
            ctx.PreviousFailureSummary.Should().NotContain("[CrossCaseKnownGaps]");
            ctx.PreviousFailureSummary.Should().Be(almostFullSummary);
        }

        [Test]
        public async Task GetFailureContextAsync_NullIssueSummary_ShouldHandleGracefully()
        {
            /* IssueSummary=null 应被替换为空字符串 */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: null));

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.PreviousRunGuid.Should().Be("rg-1");
            ctx.PreviousFailureSummary.Should().BeEmpty();
        }

        [Test]
        public async Task GetFailureContextAsync_WithExecutionTrace_ShouldFillPhaseAndDetails()
        {
            /* 有 ExecutionTrace → 填充 PreviousFailurePhase + PreviousFailureDetails */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "fail"));

            _traceBllMock
                .Setup(b => b.GetLastFailureTraceAsync(1, 1))
                .ReturnsAsync(new TData<ExecutionTraceEntity>
                {
                    Data = new ExecutionTraceEntity
                    {
                        Phase = "MCP_TOOL_CALL",
                        ErrorMessage = "Timeout 5000ms on locator"
                    }
                });

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.PreviousFailurePhase.Should().Be("MCP_TOOL_CALL");
            ctx.PreviousFailureDetails.Should().Contain("Timeout 5000ms");
        }

        [Test]
        public async Task GetFailureContextAsync_WithRunResults_ShouldFillFailedSteps()
        {
            /* 有失败 RunResult → 填充 PreviousFailedSteps */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "fail"));

            /* 构造一个失败的 RunResult（status=failed） */
            string failedActual = SecurityHelper.Base64Encoded(
                "{\"status\":\"failed\",\"error\":\"element not visible\"}");

            _runResultBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunResultListParam>()))
                .ReturnsAsync(new TData<List<TestCaseRunResultEntity>>
                {
                    Data = new List<TestCaseRunResultEntity>
                    {
                        new TestCaseRunResultEntity
                        {
                            TestCaseId = 1,
                            RunGuid = "rg-1",
                            TestSteps = "1",
                            ActualResult = failedActual
                        }
                    }
                });

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.PreviousFailedSteps.Should().NotBeEmpty();
            ctx.PreviousFailedSteps[0].StepNo.Should().Be("1");
            ctx.PreviousFailedSteps[0].ErrorMessage.Should().Contain("element not visible");
        }

        [Test]
        public async Task GetFailureContextAsync_RunResultsWithPassedStatus_ShouldNotIncludeInFailedSteps()
        {
            /* status=passed 的 RunResult 不应进入 PreviousFailedSteps */
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "fail"));

            string passedActual = SecurityHelper.Base64Encoded("{\"status\":\"passed\"}");

            _runResultBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunResultListParam>()))
                .ReturnsAsync(new TData<List<TestCaseRunResultEntity>>
                {
                    Data = new List<TestCaseRunResultEntity>
                    {
                        new TestCaseRunResultEntity
                        {
                            TestCaseId = 1,
                            RunGuid = "rg-1",
                            TestSteps = "1",
                            ActualResult = passedActual
                        }
                    }
                });

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.PreviousFailedSteps.Should().BeEmpty("passed 步骤不应进入 FailedSteps");
        }

        [Test]
        public async Task GetFailureContextAsync_RunHistoryBllThrows_ShouldReturnEmptyContext()
        {
            /* RunHistoryBLL 抛异常 → 返回空 context，不传播异常 */
            _runHistoryBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseRunHistoryParam>()))
                .ThrowsAsync(new Exception("db down"));

            var ctx = await _service.GetFailureContextAsync(testCaseId: 1, suiteId: 1);

            ctx.HasFailureContext.Should().BeFalse();
        }

        [Test]
        public async Task GetFailureContextAsync_CrossCaseErrorPatternPassed_ShouldBeUsedInQuery()
        {
            /* 验证 errorPattern 参数被正确传递给 CapabilityGapBLL */
            string capturedErrorPattern = null;
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "fail"));

            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .Returns<string, string, string, int>((p, c, ep, n) =>
                {
                    capturedErrorPattern = ep;
                    return Task.FromResult("");
                });

            await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 1, errorPattern: "Timeout_5000ms");

            capturedErrorPattern.Should().Be("Timeout_5000ms");
        }

        [Test]
        public async Task GetFailureContextAsync_ProjectIdPositive_ShouldUsePidPrefix()
        {
            /* 验证 projectKey 格式为 "pid_{projectId}" */
            string capturedProjectKey = null;
            _historyStorage.Add(MakeRunHistory(
                id: 1, testCaseId: 1, suiteId: 1,
                status: TestCaseRunStatus.Finished,
                result: TestCaseRunResult.Failure,
                runGuid: "rg-1",
                issueSummary: "fail"));

            _gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .Returns<string, string, string, int>((p, c, ep, n) =>
                {
                    capturedProjectKey = p;
                    return Task.FromResult("");
                });

            await _service.GetFailureContextAsync(
                testCaseId: 1, suiteId: 1, projectId: 999, errorPattern: null);

            capturedProjectKey.Should().Be("pid_999");
        }
    }
}
