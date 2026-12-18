using System;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Phase 4 (Plugin L6): Unit tests for the LLM failure diagnosis fallback.
    ///
    /// Coverage:
    ///   - LlmDiagnosisClient.IsConfigured reflects AZURE_OPENAI_* env vars
    ///   - LlmDiagnosisClient.DiagnoseAsync returns null (placeholder — Azure
    ///     OpenAI HTTP call not yet wired)
    ///   - LlmDiagnosisResult.Source is always "llm" (traceability — spec §4 Principle 3)
    ///   - AiAnalysisResult.Source defaults to "rule", Confidence to 0.0
    ///   - DebugInfoCategory.LLMDiagnosis == 12 (new enum value for LLM diagnosis)
    ///   - FailureAnalysisBLL constructor accepts ILlmDiagnosisClient for injection
    ///   - ILlmDiagnosisClient mock returning a result carries Source="llm" + Confidence
    ///
    /// Design note: GetAiSuggestionAsync is NOT tested end-to-end here because it
    /// depends on multiple services (RunHistory, DebugInfo, ExecutionTrace, Project)
    /// that require extensive mocking. The LLM fallback integration is tested via
    /// the ILlmDiagnosisClient contract + AiAnalysisResult field propagation.
    /// </summary>
    [TestFixture]
    public class LlmDiagnosisFallbackTests
    {
        // ----------------------------------------------------------------
        // 1. LlmDiagnosisClient.IsConfigured
        // ----------------------------------------------------------------

        [Test]
        public void LlmDiagnosisClient_IsConfigured_FalseWhenEnvVarsMissing()
        {
            // Save and clear env vars to simulate unconfigured state
            var savedEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var savedKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var savedDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");
            try
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", null);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", null);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", null);

                var client = new LlmDiagnosisClient();
                client.IsConfigured.Should().BeFalse(
                    "IsConfigured must be false when AZURE_OPENAI_* env vars are missing");
            }
            finally
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", savedEndpoint);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", savedKey);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", savedDeployment);
            }
        }

        [Test]
        public void LlmDiagnosisClient_IsConfigured_TrueWhenAllEnvVarsSet()
        {
            var savedEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var savedKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var savedDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");
            try
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com");
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", "test-key");
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", "gpt-5.2");

                var client = new LlmDiagnosisClient();
                client.IsConfigured.Should().BeTrue(
                    "IsConfigured must be true when all three AZURE_OPENAI_* env vars are set");
            }
            finally
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", savedEndpoint);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", savedKey);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", savedDeployment);
            }
        }

        [Test]
        public void LlmDiagnosisClient_IsConfigured_FalseWhenOnlyPartialEnvVarsSet()
        {
            var savedEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var savedKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var savedDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");
            try
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com");
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", null);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", "gpt-5.2");

                var client = new LlmDiagnosisClient();
                client.IsConfigured.Should().BeFalse(
                    "IsConfigured must be false when any of the three env vars is missing");
            }
            finally
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", savedEndpoint);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", savedKey);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", savedDeployment);
            }
        }

        // ----------------------------------------------------------------
        // 2. LlmDiagnosisClient.DiagnoseAsync (placeholder behavior)
        // ----------------------------------------------------------------

        [Test]
        public async Task LlmDiagnosisClient_DiagnoseAsync_ReturnsNull_WhenNotConfigured()
        {
            var savedEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var savedKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var savedDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");
            try
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", null);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", null);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", null);

                var client = new LlmDiagnosisClient();
                var result = await client.DiagnoseAsync("## Task\nAnalyze failure");
                result.Should().BeNull(
                    "placeholder client must return null when not configured — graceful fallback (spec §4 Principle 1)");
            }
            finally
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", savedEndpoint);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", savedKey);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", savedDeployment);
            }
        }

        [Test]
        public async Task LlmDiagnosisClient_DiagnoseAsync_ReturnsNull_EvenWhenConfigured()
        {
            // Placeholder contract: even when env vars are set, DiagnoseAsync
            // returns null because the Azure OpenAI HTTP call is not yet wired.
            // This is the explicit Phase 4 placeholder behavior — the actual
            // LLM call will be implemented in a follow-up task.
            var savedEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var savedKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var savedDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");
            try
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com");
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", "test-key");
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", "gpt-5.2");

                var client = new LlmDiagnosisClient();
                var result = await client.DiagnoseAsync("## Task\nAnalyze failure");
                result.Should().BeNull(
                    "placeholder client returns null even when configured — Azure OpenAI call not yet wired");
            }
            finally
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", savedEndpoint);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", savedKey);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", savedDeployment);
            }
        }

        [Test]
        public async Task LlmDiagnosisClient_DiagnoseAsync_ReturnsNull_WhenPromptIsEmpty()
        {
            var savedEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var savedKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var savedDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");
            try
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com");
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", "test-key");
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", "gpt-5.2");

                var client = new LlmDiagnosisClient();
                var result = await client.DiagnoseAsync("");
                result.Should().BeNull(
                    "empty prompt must short-circuit to null — nothing to diagnose");
            }
            finally
            {
                Environment.SetEnvironmentVariable("AZURE_OPENAI_ENDPOINT", savedEndpoint);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_API_KEY", savedKey);
                Environment.SetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT", savedDeployment);
            }
        }

        // ----------------------------------------------------------------
        // 3. LlmDiagnosisResult.Source (traceability — spec §4 Principle 3)
        // ----------------------------------------------------------------

        [Test]
        public void LlmDiagnosisResult_Source_AlwaysReturnsLlm()
        {
            var result = new LlmDiagnosisResult
            {
                WhatFailed = "test",
                WhyItFailed = "test",
                QuickFix = "test",
                Confidence = 0.85
            };
            result.Source.Should().Be("llm",
                "LlmDiagnosisResult.Source must always be 'llm' for traceability (spec §4 Principle 3)");
        }

        // ----------------------------------------------------------------
        // 4. AiAnalysisResult defaults (Source="rule", Confidence=0.0)
        // ----------------------------------------------------------------

        [Test]
        public void AiAnalysisResult_Source_DefaultsToRule()
        {
            var result = new AiAnalysisResult();
            result.Source.Should().Be("rule",
                "rule-based diagnosis is the default — LLM is fallback only (spec §0.2)");
        }

        [Test]
        public void AiAnalysisResult_Confidence_DefaultsToZero()
        {
            var result = new AiAnalysisResult();
            result.Confidence.Should().Be(0.0,
                "rule-based diagnosis has no confidence score — defaults to 0.0");
        }

        [Test]
        public void AiAnalysisResult_Source_CanBeSetToLlm()
        {
            var result = new AiAnalysisResult { Source = "llm", Confidence = 0.78 };
            result.Source.Should().Be("llm");
            result.Confidence.Should().Be(0.78);
        }

        // ----------------------------------------------------------------
        // 5. DebugInfoCategory.LLMDiagnosis enum value
        // ----------------------------------------------------------------

        [Test]
        public void DebugInfoCategory_LLMDiagnosis_HasValue12()
        {
            ((int)DebugInfoCategory.LLMDiagnosis).Should().Be(12,
                "LLMDiagnosis must be Category=12 per spec §6.4 — LLM diagnosis stored in DebugInfo table");
        }

        // ----------------------------------------------------------------
        // 6. FailureAnalysisBLL constructor injection (testability)
        // ----------------------------------------------------------------

        [Test]
        public void FailureAnalysisBLL_Constructor_AcceptsLlmDiagnosisClient()
        {
            // Verify the injection constructor exists and accepts the interface.
            // This is the seam that enables the LLM fallback to be mocked in tests.
            var stubClient = new StubLlmDiagnosisClient(isConfigured: false);
            var bll = new FailureAnalysisBLL(stubClient);
            bll.Should().NotBeNull(
                "FailureAnalysisBLL must accept an ILlmDiagnosisClient via constructor for testability");
        }

        [Test]
        public void FailureAnalysisBLL_DefaultConstructor_CreatesLlmDiagnosisClient()
        {
            // The default constructor must work without explicit injection —
            // it creates a LlmDiagnosisClient that reads env vars.
            var bll = new FailureAnalysisBLL();
            bll.Should().NotBeNull(
                "default constructor must work without explicit injection (spec §4 Principle 4 — opt-in)");
        }

        // ----------------------------------------------------------------
        // 7. ILlmDiagnosisClient contract — mock returning a result
        // ----------------------------------------------------------------

        [Test]
        public void ILlmDiagnosisClient_Mock_CanReturnConfiguredResult()
        {
            // Verify the interface contract: a mock/stub can return a configured
            // LlmDiagnosisResult with Source="llm" and a confidence score.
            // This is the shape FailureAnalysisBLL expects from a real LLM call.
            var stub = new StubLlmDiagnosisClient(
                isConfigured: true,
                result: new LlmDiagnosisResult
                {
                    WhatFailed = "[Step 3] [Locator] Element not visible",
                    WhyItFailed = "Locator matched a hidden element — measure-row interference",
                    QuickFix = "- Step 3: Add :not(.measure-row) to the row selector",
                    Confidence = 0.78
                });

            stub.IsConfigured.Should().BeTrue();
            var result = stub.DiagnoseAsync("## Task\nAnalyze").GetAwaiter().GetResult();
            result.Should().NotBeNull();
            result.Source.Should().Be("llm");
            result.Confidence.Should().Be(0.78);
            result.QuickFix.Should().Contain("measure-row");
        }

        /// <summary>
        /// Minimal stub implementation of ILlmDiagnosisClient for testing.
        /// Returns a configured result or null, based on constructor args.
        /// </summary>
        private class StubLlmDiagnosisClient : ILlmDiagnosisClient
        {
            private readonly bool _isConfigured;
            private readonly LlmDiagnosisResult _result;

            public StubLlmDiagnosisClient(bool isConfigured, LlmDiagnosisResult result = null)
            {
                _isConfigured = isConfigured;
                _result = result;
            }

            public bool IsConfigured => _isConfigured;

            public Task<LlmDiagnosisResult> DiagnoseAsync(string structuredPrompt)
            {
                if (!_isConfigured) return Task.FromResult<LlmDiagnosisResult>(null);
                return Task.FromResult(_result);
            }
        }
    }
}
