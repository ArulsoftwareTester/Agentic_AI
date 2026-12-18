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
    [TestFixture]
    public class OrchestratorStepExecutorTests
    {
        private Mock<OrchestratorMcpService> _mcpMock;
        private Mock<OrchestratorOpenAiService> _openAiMock;
        private Mock<OrchestratorResultService> _resultMock;
        private Mock<ExecutionTraceBLL> _traceMock;

        [SetUp]
        public void Setup()
        {
            _mcpMock = new Mock<OrchestratorMcpService>(MockBehavior.Loose, "http://localhost:8000/api/mcp", (string)null);
            _openAiMock = new Mock<OrchestratorOpenAiService>(MockBehavior.Loose, new HttpClient { BaseAddress = new Uri("https://test.openai.com") }, "key", "azure", "2024-12-01-preview", "gpt-4.1");
            _resultMock = new Mock<OrchestratorResultService>(null, null, null, null, null);
            _traceMock = new Mock<ExecutionTraceBLL>();
            SetupTrace();
            SetupResult();
            // Session Gate (L3145): GetSessionStatusAsync must return true,
            // otherwise the step fails immediately with SESSION_MISSING before
            // reaching the IntentDirect / Block 2 path.
            _mcpMock
                .Setup(m => m.GetSessionStatusAsync(It.IsAny<string>()))
                .ReturnsAsync(true);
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

        private void SetupResult()
        {
            _resultMock
                .Setup(r => r.SaveRunResult(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<int>(), It.IsAny<string>(),
                    It.IsAny<string>(),
                    It.IsAny<bool>())) // P-Fix-LockReuseRunResult: isLockedStep
                .Returns(Task.CompletedTask);
        }

        private OrchestratorStepExecutor CreateExecutor()
        {
            return new OrchestratorStepExecutor(
                _mcpMock.Object, _openAiMock.Object, _resultMock.Object, _traceMock.Object);
        }

        private static string NonMcpAction => "等待页面加载完成";

        [Test]
        public async Task ExecuteAllSteps_NoScriptSource_StepFailsNoLlmFallback()
        {
            // After removing per-step LLM fallback (Block 1 LLM routing + Block 2 LLM
            // script generation), a step with no IntentHint, no prefetched script, and
            // no locked script fails immediately — LLM is NOT called.
            var executor = CreateExecutor();
            var steps = new List<TestStep>
            {
                new TestStep { StepNo = 1, Action = NonMcpAction, Expectation = "Page loaded" }
            };

            var results = await executor.ExecuteAllStepsAsync(
                "guid-1", steps, "scheme", "testCase", "cert",
                1001, 1, 200, 1, CancellationToken.None, _traceMock.Object,
                "prev summary", "prev phase", "prev details", "prev steps");

            results.Count.Should().Be(1);
            results[0].StepNo.Should().Be(1);
            // Step fails (IntentDirect + PrefetchLayer1 exhausted, no LLM fallback per spec)
            results[0].Status.Should().Be("failed");
        }

        [Test]
        public async Task ExecuteAllSteps_NoScriptSource_StepFailsWithoutLlmCall()
        {
            // Verify that LLM is NOT called when IntentDirect + PrefetchLayer1 are exhausted.
            // This is the core assertion of the spec change: no per-step LLM fallback.
            var executor = CreateExecutor();
            var steps = new List<TestStep>
            {
                new TestStep { StepNo = 1, Action = NonMcpAction, Expectation = "Visible" }
            };

            var results = await executor.ExecuteAllStepsAsync(
                "guid-ex", steps, "", "", "",
                1001, 1, 200, 1, CancellationToken.None, _traceMock.Object);

            results[0].Status.Should().Be("failed");
            // LLM script generation must NOT be called (per-step fallback removed per spec)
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
                "LLM script generation must NOT be called (per-step LLM fallback removed per spec)");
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
                "LLM verification script generation must NOT be called (per-step LLM fallback removed per spec)");
        }

        [Test]
        public async Task ExecuteAllSteps_NoScriptSource_StepFailsNoLlmScriptGen()
        {
            // Previously: LLM script generation exception → step failed with LLM error
            // Now: LLM is NOT called → step fails with "IntentDirect failed, LLM fallback disabled"
            var step = new TestStep { StepNo = 1, Action = NonMcpAction, Expectation = "" };

            var executor = CreateExecutor();
            var steps = new List<TestStep> { step };

            var results = await executor.ExecuteAllStepsAsync(
                "guid-sg", steps, "", "", "",
                1001, 1, 200, 1, CancellationToken.None, _traceMock.Object);

            results[0].Status.Should().Be("failed");
            // LLM script generation was NOT called (no per-step LLM fallback per spec)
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
                "LLM verification script generation must NOT be called (per-step LLM fallback removed per spec)");
        }

        [Test]
        public async Task ExecuteAllSteps_EmptyStepsList_ShouldReturnEmpty()
        {
            var executor = CreateExecutor();
            var results = await executor.ExecuteAllStepsAsync(
                "guid-empty", new List<TestStep>(), "", "", "",
                1001, 1, 200, 1, CancellationToken.None, _traceMock.Object);

            results.Should().BeEmpty();
        }

        // ============================================================
        // P0-CapGap: InferGapFromStep — gapHint 为 null 时从 step 反推
        // ============================================================

        [Test]
        public void InferGapFromStep_ByMcpToolCallName_FillFormInput_ShouldInferFormFillInput()
        {
            /* McpToolCallName 是最可靠的反推来源（结构化工具名） */
            var step = new TestStep { McpToolCallName = "fill_form_input", Action = "some action" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("form");
            inferred.Action.Should().Be("fill");
            inferred.TargetType.Should().Be("input");
        }

        [Test]
        public void InferGapFromStep_ByMcpToolCallName_SelectDropdown_ShouldInferFormSelectSelect()
        {
            var step = new TestStep { McpToolCallName = "select_dropdown_option", Action = "pick option" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("form");
            inferred.Action.Should().Be("select");
            inferred.TargetType.Should().Be("select");
        }

        [Test]
        public void InferGapFromStep_ByMcpToolCallName_NavigateMenu_ShouldInferMenuClick()
        {
            var step = new TestStep { McpToolCallName = "navigate_menu", Action = "go to jobs" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("menu");
            inferred.Action.Should().Be("click");
            inferred.TargetType.Should().Be("menu_item");
        }

        [Test]
        public void InferGapFromStep_ByMcpToolCallName_TableVerify_ShouldInferTableVerifyCell()
        {
            var step = new TestStep { McpToolCallName = "verify_table_cell", Action = "check cell" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("table");
            inferred.Action.Should().Be("verify");
            inferred.TargetType.Should().Be("cell");
        }

        [Test]
        public void InferGapFromStep_ByMcpToolCallName_UploadFile_ShouldInferFormUploadFile()
        {
            var step = new TestStep { McpToolCallName = "upload_file", Action = "upload resume" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("form");
            inferred.Action.Should().Be("upload");
            inferred.TargetType.Should().Be("file");
        }

        [Test]
        public void InferGapFromStep_ByScriptError_SelectNotFound_ShouldInferFormSelectSelect()
        {
            /* 场景：真实 DB 里的 unknown 记录，错误是 "Select not found (label='en-US')"，
             * 应从错误特征反推为 form/select/select，而非 unknown */
            var step = new TestStep { Action = "some action" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "Select not found (label='en-US')");

            inferred.Context.Should().Be("form", "从 'Select not found' 应反推为 form");
            inferred.Action.Should().Be("select");
            inferred.TargetType.Should().Be("select");
        }

        [Test]
        public void InferGapFromStep_ByScriptError_TableEmpty_ShouldInferTableVerifyCell()
        {
            /* 场景：真实 DB 里的 unknown 记录，错误是 "Table is empty (no data rows)" */
            var step = new TestStep { Action = "some action" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "Table is empty (no data rows)");

            inferred.Context.Should().Be("table");
            inferred.Action.Should().Be("verify");
            inferred.TargetType.Should().Be("cell");
        }

        [Test]
        public void InferGapFromStep_ByScriptError_NoTableFound_ShouldInferTableVerifyCell()
        {
            /* 场景：真实 DB 里的 unknown 记录，错误是 "No table found on page" */
            var step = new TestStep { Action = "some action" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "No table found on page");

            inferred.Context.Should().Be("table");
            inferred.Action.Should().Be("verify");
        }

        [Test]
        public void InferGapFromStep_ByScriptError_OptionNotFound_ShouldInferFormSelectSelect()
        {
            /* 场景：真实 DB 里的 unknown 记录，错误是 "Option 'AI Agentic Translation' not found" */
            var step = new TestStep { Action = "some action" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "Option 'AI Agentic Translation' not found");

            inferred.Context.Should().Be("form");
            inferred.Action.Should().Be("select");
            inferred.TargetType.Should().Be("select");
        }

        [Test]
        public void InferGapFromStep_ByScriptError_Checkbox_ShouldInferFormClickCheckbox()
        {
            var step = new TestStep { Action = "some action" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "checkbox is not checked");

            inferred.Context.Should().Be("form");
            inferred.Action.Should().Be("click");
            inferred.TargetType.Should().Be("checkbox");
        }

        [Test]
        public void InferGapFromStep_ByActionText_VerifyTable_ShouldInferTableVerify()
        {
            /* step.Action 自然语言描述匹配（置信度较低但优于 unknown） */
            var step = new TestStep { Action = "verify table cell contains 'New'" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("table");
            inferred.Action.Should().Be("verify");
            inferred.TargetType.Should().Be("cell");
        }

        [Test]
        public void InferGapFromStep_ByActionText_ClickMenuItem_ShouldInferMenuClick()
        {
            var step = new TestStep { Action = "click menu item Jobs" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("menu");
            inferred.Action.Should().Be("click");
            inferred.TargetType.Should().Be("menu_item");
        }

        [Test]
        public void InferGapFromStep_AllEmpty_ShouldFallbackToUnknown()
        {
            /* 兜底：所有字段为空时返回 unknown */
            var step = new TestStep { Action = "" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Context.Should().Be("unknown");
            inferred.Action.Should().Be("unknown");
            inferred.TargetType.Should().Be("unknown");
        }

        [Test]
        public void InferGapFromStep_McpToolCallNamePriority_ShouldOverrideActionText()
        /* McpToolCallName 优先级高于 step.Action：工具名说 select，Action 说 verify，
         * 应以工具名为准 */
        {
            var step = new TestStep { McpToolCallName = "select_dropdown_option", Action = "verify the value" };
            var inferred = OrchestratorStepExecutor.InferGapFromStep(step, scriptError: "");

            inferred.Action.Should().Be("select", "McpToolCallName 优先级高于 step.Action");
        }

        // ============================================================
        // P1b-CapGap: NormalizeProjectName — 项目名标准化
        // ============================================================

        [Test]
        public void NormalizeProjectName_FlowTmsProd_ShouldReturnFlow()
        {
            /* 真实 DB 中的项目名："Flow TMS-prod" → "flow" */
            OrchestratorStepExecutor.NormalizeProjectName("Flow TMS-prod").Should().Be("flow");
        }

        [Test]
        public void NormalizeProjectName_FlowMm_ShouldReturnFlow()
        {
            OrchestratorStepExecutor.NormalizeProjectName("Flow MM").Should().Be("flow");
        }

        [Test]
        public void NormalizeProjectName_OneForma_ShouldReturnOneforma()
        {
            OrchestratorStepExecutor.NormalizeProjectName("OneForma").Should().Be("oneforma");
        }

        [Test]
        public void NormalizeProjectName_SokoSolve_ShouldReturnSokosolve()
        {
            OrchestratorStepExecutor.NormalizeProjectName("SokoSolve").Should().Be("sokosolve");
        }

        [Test]
        public void NormalizeProjectName_IntuneDevices_ShouldReturnIntune()
        {
            OrchestratorStepExecutor.NormalizeProjectName("Intune Devices").Should().Be("intune");
        }

        [Test]
        public void NormalizeProjectName_WithDashSuffix_ShouldStripDash()
        {
            /* "Flow-qa" → "flow"（移除 -qa 后缀） */
            OrchestratorStepExecutor.NormalizeProjectName("Flow-qa").Should().Be("flow");
        }

        [Test]
        public void NormalizeProjectName_Empty_ShouldReturnUnknown()
        {
            OrchestratorStepExecutor.NormalizeProjectName("").Should().Be("unknown");
            OrchestratorStepExecutor.NormalizeProjectName(null).Should().Be("unknown");
        }

        [Test]
        public void NormalizeProjectName_PreservesCaseLowercasing()
        {
            OrchestratorStepExecutor.NormalizeProjectName("Flow").Should().Be("flow");
            OrchestratorStepExecutor.NormalizeProjectName("FLOW").Should().Be("flow");
        }

        // ============================================================
        // P-Fix-MultiWordProjectName: hybrid rule (slug hit > first-word hit > slug default)
        // ============================================================

        [Test]
        public void NormalizeProjectName_TestingCoworker_ShouldReturnUnderscoreSlug()
        {
            /* 多词项目名不能再首词截断为 "testing" —
             * Evidence: mcp-2026-08-31.log L2065-2067, audit_dom 收到 slug=testing
             * → GetSemanticSnapshot 空 → CSS prefix 回退 .ant- */
            OrchestratorStepExecutor.NormalizeProjectName("Testing Coworker").Should().Be("testing_coworker");
        }

        [Test]
        public void NormalizeProjectName_SlugInput_ShouldReturnUnderscoreSlug()
        {
            /* 下划线 slug 输入（harness config.yaml 格式）也命中 */
            OrchestratorStepExecutor.NormalizeProjectName("testing_coworker").Should().Be("testing_coworker");
        }

        [Test]
        public void NormalizeProjectName_CentrifugePricing_ShouldReturnUnderscoreSlug()
        {
            OrchestratorStepExecutor.NormalizeProjectName("Centrifuge Pricing").Should().Be("centrifuge_pricing");
        }

        [Test]
        public void NormalizeProjectName_UnknownMultiWord_ShouldDefaultToSlug()
        {
            /* 未知多词项目保持可区分，不截断 */
            OrchestratorStepExecutor.NormalizeProjectName("New Project X").Should().Be("new_project_x");
        }

        [Test]
        public void NormalizeProjectName_CapabilityGapBllParity_ShouldMatch()
        {
            /* 两处实现委托后必须一致 */
            CapabilityGapBLL.NormalizeProjectName("Testing Coworker")
                .Should().Be(OrchestratorStepExecutor.NormalizeProjectName("Testing Coworker"));
            CapabilityGapBLL.NormalizeProjectName("Flow TMS-prod")
                .Should().Be(OrchestratorStepExecutor.NormalizeProjectName("Flow TMS-prod"));
        }
    }
}
