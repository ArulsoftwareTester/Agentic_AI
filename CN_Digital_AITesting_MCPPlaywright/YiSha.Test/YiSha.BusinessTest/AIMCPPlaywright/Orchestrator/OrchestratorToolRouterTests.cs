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
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class OrchestratorToolRouterTests
    {
        /* Clear the static route cache before each test to ensure test isolation.
         * Without this, a test that caches a route result would pollute the cache
         * for subsequent tests using the same step description. */
        [SetUp]
        public void ClearRouteCacheBeforeEachTest()
        {
            RouteCacheManager.ClearCache();
        }

        #region CouldMatchTool 测试

        [Test]
        public void CouldMatchTool_WaitStep_ShouldReturnFalse()
        {
            OrchestratorToolRouter.CouldMatchTool("等待页面加载").Should().BeFalse();
            OrchestratorToolRouter.CouldMatchTool("wait for page load").Should().BeFalse();
        }

        [Test]
        public void CouldMatchTool_ScreenshotStep_ShouldReturnFalse()
        {
            OrchestratorToolRouter.CouldMatchTool("截图").Should().BeFalse();
            OrchestratorToolRouter.CouldMatchTool("screenshot").Should().BeFalse();
        }

        [Test]
        public void CouldMatchTool_ClickStep_ShouldReturnTrue()
        {
            OrchestratorToolRouter.CouldMatchTool("点击按钮").Should().BeTrue();
            OrchestratorToolRouter.CouldMatchTool("Click submit").Should().BeTrue();
        }

        [Test]
        public void CouldMatchTool_EmptyInput_ShouldReturnFalse()
        {
            OrchestratorToolRouter.CouldMatchTool("").Should().BeFalse();
            OrchestratorToolRouter.CouldMatchTool(null).Should().BeFalse();
        }

        #endregion

        #region LLM Agent 路由测试

        [Test]
        public async Task RouteViaLlmAsync_NullInput_ShouldReturnNull()
        {
            var mcpMock = CreateMockMcpService();
            var result = await OrchestratorToolRouter.RouteViaLlmAsync(
                null, CreateMockOpenAiService(), mcpMock.Object, CancellationToken.None);
            result.Should().BeNull();
        }

        [Test]
        public async Task RouteViaLlmAsync_EmptyInput_ShouldReturnNull()
        {
            var mcpMock = CreateMockMcpService();
            var result = await OrchestratorToolRouter.RouteViaLlmAsync(
                "", CreateMockOpenAiService(), mcpMock.Object, CancellationToken.None);
            result.Should().BeNull();
        }

        [Test]
        public async Task RouteViaLlmAsync_NullOpenAiService_ShouldReturnNull()
        {
            var mcpMock = CreateMockMcpService();
            var result = await OrchestratorToolRouter.RouteViaLlmAsync(
                "Click submit button", null, mcpMock.Object, CancellationToken.None);
            result.Should().BeNull();
        }

        [Test]
        public async Task RouteViaLlmAsync_LlmReturnsToolCall_ShouldParseCorrectly()
        {
            var openAiMock = new Mock<OrchestratorOpenAiService>(new HttpClient { BaseAddress = new Uri("https://test.openai.com") }, "test-key", "azure", "2024-12-01-preview", "gpt-4.1");
            var mcpMock = CreateMockMcpService();

            var llmResponse = JObject.Parse(@"{
                ""choices"": [{
                    ""message"": {
                        ""tool_calls"": [{
                            ""function"": {
                                ""name"": ""click_button_or_text_or_breadcrumb"",
                                ""arguments"": ""{\""button_text\"": \""Submit\"", \""context_text\"": \""form\""}""
                            }
                        }]
                    }
                }]
            }");

            openAiMock
                .Setup(o => o.ChatCompletionRawAsync(It.IsAny<object>(), It.IsAny<CancellationToken>(), It.IsAny<double>()))
                .ReturnsAsync(llmResponse);

            var result = await OrchestratorToolRouter.RouteViaLlmAsync(
                "Click the Submit button in the form", openAiMock.Object, mcpMock.Object, CancellationToken.None);

            result.Should().NotBeNull();
            result.ToolName.Should().Be("click_button_or_text_or_breadcrumb");
            result.Arguments.Should().ContainKey("button_text");
            result.RuleName.Should().StartWith("llm_agent:");
        }

        [Test]
        public async Task RouteViaLlmAsync_LlmReturnsNoToolCall_ShouldReturnNull()
        {
            var openAiMock = new Mock<OrchestratorOpenAiService>(new HttpClient { BaseAddress = new Uri("https://test.openai.com") }, "test-key", "azure", "2024-12-01-preview", "gpt-4.1");
            var mcpMock = CreateMockMcpService();

            var llmResponse = JObject.Parse(@"{
                ""choices"": [{
                    ""message"": {
                        ""content"": ""No matching tool found""
                    }
                }]
            }");

            openAiMock
                .Setup(o => o.ChatCompletionRawAsync(It.IsAny<object>(), It.IsAny<CancellationToken>(), It.IsAny<double>()))
                .ReturnsAsync(llmResponse);

            var result = await OrchestratorToolRouter.RouteViaLlmAsync(
                "Wait for page to load completely", openAiMock.Object, mcpMock.Object, CancellationToken.None);

            result.Should().BeNull();
        }

        [Test]
        public async Task RouteViaLlmAsync_LlmThrowsException_ShouldReturnNull()
        {
            var openAiMock = new Mock<OrchestratorOpenAiService>(new HttpClient { BaseAddress = new Uri("https://test.openai.com") }, "test-key", "azure", "2024-12-01-preview", "gpt-4.1");
            var mcpMock = CreateMockMcpService();

            openAiMock
                .Setup(o => o.ChatCompletionRawAsync(It.IsAny<object>(), It.IsAny<CancellationToken>(), It.IsAny<double>()))
                .ThrowsAsync(new Exception("Network error"));

            var result = await OrchestratorToolRouter.RouteViaLlmAsync(
                "Click submit button", openAiMock.Object, mcpMock.Object, CancellationToken.None);

            result.Should().BeNull();
        }

        [Test]
        public async Task RouteViaLlmAsync_LlmReturnsVerifyTool_ShouldParseCorrectly()
        {
            var openAiMock = new Mock<OrchestratorOpenAiService>(new HttpClient { BaseAddress = new Uri("https://test.openai.com") }, "test-key", "azure", "2024-12-01-preview", "gpt-4.1");
            var mcpMock = CreateMockMcpService();

            var llmResponse = JObject.Parse(@"{
                ""choices"": [{
                    ""message"": {
                        ""tool_calls"": [{
                            ""function"": {
                                ""name"": ""verify_text_correct"",
                                ""arguments"": ""{\""title\"": \""Status\"", \""value\"": \""Active\""}""
                            }
                        }]
                    }
                }]
            }");

            openAiMock
                .Setup(o => o.ChatCompletionRawAsync(It.IsAny<object>(), It.IsAny<CancellationToken>(), It.IsAny<double>()))
                .ReturnsAsync(llmResponse);

            var result = await OrchestratorToolRouter.RouteViaLlmAsync(
                "Verify the Status field shows Active", openAiMock.Object, mcpMock.Object, CancellationToken.None);

            result.Should().NotBeNull();
            /* P3-Update: RouteViaLlmAsync 会调用 ResolveToolName 做别名归一化，
             * verify_text_correct → verify_value（OrchestratorToolRouter line 72） */
            result.ToolName.Should().Be("verify_value");
            result.Arguments.Should().ContainKey("title");
            result.Arguments.Should().ContainKey("value");
        }

        #endregion

        #region Helper

        private OrchestratorOpenAiService CreateMockOpenAiService()
        {
            return new Mock<OrchestratorOpenAiService>(new HttpClient { BaseAddress = new Uri("https://test.openai.com") }, "test-key", "azure", "2024-12-01-preview", "gpt-4.1").Object;
        }

        private Mock<OrchestratorMcpService> CreateMockMcpService()
        {
            return new Mock<OrchestratorMcpService>(MockBehavior.Loose, "http://localhost:8000/api/mcp", (string)null);
        }

        #endregion
    }
}
