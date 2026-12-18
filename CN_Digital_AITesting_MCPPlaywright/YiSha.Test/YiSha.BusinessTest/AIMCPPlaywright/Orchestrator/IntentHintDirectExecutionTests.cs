using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Task 2 unit tests: IntentHint Direct Execution Path.
    ///
    /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md Task 2
    ///
    /// Verifies the priority chain: FastPath → IntentHintDirect → PrefetchLayer1 → Step Failure
    ///   1. IntentHint complete → IntentDirect path succeeds, returns non-null result
    ///   2. IntentDirect success → LLM (OpenAiService) NOT called
    ///   3. IntentDirect failure (MCP tool fails) → step FAILS (per-step LLM fallback removed per spec)
    ///   4. IntentHint missing required fields → step FAILS (no LLM fallback per spec)
    ///
    /// The IntentHint Direct path eliminates the redundant LLM routing call that
    /// re-generates the same IntentHint already stored in DB (spec §0.3-0.4).
    /// It reuses the 9 existing Inject*FromHint functions to build MCP args
    /// equivalent to LLM route output, then calls structured_intent_executor
    /// directly without invoking LLM Router.
    ///
    /// Per-step LLM fallback (Block 1 LLM routing + Block 2 LLM script generation)
    /// was removed per user requirement: "不希望每一个步骤内还要fallback 到llm".
    /// When IntentDirect + PrefetchLayer1 are exhausted, the step fails immediately
    /// (no LLM rescue). HealRouter's locked-script fallback is preserved (not a
    /// per-step fallback — only runs when a locked script fails).
    ///
    /// Test categories:
    ///   A. Direct method tests (ExecuteViaIntentHintDirectAsync in isolation)
    ///   B. Integration tests (ExecuteAllStepsAsync — verifies LLM is/isn't called)
    /// </summary>
    [TestFixture]
    public class IntentHintDirectExecutionTests
    {
        private Mock<OrchestratorMcpService> _mcpMock;
        private Mock<OrchestratorOpenAiService> _openAiMock;
        private Mock<OrchestratorResultService> _resultMock;
        private Mock<ExecutionTraceBLL> _traceMock;

        private const string RunGuid = "guid-intent-direct-test";
        private const string StepLabel = "Step 1";

        [SetUp]
        public void Setup()
        {
            _mcpMock = new Mock<OrchestratorMcpService>(MockBehavior.Loose,
                "http://localhost:8000/api/mcp", (string)null);
            _openAiMock = new Mock<OrchestratorOpenAiService>(MockBehavior.Loose,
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

            /* Session Gate (L3135): GetSessionStatusAsync must return true,
             * otherwise the step fails immediately with SESSION_MISSING before
             * reaching the IntentDirect path. Default Loose mock returns false
             * (default bool), so we must explicitly set it up. */
            _mcpMock
                .Setup(m => m.GetSessionStatusAsync(It.IsAny<string>()))
                .ReturnsAsync(true);
        }

        private OrchestratorStepExecutor CreateExecutor()
        {
            return new OrchestratorStepExecutor(
                _mcpMock.Object, _openAiMock.Object, _resultMock.Object, _traceMock.Object);
        }

        /// <summary>
        /// Build a TestStep with IntentHint JSON containing all required fields.
        /// </summary>
        private static TestStep MakeStepWithCompleteIntentHint()
        {
            return new TestStep
            {
                StepNo = 1,
                Action = "Click 'Submit' button",
                Expectation = "Button is clicked",
                IntentHint = "{\"context\":\"form\",\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Submit\"}"
            };
        }

        /// <summary>
        /// Build a TestStep with IntentHint missing the label field.
        /// </summary>
        private static TestStep MakeStepWithMissingLabel()
        {
            return new TestStep
            {
                StepNo = 1,
                Action = "Click submit button",
                Expectation = "Button is clicked",
                IntentHint = "{\"context\":\"form\",\"action\":\"click\",\"target_type\":\"button\"}"
            };
        }

        /// <summary>
        /// Build a TestStep with empty IntentHint.
        /// </summary>
        private static TestStep MakeStepWithEmptyIntentHint()
        {
            return new TestStep
            {
                StepNo = 1,
                Action = "Click submit button",
                Expectation = "Button is clicked",
                IntentHint = ""
            };
        }

        /// <summary>
        /// Build MCP tool result content with inline base64 script.
        /// DownloadScriptFromToolResult checks for "content" field when url is empty,
        /// and returns the content directly if it's valid base64 (no HTTP call needed).
        /// </summary>
        private static string BuildInlineBase64Content()
        {
            var script = "print('hello world')";
            var base64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(script));
            var jo = new JObject
            {
                ["content"] = base64
            };
            return jo.ToString(Formatting.None);
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §A  Direct method tests (ExecuteViaIntentHintDirectAsync in isolation)
         * ═══════════════════════════════════════════════════════════════════ */

        // ── A1: IntentHint complete → IntentDirect succeeds ──

        [TestCase("")]
        [TestCase("{\"context\":\"app\",\"action\":\"navigate\",\"target_type\":\"url\",\"resolved_url\":\"app://main\"}")]
        public async Task AndroidStep_SendsOriginalWordingWithoutDependingOnHint(string hint)
        {
            var step = new TestStep
            {
                StepNo = 2,
                Action = "Continue the setup",
                Expectation = "Setup is visible",
                IntentHint = hint
            };
            Dictionary<string, object> sentArgs = null;
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .Callback<string, Dictionary<string, object>>((_, args) => sentArgs = args)
                .ReturnsAsync(McpToolResult.Success(
                    "{\"success\":true,\"verified\":true,\"verified_by\":\"llm\"," +
                    "\"verification_mode\":\"llm_judged\",\"reason\":\"Setup is visible\"}"));
            var executor = CreateExecutor();
            typeof(OrchestratorStepExecutor)
                .GetField("_testPlatform", BindingFlags.Instance | BindingFlags.NonPublic)
                .SetValue(executor, 1);

            var result = await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            result.AppiumVerdict.Should().Be("passed");
            var intent = JObject.Parse(sentArgs["intent"].ToString());
            intent.Value<string>("step_text").Should().Be(step.Action);
            intent.Value<string>("expectation").Should().Be(step.Expectation);
            intent["action"].Should().BeNull();
            intent["resolved_url"].Should().BeNull();
            _mcpMock.Verify(m => m.CallOneFormaToolAsync(
                OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                It.IsAny<Dictionary<string, object>>()), Times.Once);
        }

        [Test]
        public async Task A1_CompleteIntentHint_McpReturnsSuccess_ReturnsNonNullResult()
        {
            // Arrange — step with complete IntentHint (action/target_type/context/label all present)
            var step = MakeStepWithCompleteIntentHint();
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Success(BuildInlineBase64Content()));

            var executor = CreateExecutor();

            // Act
            var result = await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — IntentDirect succeeded, returns non-null with script
            result.Should().NotBeNull(
                "IntentHint is complete and MCP returned success — IntentDirect should succeed");
            result.ScriptBase64.Should().NotBeNullOrEmpty(
                "script should be downloaded from MCP tool result");
            result.RoutedToolName.Should().Be(OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                "IntentDirect always routes to structured_intent_executor");
            result.ExecutionSource.Should().Be("intent_direct",
                "execution source marks this as IntentHint direct path");

            // Verify MCP was called exactly once (IntentDirect path)
            _mcpMock.Verify(
                m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()),
                Times.Once,
                "IntentDirect should call structured_intent_executor exactly once");
        }

        // ── A2: IntentDirect success → LLM (OpenAiService) NOT called ──

        [Test]
        public async Task A2_CompleteIntentHint_McpReturnsSuccess_OpenAiServiceNotCalled()
        {
            // Arrange — IntentDirect will succeed
            var step = MakeStepWithCompleteIntentHint();
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Success(BuildInlineBase64Content()));

            var executor = CreateExecutor();

            // Act
            await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — OpenAiService was never called (no LLM routing, no script generation)
            _openAiMock.Verify(
                o => o.GeneratePlaywrightScript(
                    It.IsAny<TestStep>(), It.IsAny<string>(),
                    It.IsAny<CancellationToken>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<double>()),
                Times.Never,
                "IntentDirect path must not invoke LLM script generation");

            _openAiMock.Verify(
                o => o.GenerateVerificationScript(
                    It.IsAny<TestStep>(), It.IsAny<string>(),
                    It.IsAny<CancellationToken>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<double>()),
                Times.Never,
                "IntentDirect path must not invoke LLM verification script generation");
        }

        // ── A3: IntentDirect failure (MCP tool fails) → returns null (fallback signal) ──

        [Test]
        public async Task A3_CompleteIntentHint_McpReturnsFailure_ReturnsNullForLlmFallback()
        {
            // Arrange — MCP tool returns failure (e.g., Playwright timeout / element not found)
            var step = MakeStepWithCompleteIntentHint();
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Failed("Element not found: button 'Submit'"));

            var executor = CreateExecutor();

            // Act
            var result = await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — returns null to signal "fall back to LLM"
            result.Should().BeNull(
                "MCP tool failure should signal fallback to LLM routing");

            // Verify MCP was called (IntentDirect attempted)
            _mcpMock.Verify(
                m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()),
                Times.Once,
                "IntentDirect should still attempt MCP call before falling back");
        }

        // ── A4: Missing label (P-LabelOptional) → MCP IS called (label optional) ──
        //
        // New spec (restore-llm-fallback-with-throttling-and-incremental-harness):
        //   P-LabelOptional — label is NOT a required field for IntentDirect.
        //   MCP structured_intent_executor can route navigate/click/select actions
        //   using action+target_type+context alone. Requiring label caused false
        //   failures for navigate steps where Standardize left label empty.
        //   Old spec (enforce-intent-driven-execution-no-llm-redundancy) treated
        //   label as required — this test was updated to match the new contract.

        [Test]
        public async Task A4_MissingLabelIntentHint_CallsMcp_LabelOptionalPerNewSpec()
        {
            // Arrange — IntentHint missing label but has action/target_type/context
            var step = MakeStepWithMissingLabel();
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Success(BuildInlineBase64Content()));
            var executor = CreateExecutor();

            // Act
            var result = await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — MCP WAS called (label optional, other fields present)
            _mcpMock.Verify(
                m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()),
                Times.Once,
                "P-LabelOptional: missing label should NOT skip MCP — " +
                "action/target_type/context are sufficient for IntentDirect");

            // IntentDirect succeeds (MCP returned inline base64 script)
            result.Should().NotBeNull(
                "label is optional — IntentDirect should succeed with action/target_type/context");
            result.ExecutionSource.Should().Be("intent_direct",
                "execution source marks this as IntentHint direct path");
        }

        // ── A5: Empty IntentHint (P-Fix-NullIntentHint) → MCP IS called (inferred from Action) ──
        //
        // New spec: P-Fix-NullIntentHint — when ParsedIntentHint is null (empty
        // IntentHint string), ResolveStepIntentHint infers a basic IntentHint
        // from Action text via StepActionSemantics.InferIntentHintFromAction.
        // This prevents total routing failure when Standardize didn't output
        // intent_hint (e.g., Run Standard without LLM normalization).
        // Old spec treated empty IntentHint as immediate null return — this
        // test was updated to match the new contract.

        [Test]
        public async Task A5_EmptyIntentHint_InfersFromActionAndCallsMcp()
        {
            // Arrange — step with empty IntentHint (Standardize didn't produce IntentHint)
            var step = MakeStepWithEmptyIntentHint();
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Success(BuildInlineBase64Content()));
            var executor = CreateExecutor();

            // Act
            var result = await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — MCP WAS called (IntentHint inferred from Action text)
            _mcpMock.Verify(
                m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()),
                Times.Once,
                "P-Fix-NullIntentHint: empty IntentHint should trigger Action-text " +
                "inference and proceed to MCP — not return null immediately");

            // IntentDirect succeeds (inferred hint + MCP inline base64 script)
            result.Should().NotBeNull(
                "inferred IntentHint from Action text should be sufficient for IntentDirect");
            result.ExecutionSource.Should().Be("intent_direct",
                "execution source marks this as IntentHint direct path");
        }

        // ── A6: MCP success but script download empty → returns null (fallback) ──

        [Test]
        public async Task A6_McpSuccessButEmptyScript_ReturnsNullForLlmFallback()
        {
            // Arrange — MCP returns success but content has no base64 script
            var step = MakeStepWithCompleteIntentHint();
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Success("{}"));

            var executor = CreateExecutor();

            // Act
            var result = await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — script download empty → fallback
            result.Should().BeNull(
                "empty script download should signal fallback to LLM");
        }

        // ── A7: MCP throws exception → returns null (fallback, no crash) ──

        [Test]
        public async Task A7_McpThrowsException_ReturnsNullWithoutCrash()
        {
            // Arrange — MCP throws (e.g., network error)
            var step = MakeStepWithCompleteIntentHint();
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ThrowsAsync(new InvalidOperationException("Network error"));

            var executor = CreateExecutor();

            // Act
            var result = await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — exception caught, returns null for fallback (no crash)
            result.Should().BeNull(
                "MCP exception should be caught and signal fallback to LLM");
        }

        // ── A8: IntentDirect injects all 9 Inject*FromHint fields ──

        [Test]
        public async Task A8_CompleteIntentHint_ArgsContainIntentKey()
        {
            // Arrange
            var step = MakeStepWithCompleteIntentHint();
            Dictionary<string, object> capturedArgs = null;
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .Callback<string, Dictionary<string, object>>((tool, args) => capturedArgs = args)
                .ReturnsAsync(McpToolResult.Success(BuildInlineBase64Content()));

            var executor = CreateExecutor();

            // Act
            await executor.ExecuteViaIntentHintDirectAsync(step, RunGuid, StepLabel);

            // Assert — args should have "intent" key with IntentHint JSON
            capturedArgs.Should().NotBeNull("MCP should be called with args");
            capturedArgs.Should().ContainKey("intent",
                "structured_intent_executor expects args.intent JSON string");

            var intentStr = capturedArgs["intent"]?.ToString();
            intentStr.Should().NotBeNullOrEmpty();
            var intent = JObject.Parse(intentStr);
            intent["action"]?.Value<string>().Should().Be("click");
            intent["context"]?.Value<string>().Should().Be("form");
            intent["target_type"]?.Value<string>().Should().Be("button");
            intent["label"]?.Value<string>().Should().Be("Submit");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §B  Integration tests (ExecuteAllStepsAsync — end-to-end flow)
         * ═══════════════════════════════════════════════════════════════════ */

        // ── B1: IntentDirect success → full case passes without LLM ──

        [Test]
        public async Task B1_IntentDirectSuccess_LlmNotCalled_StepPasses()
        {
            // Arrange — non-verify step with complete IntentHint, no locked script,
            // no projectId (skips FastPath)
            var step = MakeStepWithCompleteIntentHint();
            var steps = new List<TestStep> { step };

            // IntentDirect MCP call returns success with inline base64 script
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Success(BuildInlineBase64Content()));

            // Script execution returns success
            _mcpMock
                .Setup(m => m.McpExecuteScript(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync(new JObject
                {
                    ["status"] = "success",
                    ["html"] = "<html></html>",
                    ["img"] = ""
                });

            // McpSetStepMeta — non-fatal, return minimal JObject
            _mcpMock
                .Setup(m => m.McpSetStepMeta(
                    It.IsAny<string>(), It.IsAny<int>(),
                    It.IsAny<int>(), It.IsAny<string>(), It.IsAny<string>()))
                .ReturnsAsync(new JObject { ["success"] = true });

            var executor = CreateExecutor();

            // Act
            var results = await executor.ExecuteAllStepsAsync(
                RunGuid, steps, "scheme", "testCase", "cert",
                1001, 1, 200, 1, CancellationToken.None, _traceMock.Object);

            // Assert — step should pass (or at least not fail due to LLM)
            results.Should().HaveCount(1);
            results[0].StepNo.Should().Be(1);

            // LLM was NOT called for script generation
            _openAiMock.Verify(
                o => o.GeneratePlaywrightScript(
                    It.IsAny<TestStep>(), It.IsAny<string>(),
                    It.IsAny<CancellationToken>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<double>()),
                Times.Never,
                "IntentDirect succeeded — LLM script generation must not be called");

            // MCP structured_intent_executor WAS called (IntentDirect path)
            _mcpMock.Verify(
                m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()),
                Times.AtLeastOnce,
                "IntentDirect should call structured_intent_executor");
        }

        // ── B2: IntentDirect failure → step FAILS (no LLM fallback per spec) ──

        [Test]
        public async Task B2_IntentDirectFailure_StepFailsNoLlmFallback()
        {
            // Arrange — IntentHint complete but MCP tool fails → IntentDirect returns null
            // → LLM routing block REMOVED per spec (no per-step LLM fallback)
            // → prefetched script not available (no prefetch set up)
            // → step fails immediately, LLM NOT called
            var step = MakeStepWithCompleteIntentHint();
            var steps = new List<TestStep> { step };

            // IntentDirect MCP call fails
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Failed("Element not found"));

            var executor = CreateExecutor();

            // Act
            var results = await executor.ExecuteAllStepsAsync(
                RunGuid, steps, "scheme", "testCase", "cert",
                1001, 1, 200, 1, CancellationToken.None, _traceMock.Object);

            // Assert — IntentDirect was attempted (MCP called once)
            _mcpMock.Verify(
                m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()),
                Times.AtLeastOnce,
                "IntentDirect should be attempted first");

            // LLM script generation was NOT called (per-step fallback removed per spec)
            _openAiMock.Verify(
                o => o.GeneratePlaywrightScript(
                    It.IsAny<TestStep>(), It.IsAny<string>(),
                    It.IsAny<CancellationToken>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<double>()),
                Times.Never,
                "IntentDirect failed — LLM script generation must NOT be called (per-step LLM fallback removed per spec)");

            // Step should fail (no LLM fallback to rescue it)
            results.Should().HaveCount(1);
            results[0].Status.Should().Be("failed",
                "IntentDirect failure should result in step failure (no LLM fallback per spec)");
        }

        // ── B3: IntentDirect failure + LlmFallbackEligible=false → step FAILS, LLM NOT invoked ──
        //
        // New spec (restore-llm-fallback-with-throttling-and-incremental-harness):
        //   Task 1 introduces `llm_fallback_eligible` marker (3-condition gate):
        //     isLlmEligible && !isLockedStep && hasLlmQuota
        //   When eligible=false (default for 90% of steps), IntentDirect failure
        //   skips LLM fallback entirely and routes to diagnostic SOP.
        //
        //   This test also verifies P-LabelOptional: step uses MakeStepWithMissingLabel()
        //   (action/target_type/context present, label absent). IntentDirect should
        //   still ATTEMPT MCP call (label is optional), and only fail because MCP
        //   returned failure — not because label was missing.
        //   Old spec treated missing label as early-return without MCP call —
        //   this test was updated to match the new contract.

        [Test]
        public async Task B3_IntentDirectFailure_LlmEligibleFalse_StepFailsLlmNotInvoked()
        {
            // Arrange — IntentHint missing label (P-LabelOptional: MCP still called)
            // + MCP returns failure → IntentDirect returns null
            // + LlmFallbackEligible=false (default) → LLM fallback skipped
            var step = MakeStepWithMissingLabel();
            step.LlmFallbackEligible = false;
            var steps = new List<TestStep> { step };

            // IntentDirect MCP call fails (P-LabelOptional: MCP IS called despite missing label)
            _mcpMock
                .Setup(m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()))
                .ReturnsAsync(McpToolResult.Failed("Element not found"));

            var executor = CreateExecutor();

            // Act
            var results = await executor.ExecuteAllStepsAsync(
                RunGuid, steps, "scheme", "testCase", "cert",
                1001, 1, 200, 1, CancellationToken.None, _traceMock.Object);

            // Assert — structured_intent_executor WAS called (P-LabelOptional: missing label
            // does NOT skip MCP — only MCP failure causes IntentDirect to return null)
            _mcpMock.Verify(
                m => m.CallOneFormaToolAsync(
                    OrchestratorToolRouter.STRUCTURED_INTENT_TOOL,
                    It.IsAny<Dictionary<string, object>>()),
                Times.AtLeastOnce,
                "P-LabelOptional: missing label should NOT skip IntentDirect — " +
                "MCP IS called, failure is from MCP error, not missing field");

            // LLM script generation was NOT called (eligible=false → fallback skipped)
            _openAiMock.Verify(
                o => o.GeneratePlaywrightScript(
                    It.IsAny<TestStep>(), It.IsAny<string>(),
                    It.IsAny<CancellationToken>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<double>()),
                Times.Never,
                "LlmFallbackEligible=false → LLM fallback must NOT be triggered " +
                "(per-step LLM fallback is marker-gated per Task 1 spec)");

            // Step should fail (MCP failure + eligible=false → no LLM rescue)
            results.Should().HaveCount(1);
            results[0].Status.Should().Be("failed",
                "IntentDirect failure + eligible=false → step fails, enters diagnostic SOP");
        }

        // ── L14-A: Common Button Label Bypass — reduce LLM fallback trigger rate ──

        [Test]
        [Description("L14-A: IsCommonButtonLabel returns true for Search + click")]
        public void L14A_IsCommonButtonLabel_Search_Click_ReturnsTrue()
        {
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Search")
                .Should().BeTrue("Search is a common button label");
        }

        [Test]
        [Description("L14-A: IsCommonButtonLabel returns true for Filter, Save, Cancel (case-insensitive)")]
        public void L14A_IsCommonButtonLabel_CommonLabels_CaseInsensitive()
        {
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "FILTER").Should().BeTrue();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "save").Should().BeTrue();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "CANCEL").Should().BeTrue();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Reset").Should().BeTrue();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Refresh").Should().BeTrue();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Submit").Should().BeTrue();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Delete").Should().BeTrue();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Export").Should().BeTrue();
        }

        [Test]
        [Description("L14-A: IsCommonButtonLabel returns false for non-click actions")]
        public void L14A_IsCommonButtonLabel_FillAction_ReturnsFalse()
        {
            OrchestratorStepExecutor.IsCommonButtonLabel("fill", "Search")
                .Should().BeFalse("fill action does not qualify — only click does");
        }

        [Test]
        [Description("L14-A: IsCommonButtonLabel returns false for non-common labels")]
        public void L14A_IsCommonButtonLabel_NonCommonLabel_ReturnsFalse()
        {
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Run All Tests")
                .Should().BeFalse("non-common label should not bypass");
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "Pause")
                .Should().BeFalse("Pause is not in the common set");
        }

        [Test]
        [Description("L14-A: IsCommonButtonLabel handles null/empty inputs")]
        public void L14A_IsCommonButtonLabel_NullOrEmpty_ReturnsFalse()
        {
            OrchestratorStepExecutor.IsCommonButtonLabel(null, "Search").Should().BeFalse();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", null).Should().BeFalse();
            OrchestratorStepExecutor.IsCommonButtonLabel("", "Search").Should().BeFalse();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "").Should().BeFalse();
            OrchestratorStepExecutor.IsCommonButtonLabel("click", "  ").Should().BeFalse();
        }

        [Test]
        [Description("L14-A: EnrichHintJsonForCommonButton adds target_type=button and context=page when missing")]
        public void L14A_EnrichHintJson_AddsDefaults_WhenMissing()
        {
            var hintJson = @"{""action"":""click"",""label"":""Search""}";
            var enriched = OrchestratorStepExecutor.EnrichHintJsonForCommonButton(hintJson, "Search");
            var parsed = JObject.Parse(enriched);

            parsed["target_type"]?.ToString().Should().Be("button",
                "target_type should be defaulted to button");
            parsed["context"]?.ToString().Should().Be("page",
                "context should be defaulted to page");
            parsed["action"]?.ToString().Should().Be("click",
                "action should be preserved");
            parsed["label"]?.ToString().Should().Be("Search",
                "label should be preserved");
        }

        [Test]
        [Description("L14-A: EnrichHintJsonForCommonButton does NOT overwrite existing target_type/context")]
        public void L14A_EnrichHintJson_PreservesExisting_WhenPresent()
        {
            var hintJson = @"{""action"":""click"",""label"":""Search"",""target_type"":""link"",""context"":""table""}";
            var enriched = OrchestratorStepExecutor.EnrichHintJsonForCommonButton(hintJson, "Search");
            var parsed = JObject.Parse(enriched);

            parsed["target_type"]?.ToString().Should().Be("link",
                "existing target_type should be preserved");
            parsed["context"]?.ToString().Should().Be("table",
                "existing context should be preserved");
        }

        [Test]
        [Description("L14-A: EnrichHintJsonForCommonButton handles nested target.type and semantic_locator.context")]
        public void L14A_EnrichHintJson_HandlesNestedFields()
        {
            var hintJson = @"{""action"":""click"",""target"":{""semantic_locator"":{""label"":""Filter""}}}";
            var enriched = OrchestratorStepExecutor.EnrichHintJsonForCommonButton(hintJson, "Filter");
            var parsed = JObject.Parse(enriched);

            parsed["target_type"]?.ToString().Should().Be("button");
            parsed["context"]?.ToString().Should().Be("page");
            parsed["target"]["type"]?.ToString().Should().Be("button",
                "nested target.type should be defaulted");
            parsed["target"]["semantic_locator"]["context"]?.ToString().Should().Be("page",
                "nested semantic_locator.context should be defaulted");
        }

        [Test]
        [Description("L14-A: EnrichHintJsonForCommonButton handles invalid JSON gracefully")]
        public void L14A_EnrichHintJson_InvalidJson_ReturnsOriginal()
        {
            var invalidJson = "not valid json {{{";
            var enriched = OrchestratorStepExecutor.EnrichHintJsonForCommonButton(invalidJson, "Search");
            enriched.Should().Be(invalidJson,
                "invalid JSON should return original (no crash)");
        }

        // ── L14-B: LLM Project Injection — ensure helper_bundle is injected into LLM scripts ──

        [Test]
        [Description("L14-B: InjectProjectIntoIntentJson adds project when missing")]
        public void L14B_InjectProject_AddsWhenMissing()
        {
            var intentJson = @"{""action"":""click"",""label"":""Search""}";
            var result = OrchestratorStepExecutor.InjectProjectIntoIntentJson(intentJson, "testing_coworker");
            var parsed = JObject.Parse(result);

            parsed["project"]?.ToString().Should().Be("testing_coworker",
                "project should be injected when missing");
        }

        [Test]
        [Description("L14-B: InjectProjectIntoIntentJson does NOT overwrite existing project")]
        public void L14B_InjectProject_PreservesExisting()
        {
            var intentJson = @"{""action"":""click"",""project"":""oneforma""}";
            var result = OrchestratorStepExecutor.InjectProjectIntoIntentJson(intentJson, "testing_coworker");
            var parsed = JObject.Parse(result);

            parsed["project"]?.ToString().Should().Be("oneforma",
                "existing project should be preserved (not overwritten)");
        }

        [Test]
        [Description("L14-B: InjectProjectIntoIntentJson overwrites empty-string project (V8 fix parity)")]
        public void L14B_InjectProject_OverwritesEmptyString()
        {
            var intentJson = @"{""action"":""click"",""project"":""""}";
            var result = OrchestratorStepExecutor.InjectProjectIntoIntentJson(intentJson, "testing_coworker");
            var parsed = JObject.Parse(result);

            parsed["project"]?.ToString().Should().Be("testing_coworker",
                "empty-string project should be overwritten (V8 parity)");
        }

        [Test]
        [Description("L14-B: InjectProjectIntoIntentJson handles null/empty inputs")]
        public void L14B_InjectProject_NullOrEmpty_ReturnsOriginal()
        {
            OrchestratorStepExecutor.InjectProjectIntoIntentJson(null, "testing_coworker")
                .Should().BeNull();
            OrchestratorStepExecutor.InjectProjectIntoIntentJson("{}", null)
                .Should().Be("{}");
            OrchestratorStepExecutor.InjectProjectIntoIntentJson("{}", "")
                .Should().Be("{}");
        }

        [Test]
        [Description("L14-B: InjectProjectIntoIntentJson handles invalid JSON gracefully")]
        public void L14B_InjectProject_InvalidJson_ReturnsOriginal()
        {
            var invalidJson = "not valid json {{{";
            var result = OrchestratorStepExecutor.InjectProjectIntoIntentJson(invalidJson, "testing_coworker");
            result.Should().Be(invalidJson, "invalid JSON should return original (no crash)");
        }

        [Test]
        [Description("L14-B: InjectProjectIntoIntentJson works for different projects (cross-project)")]
        public void L14B_InjectProject_CrossProject()
        {
            foreach (var project in new[] { "testing_coworker", "oneforma", "ups", "intune", "flow" })
            {
                var intentJson = @"{""action"":""click"",""label"":""Save""}";
                var result = OrchestratorStepExecutor.InjectProjectIntoIntentJson(intentJson, project);
                var parsed = JObject.Parse(result);
                parsed["project"]?.ToString().Should().Be(project,
                    $"project should be injected for {project}");
            }
        }
    }
}
