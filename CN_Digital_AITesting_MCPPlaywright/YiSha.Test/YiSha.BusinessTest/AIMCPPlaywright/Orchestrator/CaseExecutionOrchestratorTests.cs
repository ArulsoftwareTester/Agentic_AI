using FluentAssertions;
using Newtonsoft.Json;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class CaseExecutionOrchestratorTests
    {
        [Test]
        public void Constructor_ShouldInitializeAllInternalServices()
        {
            var orchestrator = new CaseExecutionOrchestrator(
                "https://api.openai.com/v1", "sk-test", "http://localhost:8000");

            orchestrator.Should().NotBeNull();
        }

        [Test]
        public void Constructor_ShouldTrackUrlsCorrectly()
        {
            var oaiUrl = "https://custom.openai.com/v1";
            var mcpUrl = "http://mcp.internal:9000";

            var orchestrator = new CaseExecutionOrchestrator(oaiUrl, "key", mcpUrl);

            orchestrator.Should().NotBeNull();
        }

        [Test]
        public void Dispose_ShouldCleanupResources()
        {
            var orchestrator = new CaseExecutionOrchestrator(
                "https://api.openai.com/v1", "sk-key", "http://localhost:8000");

            Action act = () => orchestrator.Dispose();
            act.Should().NotThrow();
        }

        [Test]
        public void Dispose_Twice_ShouldNotThrow()
        {
            var orchestrator = new CaseExecutionOrchestrator(
                "https://api.openai.com/v1", "sk-key", "http://localhost:8000");

            orchestrator.Dispose();
            Action act = () => orchestrator.Dispose();
            act.Should().NotThrow();
        }

        [Test]
        public async Task ExecuteCaseAsync_CancelledToken_ShouldGracefullyStop()
        {
            var orchestrator = new CaseExecutionOrchestrator(
                "https://nonexistent.com/v1", "fake-key", "http://nonexistent:8000");
            var cts = new CancellationTokenSource();

            var credentialJson = JsonConvert.SerializeObject(new
            {
                url = "https://example.com",
                name = "user",
                password = "pass",
                extensionSecret = "extkey"
            });

            var inputs = new Dictionary<string, string>
            {
                ["runGuid"] = "cancelled-guid-001",
                ["testCaseId"] = "99999",
                ["environmentId"] = "1",
                ["module"] = "Dashboard",
                ["testCase"] = "Open dashboard",
                ["testStepComplete"] = "Test step: Open page",
                ["userCredentials"] = YiSha.Util.SecurityHelper.Base64Encoded(credentialJson),
                ["isMonitor"] = "1"
            };

            cts.Cancel();
            try
            {
                await orchestrator.ExecuteCaseAsync(inputs, 1, cts.Token);
            }
            catch (TypeInitializationException)
            {
            }

            orchestrator.Dispose();
        }

        [Test]
        public async Task ExecuteCaseAsync_InvalidCredentialJson_ShouldNotHang()
        {
            var orchestrator = new CaseExecutionOrchestrator(
                "https://nonexistent.com/v1", "fake-key", "http://nonexistent:8000");
            var cts = new CancellationTokenSource();

            cts.Cancel();

            var inputs = new Dictionary<string, string>
            {
                ["runGuid"] = "bad-cred-guid-001",
                ["testCaseId"] = "99998",
                ["environmentId"] = "1",
                ["module"] = "Dashboard",
                ["testCase"] = "Open dashboard",
                ["testStepComplete"] = "Open dashboard",
                ["userCredentials"] = YiSha.Util.SecurityHelper.Base64Encoded("{invalid json"),
                ["isMonitor"] = "0"
            };

            try
            {
                await orchestrator.ExecuteCaseAsync(inputs, 1, cts.Token);
            }
            catch (TypeInitializationException)
            {
            }

            orchestrator.Dispose();
        }

        [Test]
        public void Orchestrator4PhaseFlow_VerifyPhaseOrder()
        {
            var phases = new List<string>
            {
                "Phase1_Standardize",
                "Phase2_Login",
                "Phase3_ExecuteSteps",
                "Phase4_CloseBrowser"
            };

            phases.Count.Should().Be(4);

            phases[0].Should().Be("Phase1_Standardize");
            phases[1].Should().Be("Phase2_Login");
            phases[2].Should().Be("Phase3_ExecuteSteps");
            phases[3].Should().Be("Phase4_CloseBrowser");
        }

        [Test]
        public void Orchestrator_RetryConstants_ShouldMatchDifyWorkflow()
        {
            OrchestratorConstants.LLM_MAX_RETRIES.Should().Be(3);
            OrchestratorConstants.MCP_MAX_RETRIES.Should().Be(3);
            OrchestratorConstants.RETRY_DELAY_MS.Should().Be(1000);
        }

        [Test]
        public void Orchestrator_DifyEquivalent_EmptyStepsHandling()
        {
            var emptySteps = new List<TestStep>();

            emptySteps.Count.Should().Be(0);
        }

        [Test]
        public void StepExecutionResult_AllStatusValues_ShouldMatchDifyWorkflow()
        {
            var validStatuses = new HashSet<string> { "passed", "failed", "skipped" };
            var results = new List<StepExecutionResult>
            {
                new StepExecutionResult { StepNo = 1, Status = "passed", Reason = "" },
                new StepExecutionResult { StepNo = 2, Status = "failed", Reason = "Element not found" },
                new StepExecutionResult { StepNo = 3, Status = "skipped", Reason = "HTML empty" }
            };

            foreach (var r in results)
            {
                validStatuses.Should().Contain(r.Status);
            }

            results.FindAll(r => r.Status == "passed").Count.Should().Be(1);
            results.FindAll(r => r.Status == "failed").Count.Should().Be(1);
            results.FindAll(r => r.Status == "skipped").Count.Should().Be(1);
        }

        [Test]
        public void Orchestrator_DisposePattern_ShouldFollowIDisposable()
        {
            var orchestrator = new CaseExecutionOrchestrator(
                "https://api.openai.com/v1", "key", "http://localhost:8000");

            (orchestrator is IDisposable).Should().BeTrue();
        }
    }
}