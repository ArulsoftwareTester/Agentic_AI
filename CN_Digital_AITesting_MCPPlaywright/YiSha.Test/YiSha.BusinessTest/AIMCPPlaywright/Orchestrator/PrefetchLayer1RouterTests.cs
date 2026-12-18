using FluentAssertions;
using Moq;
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
    /// <summary>
    /// PrefetchLayer1Router 单元测试
    ///
    /// Task 3 更新：PrefetchLayer1 不再调 LLM，改为 IntentHint 预构造。
    /// 详见 PrefetchLayer1IntentHintTests.cs（Task 3 专项测试）。
    ///
    /// 覆盖：
    ///   1. 构造函数参数校验
    ///   2. RouteAsync 成功命中（IntentHint 完整 → 返回 STRUCTURED_INTENT_TOOL）
    ///   3. RouteAsync IntentHint 缺失 → IsHit=false
    ///   4. RouteAsync OperationCanceledException → IsHit=false（Step N 失败取消）
    ///   5. RouteAsync 其他异常 → IsHit=false（降级路径）
    ///   6. IToolDefinitionProvider 接口隔离验证（架构层防御保留）
    ///   7. PrefetchLayer1Result DTO 默认值
    /// </summary>
    [TestFixture]
    public class PrefetchLayer1RouterTests
    {
        private const string CompleteIntentHintJson =
            "{\"context\":\"form\",\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Submit\"}";

        #region 构造函数

        [Test]
        public void Constructor_NullOpenAiService_ShouldThrowArgumentNullException()
        {
            var toolDefMock = new Mock<IToolDefinitionProvider>();
            Action act = () => new PrefetchLayer1Router(null, toolDefMock.Object);

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("openAiService");
        }

        [Test]
        public void Constructor_NullToolDefProvider_ShouldThrowArgumentNullException()
        {
            var openAi = CreateMockOpenAiService().Object;
            Action act = () => new PrefetchLayer1Router(openAi, null);

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("toolDefProvider");
        }

        #endregion

        #region RouteAsync 成功路径 (Task 3: IntentHint 预构造)

        [Test]
        public async Task RouteAsync_CompleteIntentHint_ShouldReturnHitWithStructuredIntentTool()
        {
            var openAiMock = CreateMockOpenAiService();
            var toolDefMock = CreateMockToolDefProvider();

            var router = new PrefetchLayer1Router(openAiMock.Object, toolDefMock.Object);

            var result = await router.RouteAsync(
                "Click the Submit button in the form",
                nextStepNo: 3,
                caseContextJson: "{\"prev\":\"step1\"}",
                intentHintJson: CompleteIntentHintJson);

            result.Should().NotBeNull();
            result.IsHit.Should().BeTrue();
            result.StepNo.Should().Be(3);
            result.ToolName.Should().Be(OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                "Task 3: Layer1 always routes to structured_intent_executor");
            result.ToolArgs.Should().NotBeNull();
            result.ToolArgs.Should().ContainKey("intent");
            result.ToolArgs["intent"].Should().Be(CompleteIntentHintJson);
        }

        [Test]
        public async Task RouteAsync_CompleteIntentHint_LlmNeverCalled()
        {
            // Task 3 critical contract: PrefetchLayer1 must NOT call LLM
            var openAiMock = CreateMockOpenAiService();
            var toolDefMock = CreateMockToolDefProvider();

            var router = new PrefetchLayer1Router(openAiMock.Object, toolDefMock.Object);

            await router.RouteAsync(
                "Click the Submit button",
                nextStepNo: 5,
                intentHintJson: CompleteIntentHintJson);

            openAiMock.Verify(
                o => o.ChatCompletionRawAsync(
                    It.IsAny<object>(), It.IsAny<CancellationToken>(), It.IsAny<double>()),
                Times.Never,
                "Task 3: PrefetchLayer1 must NOT call LLM");
        }

        #endregion

        #region RouteAsync 未命中路径

        [Test]
        public async Task RouteAsync_NullIntentHint_ShouldReturnMiss()
        {
            var openAiMock = CreateMockOpenAiService();
            var toolDefMock = CreateMockToolDefProvider();

            var router = new PrefetchLayer1Router(openAiMock.Object, toolDefMock.Object);

            var result = await router.RouteAsync(
                "Wait for page load", nextStepNo: 7, intentHintJson: null);

            result.Should().NotBeNull();
            result.IsHit.Should().BeFalse();
            result.StepNo.Should().Be(7);
            result.ToolName.Should().BeNull();
            result.ToolArgs.Should().BeNull();
        }

        [Test]
        public async Task RouteAsync_EmptyIntentHint_ShouldReturnMiss()
        {
            var openAiMock = CreateMockOpenAiService();
            var toolDefMock = CreateMockToolDefProvider();

            var router = new PrefetchLayer1Router(openAiMock.Object, toolDefMock.Object);

            var result = await router.RouteAsync(
                "Click button", nextStepNo: 2, intentHintJson: "");

            result.IsHit.Should().BeFalse();
        }

        [Test]
        public async Task RouteAsync_IncompleteIntentHint_ShouldReturnMiss()
        {
            // Missing label field
            var incompleteJson = "{\"context\":\"form\",\"action\":\"click\",\"target_type\":\"button\"}";
            var openAiMock = CreateMockOpenAiService();
            var toolDefMock = CreateMockToolDefProvider();

            var router = new PrefetchLayer1Router(openAiMock.Object, toolDefMock.Object);

            var result = await router.RouteAsync(
                "Click button", nextStepNo: 4, intentHintJson: incompleteJson);

            result.IsHit.Should().BeFalse(
                "missing required field (label) must miss");
        }

        #endregion

        #region RouteAsync 异常路径

        [Test]
        public async Task RouteAsync_CancellationRequested_ShouldReturnMiss()
        {
            var openAiMock = CreateMockOpenAiService();
            var toolDefMock = CreateMockToolDefProvider();

            var router = new PrefetchLayer1Router(openAiMock.Object, toolDefMock.Object);

            using var cts = new CancellationTokenSource();
            cts.Cancel();

            // 即使 ct 已取消，RouteAsync 也应捕获 OperationCanceledException 返回 miss（不抛出）
            var result = await router.RouteAsync(
                "Click button", nextStepNo: 9,
                intentHintJson: CompleteIntentHintJson,
                ct: cts.Token);

            result.IsHit.Should().BeFalse();
            result.StepNo.Should().Be(9);
        }

        #endregion

        #region IToolDefinitionProvider 接口隔离验证（架构层防御）

        [Test]
        public async Task RouteAsync_ShouldNotCallToolDefProvider_Task3RemovedDependency()
        {
            // Task 3: PrefetchLayer1 no longer needs tool definitions (no LLM call)
            var openAiMock = CreateMockOpenAiService();
            var toolDefMock = CreateMockToolDefProvider();

            var router = new PrefetchLayer1Router(openAiMock.Object, toolDefMock.Object);

            await router.RouteAsync(
                "Click OK", nextStepNo: 1, intentHintJson: CompleteIntentHintJson);

            // Task 3: tool definitions not needed (was only used for LLM routing)
            toolDefMock.Verify(t => t.GetToolDefinitionsAsync(), Times.Never);
        }

        [Test]
        public void PrefetchLayer1Router_ShouldNotReferenceOrchestratorMcpService()
        {
            // 编译期保证：PrefetchLayer1Router 构造函数只接收 IToolDefinitionProvider，
            // 不接收 OrchestratorMcpService。此测试是契约文档：
            // 如果未来有人想给 PrefetchLayer1Router 加 OrchestratorMcpService 参数，
            // 这里的构造调用会编译失败，提醒开发者重新审视架构层防御。
            var openAi = CreateMockOpenAiService().Object;
            var toolDef = new Mock<IToolDefinitionProvider>().Object;

            // 只需 2 个参数，无需 OrchestratorMcpService
            var router = new PrefetchLayer1Router(openAi, toolDef);

            router.Should().NotBeNull();
        }

        #endregion

        #region PrefetchLayer1Result DTO

        [Test]
        public void PrefetchLayer1Result_DefaultValues_ShouldBeExpected()
        {
            var result = new PrefetchLayer1Result();

            result.StepNo.Should().Be(0);
            result.ToolName.Should().BeNull();
            result.ToolArgs.Should().BeNull();
            result.IsHit.Should().BeFalse();
        }

        [Test]
        public void PrefetchLayer1Result_SetProperties_ShouldRoundtrip()
        {
            var args = new Dictionary<string, object> { { "key", "value" } };
            var result = new PrefetchLayer1Result
            {
                StepNo = 5,
                ToolName = "fill_input_by_label",
                ToolArgs = args,
                IsHit = true
            };

            result.StepNo.Should().Be(5);
            result.ToolName.Should().Be("fill_input_by_label");
            result.ToolArgs.Should().BeSameAs(args);
            result.IsHit.Should().BeTrue();
        }

        #endregion

        #region Helper

        private Mock<OrchestratorOpenAiService> CreateMockOpenAiService()
        {
            return new Mock<OrchestratorOpenAiService>(
                new HttpClient { BaseAddress = new Uri("https://test.openai.com") },
                "test-key", "azure", "2024-12-01-preview", "gpt-4.1");
        }

        private Mock<IToolDefinitionProvider> CreateMockToolDefProvider()
        {
            var mock = new Mock<IToolDefinitionProvider>();
            mock.Setup(t => t.GetToolDefinitionsAsync())
                .ReturnsAsync(new JArray(
                    JObject.Parse(@"{""name"":""structured_intent_executor"",""description"":""execute"",""inputSchema"":{}}")
                ));
            return mock;
        }

        #endregion
    }
}
