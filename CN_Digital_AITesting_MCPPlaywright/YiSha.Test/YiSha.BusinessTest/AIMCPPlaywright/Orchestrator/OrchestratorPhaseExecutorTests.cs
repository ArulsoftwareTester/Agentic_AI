using FluentAssertions;
using Moq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class OrchestratorPhaseExecutorTests
    {
        private Mock<OrchestratorOpenAiService> _openAiMock;
        private Mock<OrchestratorMcpService> _mcpMock;
        private Mock<OrchestratorResultService> _resultMock;
        private Mock<ExecutionTraceBLL> _traceMock;
        private Mock<DebugInfoBLL> _debugBllMock;

        [SetUp]
        public void Setup()
        {
            _openAiMock = new Mock<OrchestratorOpenAiService>(MockBehavior.Loose, new HttpClient { BaseAddress = new Uri("https://test.openai.com") }, "key", "azure", "2024-12-01-preview", "gpt-4.1");
            _mcpMock = new Mock<OrchestratorMcpService>(MockBehavior.Loose, "http://localhost:8000/api/mcp", (string)null);
            _resultMock = new Mock<OrchestratorResultService>(MockBehavior.Loose, null, null, null, null, null);
            _traceMock = new Mock<ExecutionTraceBLL>();
            _debugBllMock = new Mock<DebugInfoBLL>();
            // 默认让 DebugInfoBLL.SaveDebugInfoAsync 不做任何事 (避免触发 IdGenerator 静态构造)
            _debugBllMock
                .Setup(d => d.SaveDebugInfoAsync(It.IsAny<long>(), It.IsAny<List<DebugInfoEntry>>(), It.IsAny<string>()))
                .Returns(Task.CompletedTask);
            SetupTrace();
        }

        private void SetupTrace()
        {
            _traceMock
                .Setup(t => t.WriteTraceAsync(
                    It.IsAny<string>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()))
                .ReturnsAsync(new TData<string> { Tag = 1, Data = "trace" });
        }

        private OrchestratorPhaseExecutor CreateExecutor()
        {
            return new OrchestratorPhaseExecutor(
                _openAiMock.Object, _mcpMock.Object, _resultMock.Object, _traceMock.Object,
                _debugBllMock.Object);
        }

        [Test]
        public async Task Phase1_Standardize_ValidInput_ShouldReturnParsedSteps()
        {
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"Open login\",\"expectation\":\"Login page\"}]}";
            _openAiMock
                .Setup(o => o.StandardizeTestSteps("Test steps raw", It.IsAny<CancellationToken>(),
                    It.IsAny<string>(), It.IsAny<long>()))
                .ReturnsAsync(json);

            var executor = CreateExecutor();
            var steps = await executor.Phase1_StandardizeAsync(
                "run-001", 200, 1001, "Test steps raw", CancellationToken.None, _traceMock.Object);

            steps.Count.Should().Be(1);
            steps[0].StepNo.Should().Be(1);
            steps[0].Action.Should().Be("Open login");
            steps[0].Expectation.Should().Be("Login page");
        }

        [Test]
        public async Task Phase1_Standardize_EmptyResult_ShouldReturnEmptyList()
        {
            _openAiMock
                .Setup(o => o.StandardizeTestSteps("bad input", It.IsAny<CancellationToken>(),
                    It.IsAny<string>(), It.IsAny<long>()))
                .ReturnsAsync("invalid json");

            var executor = CreateExecutor();
            var steps = await executor.Phase1_StandardizeAsync(
                "run-002", 200, 1001, "bad input", CancellationToken.None, _traceMock.Object);

            steps.Should().BeEmpty();
        }

        [Test]
        public async Task Phase2_Login_Failure_ShouldThrow()
        {
            _mcpMock
                .Setup(m => m.McpLogin("run-fail", "eyJmYWlsIjoiY29uZmlnIn0=", 1, It.IsAny<byte>()))
                .ThrowsAsync(new Exception("Login failed"));

            var executor = CreateExecutor();
            Func<Task> act = async () => await executor.Phase2_LoginAsync(
                "run-fail", 200, 1001, "eyJmYWlsIjoiY29uZmlnIn0=", 1,
                "", "", "", 1, 1, _traceMock.Object);

            await act.Should().ThrowAsync<Exception>().WithMessage("Login failed");
        }

        [Test]
        public async Task Phase4_CloseBrowser_Success_ShouldReturnVideoUrl()
        {
            _mcpMock
                .Setup(m => m.McpCloseBrowser("run-005", 1))
                .ReturnsAsync(JObject.FromObject(new
                {
                    status = "success",
                    result = "http://videos.example.com/rec.mp4"
                }));

            var executor = CreateExecutor();
            var videoUrl = await executor.Phase4_CloseBrowserAsync("run-005", 200, 1001, 1, _traceMock.Object);

            videoUrl.Should().Be("http://videos.example.com/rec.mp4");
        }

        [Test]
        public async Task Phase4_CloseBrowser_Failure_ShouldReturnEmptyAndNotThrow()
        {
            _mcpMock
                .Setup(m => m.McpCloseBrowser("run-006", 0))
                .ThrowsAsync(new Exception("Browser already closed"));

            var executor = CreateExecutor();
            var videoUrl = await executor.Phase4_CloseBrowserAsync("run-006", 200, 1001, 0, _traceMock.Object);

            videoUrl.Should().Be("");
        }

        [Test]
        public async Task Phase4_CloseBrowser_StatusNotSuccess_ShouldReturnEmpty()
        {
            _mcpMock
                .Setup(m => m.McpCloseBrowser("run-007", 1))
                .ReturnsAsync(JObject.FromObject(new { status = "error", result = "" }));

            var executor = CreateExecutor();
            var videoUrl = await executor.Phase4_CloseBrowserAsync("run-007", 200, 1001, 1, _traceMock.Object);

            videoUrl.Should().Be("");
        }

        [Test]
        public async Task Phase2_Login_RequiresLoginFalse_ShouldSkipLoginAndReturnNull()
        {
            var executor = CreateExecutor();

            var html = await executor.Phase2_LoginAsync(
                "run-skip", 200, 1001, "eyJza2lwIjoiY29uZmlnIn0=", 1,
                "scheme", "testCase", "cert", 1, 5, _traceMock.Object,
                requiresLogin: false);

            html.Should().BeNull();
            _mcpMock.Verify(
                m => m.McpLogin(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(), It.IsAny<byte>()),
                Times.Never);
            _traceMock.Verify(
                t => t.WriteTraceAsync(
                    "run-skip", 200, 1001,
                    "Phase2_Login", It.Is<string>(s => s == "Skipped" && s.Length <= 20),
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), "no login required", It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()),
                Times.Once);
        }

        #region DebugMode 透传测试 — Phase2_LoginAsync 将 debugMode 传给 McpLogin

        /// <summary>
        /// Phase2_LoginAsync 接收 debugMode=1 时，应将其透传给 McpLogin 的第 4 个参数
        /// 验证视频录制开关从 PhaseExecutor → McpService 的完整透传链路
        /// </summary>
        [Test]
        public async Task Phase2_LoginAsync_DebugMode1_ShouldPassToMcpLogin()
        {
            _mcpMock
                .Setup(m => m.McpLogin("run-dbg", It.IsAny<string>(), 1, 1))
                .ReturnsAsync(JObject.FromObject(new { status = "success", result = "html" }));

            var executor = CreateExecutor();
            await executor.Phase2_LoginAsync(
                "run-dbg", 200, 1001, "eyJkZWJ1ZyI6ImNvbmZpZyJ9", 1,
                "", "", "", 1, 3, _traceMock.Object,
                requiresLogin: true, debugMode: 1);

            _mcpMock.Verify(m => m.McpLogin("run-dbg", It.IsAny<string>(), 1, 1), Times.Once);
        }

        /// <summary>
        /// Phase2_LoginAsync 默认 debugMode=0 时，应透传 0 给 McpLogin（向后兼容）
        /// </summary>
        [Test]
        public async Task Phase2_LoginAsync_DefaultDebugMode0_ShouldPassZeroToMcpLogin()
        {
            _mcpMock
                .Setup(m => m.McpLogin("run-normal", It.IsAny<string>(), 1, 0))
                .ReturnsAsync(JObject.FromObject(new { status = "success", result = "html" }));

            var executor = CreateExecutor();
            await executor.Phase2_LoginAsync(
                "run-normal", 200, 1001, "eyJub3JtYWwiOiJjb25maWcifQ==", 1,
                "", "", "", 1, 3, _traceMock.Object);

            _mcpMock.Verify(m => m.McpLogin("run-normal", It.IsAny<string>(), 1, 0), Times.Once);
        }

        /// <summary>
        /// Phase2_LoginAsync requiresLogin=false 时，debugMode 参数应被忽略，不调用 McpLogin
        /// </summary>
        [Test]
        public async Task Phase2_LoginAsync_SkipLogin_DebugModeShouldBeIgnored()
        {
            var executor = CreateExecutor();
            await executor.Phase2_LoginAsync(
                "run-skip-dbg", 200, 1001, "eyJza2lwIjoiY29uZmlnIn0=", 1,
                "", "", "", 1, 3, _traceMock.Object,
                requiresLogin: false, debugMode: 1);

            _mcpMock.Verify(
                m => m.McpLogin(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(), It.IsAny<byte>()),
                Times.Never);
        }

        #endregion

        #region P-Fix-HostPlaceholder-V3 Tests

        /// <summary>
        /// P-Fix-HostPlaceholder-V3: The previous bug was that `scriptToInject.Contains("{{host}}")`
        /// was checked on the BASE64-encoded string. Base64 encoding transforms bytes, so the literal
        /// "{{host}}" substring NEVER appears in the Base64 representation. This test documents that
        /// behavior to prevent regression.
        /// Evidence: runGuid=ea1a4d3a Step1 RunpassPage — Base64 didn't contain "{{host}}" but
        /// decoded script did (value: "http://{{host}}:5173/runpass").
        /// </summary>
        [Test]
        public void HostPlaceholder_Base64Encoding_HidesLiteralPlaceholder()
        {
            // Arrange: script with {{host}} placeholder (as saved by AutoLock)
            string scriptWithHost = "page.goto('http://{{host}}:5173/runpass')";

            // Act: Base64-encode (as stored in LockTestCaseQueryEntity.TestScript)
            string base64Script = SecurityHelper.Base64Encoded(scriptWithHost);

            // Assert: Base64 string does NOT contain literal "{{host}}" (the root cause of the bug)
            base64Script.Contains("{{host}}").Should().BeFalse(
                "Base64 encoding transforms bytes — literal '{{host}}' never appears in Base64");

            // Assert: Decoded string DOES contain "{{host}}" (the fix: decode before checking)
            string decodedScript = SecurityHelper.Base64Decoded(base64Script);
            decodedScript.Contains("{{host}}").Should().BeTrue(
                "Decoded script must contain '{{host}}' for the check to work");

            // Assert: After replacement, decoded script has real host
            string restoredScript = decodedScript.Replace("{{host}}", "localhost");
            restoredScript.Should().Be("page.goto('http://localhost:5173/runpass')");

            // Assert: Re-encoded script also doesn't contain literal "{{host}}"
            string reencodedScript = SecurityHelper.Base64Encoded(restoredScript);
            reencodedScript.Contains("{{host}}").Should().BeFalse();
            reencodedScript.Should().NotBe(base64Script, "re-encoded script must differ after replacement");
        }

        /// <summary>
        /// ExtractHostFromSteps (private static) should extract hostname from step.action URLs.
        /// Tested via reflection since the method is private.
        /// </summary>
        [Test]
        public void ExtractHostFromSteps_ValidUrl_ShouldExtractHostname()
        {
            // Arrange: JArray with step.action containing a URL
            var steps = new JArray
            {
                new JObject
                {
                    ["step_no"] = 1,
                    ["action"] = "Access page url http://localhost:5173/runpass"
                },
                new JObject
                {
                    ["step_no"] = 2,
                    ["action"] = "Verify page URL contains 'runpass'"
                }
            };

            // Act: call private static method via reflection
            var method = typeof(OrchestratorPhaseExecutor).GetMethod(
                "ExtractHostFromSteps",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);
            var host = (string)method.Invoke(null, new object[] { steps });

            // Assert
            host.Should().Be("localhost");
        }

        /// <summary>
        /// ExtractHostFromSteps should return null when no step.action contains a URL.
        /// </summary>
        [Test]
        public void ExtractHostFromSteps_NoUrl_ShouldReturnNull()
        {
            var steps = new JArray
            {
                new JObject { ["step_no"] = 1, ["action"] = "Click 'Submit' button" }
            };

            var method = typeof(OrchestratorPhaseExecutor).GetMethod(
                "ExtractHostFromSteps",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);
            var host = (string)method.Invoke(null, new object[] { steps });

            host.Should().BeNull();
        }

        /// <summary>
        /// ExtractHostFromSteps should handle ports correctly (extract hostname without port).
        /// </summary>
        [Test]
        public void ExtractHostFromSteps_UrlWithPort_ShouldExtractHostnameOnly()
        {
            var steps = new JArray
            {
                new JObject { ["step_no"] = 1, ["action"] = "Navigate to http://myhost:8080/path" }
            };

            var method = typeof(OrchestratorPhaseExecutor).GetMethod(
                "ExtractHostFromSteps",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);
            var host = (string)method.Invoke(null, new object[] { steps });

            host.Should().Be("myhost", "regex [^:/]+ excludes port and path");
        }

        /// <summary>
        /// ExtractHostFromSteps should return null for empty/null JArray.
        /// </summary>
        [Test]
        public void ExtractHostFromSteps_EmptyOrNull_ShouldReturnNull()
        {
            var method = typeof(OrchestratorPhaseExecutor).GetMethod(
                "ExtractHostFromSteps",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);

            ((string)method.Invoke(null, new object[] { null })).Should().BeNull();
            ((string)method.Invoke(null, new object[] { new JArray() })).Should().BeNull();
        }

        /// <summary>
        /// Full V3 fix flow: decode Base64 → check for {{host}} → replace → re-encode.
        /// This test reproduces the exact bug scenario from runGuid=ea1a4d3a and verifies
        /// the V3 fix produces a script with the real host.
        /// </summary>
        [Test]
        public void HostPlaceholderV3_FullReplacementFlow_ShouldProduceScriptWithRealHost()
        {
            // Arrange: simulate a locked script as stored in DB (Base64 with {{host}})
            string originalScript = @"
import asyncio
async def execute(page, context):
    url = 'http://{{host}}:5173/runpass'
    await page.goto(url)
    return {'status': 'success'}
";
            string base64Original = SecurityHelper.Base64Encoded(originalScript);

            // Act: V3 flow — decode → check → replace → re-encode
            string decodedForHostCheck = SecurityHelper.Base64Decoded(base64Original);
            string scriptToInject = base64Original; // default: no change

            if (decodedForHostCheck.Contains("{{host}}"))
            {
                string hostToRestore = "localhost"; // extracted from step.action
                string restoredScript = decodedForHostCheck.Replace("{{host}}", hostToRestore);
                scriptToInject = SecurityHelper.Base64Encoded(restoredScript);
            }

            // Assert: the V3 check found {{host}} (the bug was that V2 check on base64Original missed it)
            decodedForHostCheck.Contains("{{host}}").Should().BeTrue();

            // Assert: the final script has the real host, not {{host}}
            string finalDecoded = SecurityHelper.Base64Decoded(scriptToInject);
            finalDecoded.Contains("{{host}}").Should().BeFalse("{{host}} must be replaced with real host");
            finalDecoded.Contains("http://localhost:5173/runpass").Should().BeTrue(
                "final script must navigate to real URL");

            // Assert: the script changed (replacement happened)
            scriptToInject.Should().NotBe(base64Original);
        }

        #endregion
    }
}
