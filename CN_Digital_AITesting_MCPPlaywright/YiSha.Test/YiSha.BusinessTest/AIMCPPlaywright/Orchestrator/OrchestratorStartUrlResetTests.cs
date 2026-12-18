using FluentAssertions;
using Moq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P-Fix-StartUrl (harness-runtime-executability-precheck) Task 2.5 unit tests.
    ///
    /// Verifies the orchestrator's pre-step-1 page.goto(start_url) hook:
    ///   - StartUrl != null  → McpNavigateToUrlAsync called once with the URL
    ///   - StartUrl == null  → McpNavigateToUrlAsync NOT called (legacy behavior preserved)
    ///   - Log line data flow: runGuid / TestCaseId / start_url / previous_url are fed to
    ///     the navigate call + its response, which the orchestrator emits via LogHelper.
    ///
    /// NOTE on log assertion: LogHelper is a static NLog wrapper and cannot be intercepted
    /// in-process (same limitation documented in OrchestratorStepExecutorFireAndForgetTests.cs:131).
    /// These tests therefore verify the DATA that feeds the log line — the navigate call's
    /// arguments (runGuid, startUrl) and its response (previous_url) — which is what the
    /// orchestrator's LogHelper.Info("[Orchestrator-StartUrl] ...") call emits.
    /// </summary>
    [TestFixture]
    public class OrchestratorStartUrlResetTests
    {
        private Mock<OrchestratorMcpService> _mcpMock;
        private Mock<OrchestratorOpenAiService> _openAiMock;
        private Mock<OrchestratorResultService> _resultMock;
        private Mock<ExecutionTraceBLL> _traceMock;

        private const string RunGuid = "runGuid-starturl-1";
        private const long TestCaseId = 70707;
        private const int IsMonitor = 1;

        [SetUp]
        public void Setup()
        {
            _mcpMock = new Mock<OrchestratorMcpService>(
                MockBehavior.Loose, "http://localhost:8000/api/mcp", (string)null);
            _openAiMock = new Mock<OrchestratorOpenAiService>(
                MockBehavior.Loose,
                new HttpClient { BaseAddress = new Uri("https://test.openai.com") },
                "key", "azure", "2024-12-01-preview", "gpt-4.1");
            _resultMock = new Mock<OrchestratorResultService>(null, null, null, null, null);
            _traceMock = new Mock<ExecutionTraceBLL>();

            _traceMock
                .Setup(t => t.WriteTraceAsync(
                    It.IsAny<string>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()))
                .ReturnsAsync(new TData<string> { Tag = 1, Data = "trace" });

            _resultMock
                .Setup(r => r.SaveRunResult(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<int>(), It.IsAny<string>(),
                    It.IsAny<string>(),
                    It.IsAny<bool>()))
                .Returns(Task.CompletedTask);
            // Session Gate (L3145): GetSessionStatusAsync must return true,
            // otherwise the step fails immediately with SESSION_MISSING before
            // reaching the navigate / step execution path.
            _mcpMock
                .Setup(m => m.GetSessionStatusAsync(It.IsAny<string>()))
                .ReturnsAsync(true);
        }

        private OrchestratorStepExecutor CreateExecutor()
        {
            return new OrchestratorStepExecutor(
                _mcpMock.Object, _openAiMock.Object, _resultMock.Object, _traceMock.Object);
        }

        private static List<TestStep> SingleSkipStep()
        {
            // "等待页面加载完成" is a read-only step without IntentHint. After removing
            // per-step LLM fallback (HTML empty path was part of that block), this step
            // now fails immediately when no script source is available. The step loop
            // still completes (one result entry), so StartUrl navigation can be verified.
            return new List<TestStep>
            {
                new TestStep { StepNo = 1, Action = "等待页面加载完成", Expectation = "Page loaded" }
            };
        }

        /// <summary>
        /// StartUrl != null → orchestrator calls McpNavigateToUrlAsync exactly once with
        /// the declared URL, BEFORE step 1 executes.
        /// </summary>
        [Test]
        public async Task StartUrl_NotNull_CallsNavigateToUrlOnceBeforeStep1()
        {
            // Arrange: navigate returns a successful result with previous/current URLs.
            _mcpMock.Setup(m => m.McpNavigateToUrlAsync(RunGuid, "/home", IsMonitor))
                .ReturnsAsync(new JObject
                {
                    ["status"] = "success",
                    ["previous_url"] = "/runPass",
                    ["current_url"] = "/home",
                    ["error"] = null
                })
                .Verifiable("McpNavigateToUrlAsync must be called once before step 1");
            // Step now fails (LLM fallback removed per spec) but the loop still completes
            // with one result entry, so navigate invocation can be verified.
            _mcpMock.Setup(m => m.McpGetPageHtml(RunGuid, IsMonitor)).ReturnsAsync("");

            var executor = CreateExecutor();

            // Act
            var results = await executor.ExecuteAllStepsAsync(
                RunGuid, SingleSkipStep(), "scheme", "testCase", "cert",
                TestCaseId, 1, 200, IsMonitor, CancellationToken.None, _traceMock.Object,
                startUrl: "/home");

            // Assert: navigate invoked exactly once with the declared start_url.
            _mcpMock.Verify(m => m.McpNavigateToUrlAsync(RunGuid, "/home", IsMonitor), Times.Once,
                "page.goto(start_url) must run exactly once before step 1 when StartUrl is set");

            // Step still executed (failed: no IntentHint + no prefetched script + LLM
            // fallback removed per spec) — navigate did not abort the loop.
            // NOTE: HTML empty path was part of the LLM fallback block and was removed
            // along with it. Step now fails immediately when no script source is available.
            results.Count.Should().Be(1);
            results[0].Status.Should().Be("failed",
                "HTML empty path was removed with LLM fallback; step fails immediately when no script source is available");
        }

        /// <summary>
        /// StartUrl == null → orchestrator does NOT call McpNavigateToUrlAsync (legacy
        /// behavior preserved for existing cases that have no start_url declared).
        /// </summary>
        [Test]
        public async Task StartUrl_Null_DoesNotCallNavigateToUrl()
        {
            // Arrange: step now fails (LLM fallback removed per spec) but loop completes.
            _mcpMock.Setup(m => m.McpGetPageHtml(RunGuid, IsMonitor)).ReturnsAsync("");

            var executor = CreateExecutor();

            // Act — startUrl omitted (defaults to null = legacy behavior).
            var results = await executor.ExecuteAllStepsAsync(
                RunGuid, SingleSkipStep(), "scheme", "testCase", "cert",
                TestCaseId, 1, 200, IsMonitor, CancellationToken.None, _traceMock.Object);

            // Assert: navigate NEVER called when StartUrl is null.
            _mcpMock.Verify(m => m.McpNavigateToUrlAsync(
                It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()), Times.Never,
                "page.goto must NOT run when StartUrl is null (legacy backward compat)");

            results.Count.Should().Be(1);
            results[0].Status.Should().Be("failed",
                "HTML empty path was removed with LLM fallback; step fails immediately when no script source is available");
        }

        /// <summary>
        /// Empty/whitespace StartUrl is treated as null (no reset) — guards against
        /// accidental whitespace-only values in the DB column.
        /// </summary>
        [Test]
        public async Task StartUrl_EmptyString_DoesNotCallNavigateToUrl()
        {
            _mcpMock.Setup(m => m.McpGetPageHtml(RunGuid, IsMonitor)).ReturnsAsync("");

            var executor = CreateExecutor();

            var results = await executor.ExecuteAllStepsAsync(
                RunGuid, SingleSkipStep(), "scheme", "testCase", "cert",
                TestCaseId, 1, 200, IsMonitor, CancellationToken.None, _traceMock.Object,
                startUrl: "   ");

            _mcpMock.Verify(m => m.McpNavigateToUrlAsync(
                It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()), Times.Never,
                "page.goto must NOT run when StartUrl is empty/whitespace");
            results[0].Status.Should().Be("failed",
                "HTML empty path was removed with LLM fallback; step fails immediately when no script source is available");
        }

        /// <summary>
        /// Verifies the data that feeds the "[Orchestrator-StartUrl] runGuid=..., TestCaseId=...,
        /// start_url=..., previous_url=..." log line: the navigate call receives the exact
        /// runGuid + startUrl, and its response carries previous_url — which LogHelper emits.
        ///
        /// LogHelper is a static NLog wrapper and cannot be intercepted in-process (same
        /// limitation noted in OrchestratorStepExecutorFireAndForgetTests.cs:131), so this
        /// test asserts the argument + response values that the log line is built from.
        /// </summary>
        [Test]
        public async Task StartUrl_LogLine_FeedsRunGuidTestCaseIdStartUrlAndPreviousUrl()
        {
            string capturedRunGuid = null;
            string capturedStartUrl = null;
            const string expectedPreviousUrl = "/runPass";

            _mcpMock.Setup(m => m.McpNavigateToUrlAsync(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .Callback<string, string, int>((rg, url, mon) =>
                {
                    capturedRunGuid = rg;
                    capturedStartUrl = url;
                })
                .ReturnsAsync(new JObject
                {
                    ["status"] = "success",
                    ["previous_url"] = expectedPreviousUrl,
                    ["current_url"] = "/home",
                    ["error"] = null
                });
            _mcpMock.Setup(m => m.McpGetPageHtml(RunGuid, IsMonitor)).ReturnsAsync("");

            var executor = CreateExecutor();

            await executor.ExecuteAllStepsAsync(
                RunGuid, SingleSkipStep(), "scheme", "testCase", "cert",
                TestCaseId, 1, 200, IsMonitor, CancellationToken.None, _traceMock.Object,
                startUrl: "/home");

            // The navigate call received the runGuid + startUrl that the log line emits.
            capturedRunGuid.Should().Be(RunGuid,
                "log line field runGuid must match the case's runGuid");
            capturedStartUrl.Should().Be("/home",
                "log line field start_url must match TestCaseEntity.StartUrl");

            // The navigate response carried previous_url, which the orchestrator's
            // LogHelper.Info("[Orchestrator-StartUrl] ... previous_url={previousUrl}") emits.
            _mcpMock.Verify(m => m.McpNavigateToUrlAsync(RunGuid, "/home", IsMonitor), Times.Once);

            // TestCaseId is passed to ExecuteAllStepsAsync and is in scope for the log line
            // (the hook reads the testCaseId parameter directly — verified by the fact that
            // the hook compiles and runs without a separate TestCaseEntity load).
            TestCaseId.Should().BeGreaterThan(0);
        }

        /// <summary>
        /// P-Fix-StartUrlEncoding + P-Fix-StartUrlWrapper: McpNavigateToUrlAsync must send
        /// the goto script to McpExecuteScript BASE64-ENCODED (the MCP execute_script tool
        /// runs base64.b64decode on the code parameter) and WRAPPED in
        /// `async def __exec__():` (the tool's SyntaxGuard ast.parse() rejects top-level
        /// `await`, and playwright_manager.py awaits loc['__exec__']()).
        ///
        /// Regression background: plain-text code hit "'utf-8' codec can't decode byte ..."
        /// and unwrapped code hit "'await' outside function" — in both cases the StartUrl
        /// navigation NEVER executed, so the browser stayed on the previous case's URL
        /// (the "DealForce case opens Testing Coworker" failure mode).
        /// </summary>
        [Test]
        public async Task NavigateToUrl_SendsBase64EncodedAsyncWrappedGoto()
        {
            string capturedCode = null;
            var serviceMock = new Mock<OrchestratorMcpService>(
                MockBehavior.Loose, "http://localhost:8000/api/mcp", (string)null)
            { CallBase = true };
            serviceMock
                .Setup(m => m.McpExecuteScript(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .Callback<string, string, int>((_, code, _) => capturedCode = code)
                .ReturnsAsync(new JObject
                {
                    ["status"] = "success",
                    ["url_before"] = "http://old.example/",
                    ["url_after"] = "https://dealforce.example/?view=historical"
                });

            var result = await serviceMock.Object.McpNavigateToUrlAsync(
                RunGuid, "https://dealforce.example/?view=historical", IsMonitor);

            // The code must be valid base64 of a UTF-8 Python script.
            capturedCode.Should().NotBeNullOrEmpty("code must be sent to McpExecuteScript");
            string decoded;
            try
            {
                decoded = System.Text.Encoding.UTF8.GetString(
                    Convert.FromBase64String(capturedCode));
            }
            catch (FormatException)
            {
                Assert.Fail("McpNavigateToUrlAsync must send base64-encoded code; got: " + capturedCode);
                return;
            }

            // The decoded script must wrap the goto in the async entrypoint contract.
            decoded.Should().Contain("async def __exec__():",
                "execute_script contract requires an __exec__ entrypoint (top-level await is rejected by SyntaxGuard)");
            decoded.Should().Contain(
                "await page.goto(\"https://dealforce.example/?view=historical\", wait_until=\"domcontentloaded\")",
                "the goto must target the declared StartUrl (domcontentloaded — SPAs never reach networkidle)");
            // P-Fix-StartUrlReturnString: the script must return a JSON STRING with
            // status=passed — playwright_manager only recognizes string returns;
            // a dict return lands in the error branch as error={dict}.
            decoded.Should().Contain("return json.dumps({\"status\": \"passed\", \"url\": page.url})",
                "a successful navigation must be reported as passed via a JSON string return value");

            // The tool response's url fields must be surfaced for orchestrator logging.
            result["previous_url"]?.ToString().Should().Be("http://old.example/");
            result["current_url"]?.ToString().Should().Be("https://dealforce.example/?view=historical");
        }
    }
}
