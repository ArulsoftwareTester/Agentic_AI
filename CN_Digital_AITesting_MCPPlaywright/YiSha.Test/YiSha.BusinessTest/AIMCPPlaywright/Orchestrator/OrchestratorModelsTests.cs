using FluentAssertions;
using NUnit.Framework;
using System.Collections.Generic;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class OrchestratorModelsTests
    {
        [Test]
        public void TestStep_DefaultConstructor_ShouldInitializeEmptyStrings()
        {
            var step = new TestStep();
            step.StepNo.Should().Be(0);
            step.Action.Should().Be("");
            step.Expectation.Should().Be("");
        }

        [Test]
        public void TestStep_SetProperties_ShouldRetainValues()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "\u6253\u5F00\u767B\u5F55\u9875\u9762",
                Expectation = "\u767B\u5F55\u9875\u9762\u52A0\u8F7D\u6210\u529F"
            };
            step.StepNo.Should().Be(5);
            step.Action.Should().Be("\u6253\u5F00\u767B\u5F55\u9875\u9762");
            step.Expectation.Should().Be("\u767B\u5F55\u9875\u9762\u52A0\u8F7D\u6210\u529F");
        }

        [Test]
        public void TestStep_SetEnglishProperties_ShouldRetainValues()
        {
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Click Submit button",
                Expectation = "Form submitted successfully, body contains 'Success' text"
            };
            step.StepNo.Should().Be(1);
            step.Action.Should().Be("Click Submit button");
            step.Expectation.Should().Be("Form submitted successfully, body contains 'Success' text");
        }

        [Test]
        public void TestStep_EmptyExpectationAllowed_AsPerDifyRule3()
        {
            var step = new TestStep { StepNo = 3, Action = "\u9F20\u6807\u60AC\u505C\u5728\u83DC\u5355\u5143\u7D20", Expectation = "" };
            step.Expectation.Should().Be("");
        }

        [Test]
        public void StepExecutionResult_DefaultConstructor_ShouldInitialize()
        {
            var result = new StepExecutionResult();
            result.StepNo.Should().Be(0);
            result.Status.Should().Be("");
            result.Reason.Should().Be("");
        }

        [Test]
        public void StepExecutionResult_PassedStatus_ShouldRetainValues()
        {
            var result = new StepExecutionResult { StepNo = 2, Status = "passed", Reason = "" };
            result.StepNo.Should().Be(2);
            result.Status.Should().Be("passed");
            result.Reason.Should().Be("");
        }

        [Test]
        public void StepExecutionResult_FailedStatus_ShouldRetainErrorReason()
        {
            var result = new StepExecutionResult
            {
                StepNo = 4,
                Status = "failed",
                Reason = "Timeout waiting for element: button#submit"
            };
            result.StepNo.Should().Be(4);
            result.Status.Should().Be("failed");
            result.Reason.Should().Be("Timeout waiting for element: button#submit");
        }

        [Test]
        public void StepExecutionResult_SkippedStatus_HtmlEmptyBranch()
        {
            var result = new StepExecutionResult { StepNo = 1, Status = "skipped", Reason = "HTML empty" };
            result.Status.Should().Be("skipped");
            result.Reason.Should().Be("HTML empty");
        }

        [Test]
        public void OrchestratorConstants_ShouldMatchDifyWorkflowValues()
        {
            OrchestratorConstants.LLM_MAX_RETRIES.Should().Be(3);
            OrchestratorConstants.MCP_MAX_RETRIES.Should().Be(3);
            OrchestratorConstants.DEFAULT_LLM_MODEL.Should().Be("gpt-5.2");
            OrchestratorConstants.STANDARDIZE_TEMPERATURE.Should().Be(0.3);
            OrchestratorConstants.SCRIPT_GEN_TEMPERATURE.Should().Be(0.1);
            OrchestratorConstants.STANDARDIZE_MAX_TOKENS.Should().Be(20480);
            OrchestratorConstants.SCRIPT_GEN_MAX_TOKENS.Should().Be(16384);
            OrchestratorConstants.HTML_TRUNCATE_LENGTH.Should().Be(3000);
        }

        [Test]
        public void OrchestratorConstants_RetryValues_ShouldAllowReasonableDelays()
        {
            OrchestratorConstants.RETRY_DELAY_MS.Should().BeGreaterThan(0);
            OrchestratorConstants.LLM_MAX_RETRIES.Should().BeGreaterThan(0);
            OrchestratorConstants.MCP_MAX_RETRIES.Should().BeGreaterThan(0);
        }

        [Test]
        public void OrchestratorConstants_TimeoutValues_ShouldBePositive()
        {
            OrchestratorConstants.OPENAI_TIMEOUT_MINUTES.Should().BeGreaterThan(0);
            OrchestratorConstants.MCP_TIMEOUT_MINUTES.Should().BeGreaterThan(0);
        }

        [Test]
        public void StepExecutionResult_ResponseMatchesDifyProcessingLogic()
        {
            var results = new List<StepExecutionResult>
            {
                new() { StepNo = 1, Status = "passed" },
                new() { StepNo = 2, Status = "passed" },
                new() { StepNo = 3, Status = "failed", Reason = "Submit button not displayed" }
            };
            var passedCount = results.FindAll(r => r.Status == "passed").Count;
            var failedCount = results.FindAll(r => r.Status == "failed").Count;
            passedCount.Should().Be(2);
            failedCount.Should().Be(1);
            results.FindAll(r => r.Status == "failed")[0].Reason.Should().NotBeNullOrEmpty();
        }
    }
}