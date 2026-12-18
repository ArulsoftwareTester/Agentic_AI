using FluentAssertions;
using Moq;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class OrchestratorEngineTests
    {
        private Mock<TestCaseBLL> _testCaseBllMock;
        private Mock<TestCaseRunHistoryEntityBLL> _runHistoryBllMock;
        private Mock<TestCaseCurrentRunningBLL> _currentRunningBllMock;
        private Mock<AgentAccountSecretService> _agentServiceMock;
        private Mock<EnvironmentService> _envServiceMock;
        private Mock<ExecutionTraceBLL> _executionTraceBllMock;
        private Mock<TestCaseRunResultBLL> _runResultBllMock;
        private Mock<DebugInfoBLL> _debugBllMock;
        private Mock<SuiteBLL> _suiteBllMock;
        private Mock<CaseExecutionOrchestrator> _orchestratorMock;
        private OrchestratorEngine _engine;

        private const string OpenAiBaseUrl = "https://test-openai.local/v1";
        private const string OpenAiApiKey = "sk-test-key";
        private const string McpBaseUrl = "https://test-mcp.local";

        [SetUp]
        public void Setup()
        {
            _testCaseBllMock = new Mock<TestCaseBLL>();
            _runHistoryBllMock = new Mock<TestCaseRunHistoryEntityBLL>();
            _currentRunningBllMock = new Mock<TestCaseCurrentRunningBLL>();
            _agentServiceMock = new Mock<AgentAccountSecretService>();
            _envServiceMock = new Mock<EnvironmentService>();
            _executionTraceBllMock = new Mock<ExecutionTraceBLL>();
            _runResultBllMock = new Mock<TestCaseRunResultBLL>();
            _debugBllMock = new Mock<DebugInfoBLL>();
            _suiteBllMock = new Mock<SuiteBLL>();
            _orchestratorMock = new Mock<CaseExecutionOrchestrator>(
                MockBehavior.Loose, OpenAiBaseUrl, OpenAiApiKey, McpBaseUrl);

            _engine = new OrchestratorEngine(
                OpenAiBaseUrl,
                OpenAiApiKey,
                McpBaseUrl,
                _testCaseBllMock.Object,
                _runHistoryBllMock.Object,
                _currentRunningBllMock.Object,
                _agentServiceMock.Object,
                _envServiceMock.Object,
                _executionTraceBllMock.Object,
                _runResultBllMock.Object,
                _debugBllMock.Object,
                _suiteBllMock.Object);

            _engine.SetOrchestrator(_orchestratorMock.Object);
        }

        private TestCaseEntity CreateTestCaseEntity(
            long id = 1, string module = "Login", string testName = "LoginPage成功")
        {
            return new TestCaseEntity
            {
                Id = id,
                ProjectId = 100,
                LibraryId = 200,
                Module = module,
                TestName = testName,
                TestCaseDetail = "{\"steps\":[{\"action\":\"click\",\"selector\":\"#login\"}]}",
                TestStepComplete = "{\"steps\":[{\"action\":\"navigate\",\"url\":\"https://example.com\"}]}",
                TestStepCompleteParameter = "param1=val1",
                Priority = 1,
                Status = "Active",
                ExpectedResult = "Login success",
                Preconditions = "User exists",
                RoleId = "admin"
            };
        }

        private AgentAccountSecretEntity CreateAgentSecret(long id = 1, long envId = 10)
        {
            return new AgentAccountSecretEntity
            {
                Id = id,
                EnvironmentId = envId,
                AccountName = "testuser",
                Secret = "testpassword",
                ExtensionSecret = "extsecret"
            };
        }

        private EnvironmentEntity CreateEnvironment(long id = 10, string url = "https://example.com")
        {
            return new EnvironmentEntity
            {
                Id = id,
                TargetServerURL = url
            };
        }

        private void SetupSuccessMocks(
            TestCaseEntity tc, AgentAccountSecretEntity agentSecret, EnvironmentEntity env)
        {
            _testCaseBllMock
                .Setup(b => b.GetEntity(tc.Id ?? 1))
                .ReturnsAsync(new TData<TestCaseEntity> { Data = tc, Tag = 1 });

            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()))
                .ReturnsAsync(new TData<string> { Data = tc.Id?.ToString() ?? "1", Tag = 1 });

            _runHistoryBllMock
                .Setup(b => b.GetLatestByTestCaseId(It.IsAny<long>()))
                .ReturnsAsync(new TData<TestCaseRunHistoryEntity> { Tag = 0 });

            _agentServiceMock
                .Setup(s => s.GetAgentAccountSecretByTestCaseRunHistoryEntity(
                    It.IsAny<TestCaseRunHistoryEntity>()))
                .ReturnsAsync(agentSecret);

            _envServiceMock
                .Setup(s => s.GetEntity(agentSecret.EnvironmentId ?? 10))
                .ReturnsAsync(env);

            _currentRunningBllMock
                .Setup(b => b.GetList(It.IsAny<TestCaseCurrentRunningListParam>()))
                .ReturnsAsync(new TData<List<TestCaseCurrentRunningEntity>> { Tag = 0 });

            _currentRunningBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseCurrentRunningEntity>()))
                .ReturnsAsync(new TData<string> { Data = "1", Tag = 1 });

            _executionTraceBllMock
                .Setup(t => t.WriteTraceAsync(
                    It.IsAny<string>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()))
                .ReturnsAsync(new TData<string> { Tag = 1 });

            _orchestratorMock
                .Setup(o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()))
                .Returns(Task.FromResult(new CaseExecutionResult
                {
                    TotalSteps = 5,
                    PassedSteps = 5,
                    FailedSteps = 0,
                    SkippedSteps = 0,
                    IsSuccess = true
                }));
        }

        [Test]
        public async Task ExecuteAsync_TestCaseNotFound_ShouldReturnError()
        {
            _testCaseBllMock
                .Setup(b => b.GetEntity(999))
                .ReturnsAsync(new TData<TestCaseEntity> { Tag = 0 });

            var result = await _engine.ExecuteAsync(
                testCaseId: 999, suiteId: 500);

            result.Success.Should().BeFalse();
            result.ErrorMessage.Should().Contain("not found");
            result.TestCaseId.Should().Be(999);

            _orchestratorMock.Verify(
                o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()),
                Times.Never);
        }

        [Test]
        public async Task ExecuteAsync_NoAgentAccountSecret_ShouldReturnError()
        {
            var tc = CreateTestCaseEntity();
            _testCaseBllMock
                .Setup(b => b.GetEntity(tc.Id ?? 1))
                .ReturnsAsync(new TData<TestCaseEntity> { Data = tc, Tag = 1 });

            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()))
                .ReturnsAsync(new TData<string> { Data = "1", Tag = 1 });

            _agentServiceMock
                .Setup(s => s.GetAgentAccountSecretByTestCaseRunHistoryEntity(
                    It.IsAny<TestCaseRunHistoryEntity>()))
                .ReturnsAsync((AgentAccountSecretEntity)null);

            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.Is<TestCaseRunHistoryEntity>(
                    h => h.RunStatus == TestCaseRunStatus.Finished)))
                .ReturnsAsync(new TData<string> { Data = "1", Tag = 1 });

            var result = await _engine.ExecuteAsync(
                testCaseId: 1, suiteId: 500, environmentId: 10);

            result.Success.Should().BeFalse();
            result.ErrorMessage.Should().Contain("AgentAccountSecret");

            _orchestratorMock.Verify(
                o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()),
                Times.Never);
        }

        [Test]
        public async Task ExecuteAsync_RunHistory_CorrectStatusTransitions()
        {
            var tc = CreateTestCaseEntity();
            var agentSecret = CreateAgentSecret();
            var env = CreateEnvironment();
            SetupSuccessMocks(tc, agentSecret, env);

            var historyStatusSequence = new List<TestCaseRunStatus>();
            _runHistoryBllMock
                .Setup(b => b.SaveForm(It.IsAny<TestCaseRunHistoryEntity>()))
                .Callback<TestCaseRunHistoryEntity>(h =>
                {
                    if (h.RunStatus == TestCaseRunStatus.Running
                        || h.RunStatus == TestCaseRunStatus.Finished)
                    {
                        historyStatusSequence.Add(h.RunStatus);
                    }
                })
                .ReturnsAsync(new TData<string> { Data = "1", Tag = 1 });

            await _engine.ExecuteAsync(testCaseId: 1, suiteId: 500, environmentId: 10);

            historyStatusSequence.Should().Contain(TestCaseRunStatus.Running);
        }

        #region DebugMode 视频录制开关 — Suite.DebugMode 透传到 inputs["debugMode"]

        /// <summary>
        /// Suite.DebugMode=1 时，inputs["debugMode"] 应为 "1"
        /// 验证 OrchestratorEngine 正确从 SuiteBLL 查询 DebugMode 并透传给 inputs 字典
        /// </summary>
        [Test]
        public async Task ExecuteAsync_SuiteDebugMode1_InputsShouldContainDebugMode1()
        {
            var tc = CreateTestCaseEntity();
            var agentSecret = CreateAgentSecret();
            var env = CreateEnvironment();
            SetupSuccessMocks(tc, agentSecret, env);

            _suiteBllMock
                .Setup(b => b.GetEntity(500))
                .ReturnsAsync(new TData<SuiteEntity>
                {
                    Data = new SuiteEntity { Id = 500, DebugMode = 1 },
                    Tag = 1
                });

            Dictionary<string, string> capturedInputs = null;
            _orchestratorMock
                .Setup(o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()))
                .Callback<Dictionary<string, string>, long, CancellationToken>(
                    (inputs, _, _) => capturedInputs = inputs)
                .Returns(Task.FromResult(new CaseExecutionResult
                {
                    TotalSteps = 1, PassedSteps = 1, IsSuccess = true
                }));

            await _engine.ExecuteAsync(testCaseId: 1, suiteId: 500, environmentId: 10);

            capturedInputs.Should().NotBeNull();
            capturedInputs.ContainsKey("debugMode").Should().BeTrue();
            capturedInputs["debugMode"].Should().Be("1");
            _suiteBllMock.Verify(b => b.GetEntity(500), Times.Once);
        }

        /// <summary>
        /// Suite.DebugMode=0 时，inputs["debugMode"] 应为 "0"（默认不录制视频）
        /// </summary>
        [Test]
        public async Task ExecuteAsync_SuiteDebugMode0_InputsShouldContainDebugMode0()
        {
            var tc = CreateTestCaseEntity();
            var agentSecret = CreateAgentSecret();
            var env = CreateEnvironment();
            SetupSuccessMocks(tc, agentSecret, env);

            _suiteBllMock
                .Setup(b => b.GetEntity(500))
                .ReturnsAsync(new TData<SuiteEntity>
                {
                    Data = new SuiteEntity { Id = 500, DebugMode = 0 },
                    Tag = 1
                });

            Dictionary<string, string> capturedInputs = null;
            _orchestratorMock
                .Setup(o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()))
                .Callback<Dictionary<string, string>, long, CancellationToken>(
                    (inputs, _, _) => capturedInputs = inputs)
                .Returns(Task.FromResult(new CaseExecutionResult
                {
                    TotalSteps = 1, PassedSteps = 1, IsSuccess = true
                }));

            await _engine.ExecuteAsync(testCaseId: 1, suiteId: 500, environmentId: 10);

            capturedInputs.Should().NotBeNull();
            capturedInputs["debugMode"].Should().Be("0");
        }

        /// <summary>
        /// SuiteBLL 抛异常时，应 fallback 到 debugMode="0" 且不阻断主流程
        /// （视频录制是辅助功能，不应让 Suite 查询失败导致整个用例失败）
        /// </summary>
        [Test]
        public async Task ExecuteAsync_SuiteBllThrows_FallbackToDebugMode0AndContinue()
        {
            var tc = CreateTestCaseEntity();
            var agentSecret = CreateAgentSecret();
            var env = CreateEnvironment();
            SetupSuccessMocks(tc, agentSecret, env);

            _suiteBllMock
                .Setup(b => b.GetEntity(500))
                .ThrowsAsync(new InvalidOperationException("DB connection lost"));

            Dictionary<string, string> capturedInputs = null;
            _orchestratorMock
                .Setup(o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()))
                .Callback<Dictionary<string, string>, long, CancellationToken>(
                    (inputs, _, _) => capturedInputs = inputs)
                .Returns(Task.FromResult(new CaseExecutionResult
                {
                    TotalSteps = 1, PassedSteps = 1, IsSuccess = true
                }));

            // 不应抛异常
            var result = await _engine.ExecuteAsync(testCaseId: 1, suiteId: 500, environmentId: 10);

            result.Success.Should().BeTrue("Suite 查询失败不应阻断主流程");
            capturedInputs.Should().NotBeNull();
            capturedInputs["debugMode"].Should().Be("0", "异常时应 fallback 到默认值 0");
        }

        /// <summary>
        /// suiteId=0 (未指定 Suite) 时不应查询 SuiteBLL，debugMode 默认为 "0"
        /// </summary>
        [Test]
        public async Task ExecuteAsync_SuiteIdZero_ShouldNotQuerySuiteBll()
        {
            var tc = CreateTestCaseEntity();
            var agentSecret = CreateAgentSecret();
            var env = CreateEnvironment();
            SetupSuccessMocks(tc, agentSecret, env);

            Dictionary<string, string> capturedInputs = null;
            _orchestratorMock
                .Setup(o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()))
                .Callback<Dictionary<string, string>, long, CancellationToken>(
                    (inputs, _, _) => capturedInputs = inputs)
                .Returns(Task.FromResult(new CaseExecutionResult
                {
                    TotalSteps = 1, PassedSteps = 1, IsSuccess = true
                }));

            await _engine.ExecuteAsync(testCaseId: 1, suiteId: 0, environmentId: 10);

            _suiteBllMock.Verify(b => b.GetEntity(It.IsAny<long>()), Times.Never,
                "suiteId=0 时不应调用 SuiteBLL.GetEntity");
            capturedInputs.Should().NotBeNull();
            capturedInputs["debugMode"].Should().Be("0");
        }

        /// <summary>
        /// Suite 查询返回 null (Suite 不存在) 时，debugMode 应 fallback 到 "0"
        /// </summary>
        [Test]
        public async Task ExecuteAsync_SuiteNotFound_FallbackToDebugMode0()
        {
            var tc = CreateTestCaseEntity();
            var agentSecret = CreateAgentSecret();
            var env = CreateEnvironment();
            SetupSuccessMocks(tc, agentSecret, env);

            _suiteBllMock
                .Setup(b => b.GetEntity(999))
                .ReturnsAsync(new TData<SuiteEntity> { Data = null, Tag = 0 });

            Dictionary<string, string> capturedInputs = null;
            _orchestratorMock
                .Setup(o => o.ExecuteCaseAsync(
                    It.IsAny<Dictionary<string, string>>(),
                    It.IsAny<long>(),
                    It.IsAny<CancellationToken>()))
                .Callback<Dictionary<string, string>, long, CancellationToken>(
                    (inputs, _, _) => capturedInputs = inputs)
                .Returns(Task.FromResult(new CaseExecutionResult
                {
                    TotalSteps = 1, PassedSteps = 1, IsSuccess = true
                }));

            await _engine.ExecuteAsync(testCaseId: 1, suiteId: 999, environmentId: 10);

            capturedInputs.Should().NotBeNull();
            capturedInputs["debugMode"].Should().Be("0");
        }

        #endregion
    }
}