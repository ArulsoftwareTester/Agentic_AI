using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Task 3 unit tests: PrefetchLayer1 IntentHint preconstruction (no LLM).
    ///
    /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 3
    ///
    /// Verifies the Task 3 changes:
    ///   1. PrefetchLayer1 does NOT call LLM (OpenAiService never invoked)
    ///   2. PrefetchLayer1 caches IntentHint JSON consumable by IntentDirect path
    ///   3. PrefetchLayer1 wait timeout reduced from 2s to 100ms
    ///   4. IntentHint missing → layer1 result IsHit=false (fall back to LLM)
    ///
    /// Background:
    ///   Task 3 removes the LLM routing call from PrefetchLayer1Router. Instead,
    ///   Layer1 preconstructs MCP args directly from the IntentHint JSON passed
    ///   by the caller (OrchestratorStepExecutor.GetIntentHintJson). This eliminates
    ///   the redundant LLM call that re-generated the same IntentHint already in DB,
    ///   and reduces Layer1 latency from 2-6s (LLM) to <1ms (JSON wrap).
    /// </summary>
    [TestFixture]
    public class PrefetchLayer1IntentHintTests
    {
        private Mock<OrchestratorOpenAiService> _openAiMock;
        private Mock<IToolDefinitionProvider> _toolDefMock;

        private const string CompleteIntentHintJson =
            "{\"context\":\"form\",\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Submit\"}";

        [SetUp]
        public void Setup()
        {
            _openAiMock = new Mock<OrchestratorOpenAiService>(
                new HttpClient { BaseAddress = new Uri("https://test.openai.com") },
                "test-key", "azure", "2024-12-01-preview", "gpt-4.1");
            _toolDefMock = new Mock<IToolDefinitionProvider>();
            _toolDefMock
                .Setup(t => t.GetToolDefinitionsAsync())
                .ReturnsAsync(new JArray(
                    JObject.Parse(@"{""name"":""structured_intent_executor"",""description"":""execute"",""inputSchema"":{}}")
                ));
        }

        private PrefetchLayer1Router CreateRouter()
        {
            return new PrefetchLayer1Router(_openAiMock.Object, _toolDefMock.Object);
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §1  PrefetchLayer1 不调 LLM (Task 3 core requirement)
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task T1_CompleteIntentHint_OpenAiServiceNeverCalled()
        {
            // Arrange — complete IntentHint JSON
            var router = CreateRouter();

            // Act — call RouteAsync with valid IntentHint
            var result = await router.RouteAsync(
                "Click 'Submit' button",
                nextStepNo: 3,
                intentHintJson: CompleteIntentHintJson);

            // Assert — Layer1 hit (IntentHint complete)
            result.IsHit.Should().BeTrue("complete IntentHint should produce a hit");

            // Critical assertion: OpenAiService.ChatCompletionRawAsync was NEVER called.
            // Task 3 removes the LLM routing call from PrefetchLayer1 entirely.
            _openAiMock.Verify(
                o => o.ChatCompletionRawAsync(
                    It.IsAny<object>(),
                    It.IsAny<CancellationToken>(),
                    It.IsAny<double>()),
                Times.Never,
                "Task 3: PrefetchLayer1 must NOT call LLM — IntentHint preconstruction only");
        }

        [Test]
        public async Task T1b_MissingIntentHint_OpenAiServiceNeverCalled()
        {
            // Arrange — no IntentHint JSON (null)
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 1,
                intentHintJson: null);

            // Assert — miss (no IntentHint), but still no LLM call
            result.IsHit.Should().BeFalse("null IntentHint should miss");
            _openAiMock.Verify(
                o => o.ChatCompletionRawAsync(
                    It.IsAny<object>(),
                    It.IsAny<CancellationToken>(),
                    It.IsAny<double>()),
                Times.Never,
                "Task 3: even on miss, PrefetchLayer1 must NOT call LLM");
        }

        [Test]
        public async Task T1c_ToolDefProviderNeverCalled_Task3RemovedDependency()
        {
            // Arrange
            var router = CreateRouter();

            // Act
            await router.RouteAsync(
                "Click button",
                nextStepNo: 1,
                intentHintJson: CompleteIntentHintJson);

            // Assert — Task 3: ToolDefProvider no longer needed (was used to fetch
            // LLM tool definitions; now irrelevant since LLM is not called)
            _toolDefMock.Verify(
                t => t.GetToolDefinitionsAsync(),
                Times.Never,
                "Task 3: PrefetchLayer1 no longer needs tool definitions (no LLM call)");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §2  PrefetchLayer1 缓存 IntentHint JSON 可被 IntentDirect 路径消费
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task T2_CompleteIntentHint_ReturnsStructuredIntentTool()
        {
            // Arrange
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click 'Submit' button",
                nextStepNo: 5,
                intentHintJson: CompleteIntentHintJson);

            // Assert — ToolName must be STRUCTURED_INTENT_TOOL (same as Task 2
            // ExecuteViaIntentHintDirectAsync). This is the contract that the
            // consumer (OrchestratorStepExecutor) checks to decide whether to
            // apply Inject*FromHint functions.
            result.ToolName.Should().Be(OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                "Layer1 must route to structured_intent_executor (same as IntentDirect path)");
        }

        [Test]
        public async Task T2b_CompleteIntentHint_ToolArgsContainIntentKey()
        {
            // Arrange
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click 'Submit' button",
                nextStepNo: 5,
                intentHintJson: CompleteIntentHintJson);

            // Assert — ToolArgs must have "intent" key with the IntentHint JSON
            // This matches the MCP structured_intent_executor contract (args.intent)
            // and Task 2's ExecuteViaIntentHintDirectAsync args construction.
            result.ToolArgs.Should().NotBeNull();
            result.ToolArgs.Should().ContainKey("intent",
                "args.intent is the MCP structured_intent_executor contract");

            var intentStr = result.ToolArgs["intent"]?.ToString();
            intentStr.Should().Be(CompleteIntentHintJson,
                "args.intent must be the verbatim IntentHint JSON passed by caller");
        }

        [Test]
        public async Task T2c_PrefetchedArgs_ConsumableByIntentDirectPath()
        {
            // Arrange — verify the args structure matches what IntentDirect path
            // (Task 2's ExecuteViaIntentHintDirectAsync) produces:
            //   args = { "intent": hintJson }
            // The consumer applies 9 Inject*FromHint functions on these args,
            // then calls CallOneFormaToolAsync(STRUCTURED_INTENT_TOOL, args).
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click 'Submit' button",
                nextStepNo: 7,
                intentHintJson: CompleteIntentHintJson);

            // Assert — args structure matches IntentDirect contract:
            // 1. ToolName == STRUCTURED_INTENT_TOOL (consumer checks this)
            // 2. ToolArgs is Dictionary<string, object> (consumer expects this)
            // 3. ToolArgs["intent"] is string (JSON)
            result.ToolName.Should().Be(OrchestratorToolRouter.STRUCTURED_INTENT_TOOL);
            result.ToolArgs.Should().BeOfType<Dictionary<string, object>>();
            result.ToolArgs.Should().ContainKey("intent");
            result.ToolArgs["intent"].Should().BeOfType<string>();

            // Verify the intent JSON can be parsed back (valid JSON contract)
            var intentJson = result.ToolArgs["intent"].ToString();
            var intent = JObject.Parse(intentJson);
            intent.Value<string>("action").Should().Be("click");
            intent.Value<string>("context").Should().Be("form");
            intent.Value<string>("target_type").Should().Be("button");
            intent.Value<string>("label").Should().Be("Submit");
        }

        [Test]
        public async Task T2d_PrefetchedResult_StepNoMatchesInput()
        {
            // Arrange
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 42,
                intentHintJson: CompleteIntentHintJson);

            // Assert — StepNo must match for consumer's StepNo-matching guard:
            //   if (_prefetchedLayer1Result.StepNo == step.StepNo)
            result.StepNo.Should().Be(42,
                "StepNo must match for consumer's step-matching guard");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §3  PrefetchLayer1 超时从 2s 降到 100ms (source contract test)
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void T3_ConsumerSourceCode_Uses100msTimeoutNot2000ms()
        {
            // Arrange — locate OrchestratorStepExecutor.cs source file
            var sourcePath = FindSourceFile("OrchestratorStepExecutor.cs");
            sourcePath.Should().NotBeNull("OrchestratorStepExecutor.cs source must exist");
            var source = File.ReadAllText(sourcePath);

            // Assert — Task 3 changed the Layer1 wait timeout from 2000ms to 100ms.
            // The Layer1 wait block contains:
            //   var waitTask = Task.Delay(100, cancellationToken);
            // We verify:
            // 1. "Task.Delay(100, cancellationToken)" exists (new Layer1 timeout)
            // 2. "Task.Delay(2000, cancellationToken)" does NOT exist (old Layer1 timeout removed)
            // Note: Layer2 uses Task.Delay(5000, cancellationToken) — that's separate and unchanged.
            //       Other Task.Delay calls use different signatures (no cancellationToken or TimeSpan).
            source.Should().Contain("Task.Delay(100, cancellationToken)",
                "Task 3: Layer1 wait timeout must be 100ms (was 2000ms)");

            source.Should().NotContain("Task.Delay(2000, cancellationToken)",
                "Task 3: old 2000ms Layer1 wait timeout must be removed");
        }

        [Test]
        public void T3b_ConsumerSourceCode_Layer1LogMessageSays100ms()
        {
            // Arrange
            var sourcePath = FindSourceFile("OrchestratorStepExecutor.cs");
            var source = File.ReadAllText(sourcePath);

            // Assert — log message updated to reflect 100ms timeout
            source.Should().Contain("layer1 wait timeout (100ms)",
                "Layer1 timeout log message must say 100ms (was 2s)");
            source.Should().NotContain("layer1 wait timeout (2s)",
                "Old 2s Layer1 timeout log message must be removed");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §4  IntentHint 缺失时 layer1 结果为空 (fallback to LLM)
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task T4_NullIntentHint_ReturnsMiss()
        {
            // Arrange
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 2,
                intentHintJson: null);

            // Assert — null IntentHint → miss (fall back to LLM/main path)
            result.IsHit.Should().BeFalse("null IntentHint must miss to allow LLM fallback");
            result.ToolName.Should().BeNull("miss should not set ToolName");
            result.ToolArgs.Should().BeNull("miss should not set ToolArgs");
        }

        [Test]
        public async Task T4b_EmptyIntentHint_ReturnsMiss()
        {
            // Arrange
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 2,
                intentHintJson: "");

            // Assert — empty IntentHint → miss
            result.IsHit.Should().BeFalse("empty IntentHint must miss");
        }

        [Test]
        public async Task T4c_MissingActionField_ReturnsMiss()
        {
            // Arrange — IntentHint missing "action" field
            var incompleteJson = "{\"context\":\"form\",\"target_type\":\"button\",\"label\":\"Submit\"}";
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 3,
                intentHintJson: incompleteJson);

            // Assert — missing required field (action) → miss
            result.IsHit.Should().BeFalse(
                "missing action field must miss — required fields gate (action/target_type/context/label)");
        }

        [Test]
        public async Task T4d_MissingTargetTypeField_ReturnsMiss()
        {
            // Arrange — IntentHint missing "target_type" field
            var incompleteJson = "{\"context\":\"form\",\"action\":\"click\",\"label\":\"Submit\"}";
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 3,
                intentHintJson: incompleteJson);

            // Assert — missing required field (target_type) → miss
            result.IsHit.Should().BeFalse(
                "missing target_type field must miss — required fields gate");
        }

        [Test]
        public async Task T4e_MissingContextField_ReturnsMiss()
        {
            // Arrange — IntentHint missing "context" field
            var incompleteJson = "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Submit\"}";
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 3,
                intentHintJson: incompleteJson);

            // Assert — missing required field (context) → miss
            result.IsHit.Should().BeFalse(
                "missing context field must miss — required fields gate");
        }

        [Test]
        public async Task T4f_MissingLabelField_ReturnsMiss()
        {
            // Arrange — IntentHint missing "label" field
            var incompleteJson = "{\"context\":\"form\",\"action\":\"click\",\"target_type\":\"button\"}";
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 3,
                intentHintJson: incompleteJson);

            // Assert — missing required field (label) → miss
            result.IsHit.Should().BeFalse(
                "missing label field must miss — required fields gate");
        }

        [Test]
        public async Task T4g_InvalidJsonIntentHint_ReturnsMiss()
        {
            // Arrange — malformed JSON string
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 4,
                intentHintJson: "{invalid json}");

            // Assert — JSON parse failure → miss (treated as incomplete fields)
            result.IsHit.Should().BeFalse(
                "invalid JSON must miss — HasRequiredIntentFields catches parse failure");
        }

        [Test]
        public async Task T4h_EmptyStringFields_ReturnsMiss()
        {
            // Arrange — all required fields present but empty strings
            var emptyFieldsJson = "{\"context\":\"\",\"action\":\"\",\"target_type\":\"\",\"label\":\"\"}";
            var router = CreateRouter();

            // Act
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 5,
                intentHintJson: emptyFieldsJson);

            // Assert — empty string fields treated as missing → miss
            result.IsHit.Should().BeFalse(
                "empty string fields must miss — IsNullOrEmpty check");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §5  Cancellation / Exception paths (preserve Task 3 fallback semantics)
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task T5_CancellationRequested_ReturnsMissNotThrow()
        {
            // Arrange
            var router = CreateRouter();
            using var cts = new CancellationTokenSource();
            cts.Cancel();

            // Act — even with canceled token, RouteAsync should not throw
            // (cancellation is caught and returns miss)
            var result = await router.RouteAsync(
                "Click button",
                nextStepNo: 9,
                intentHintJson: CompleteIntentHintJson,
                ct: cts.Token);

            // Assert — returns miss (cancellation handled gracefully)
            result.IsHit.Should().BeFalse(
                "cancellation must return miss, not throw");
            result.StepNo.Should().Be(9);
        }

        /* ═══════════════════════════════════════════════════════════════════
         * Helper
         * ═══════════════════════════════════════════════════════════════════ */

        /// <summary>
        /// Locate a source file by name in the solution directory tree.
        /// Used for source-contract tests (T3, T3b).
        /// </summary>
        private static string FindSourceFile(string fileName)
        {
            var solutionRoot = Path.GetFullPath(Path.Combine(
                AppDomain.CurrentDomain.BaseDirectory,
                "..", "..", "..", "..", ".."));
            var matches = Directory.GetFiles(
                solutionRoot, fileName, SearchOption.AllDirectories);
            return matches.Length > 0 ? matches[0] : null;
        }
    }
}
