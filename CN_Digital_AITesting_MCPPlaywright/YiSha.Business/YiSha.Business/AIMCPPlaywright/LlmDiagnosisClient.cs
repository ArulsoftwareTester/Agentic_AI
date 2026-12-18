using System;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Phase 4 (Plugin L6): LLM-based failure diagnosis result DTO.
    /// Returned by <see cref="ILlmDiagnosisClient.DiagnoseAsync"/> when an LLM
    /// successfully produces a 3-section diagnosis from the structured prompt.
    /// </summary>
    public class LlmDiagnosisResult
    {
        /// <summary>Aggregated failure summary (maps to AiAnalysisResult.WhatFailed).</summary>
        public string WhatFailed { get; set; }

        /// <summary>Root-cause narrative (maps to AiAnalysisResult.WhyItFailed).</summary>
        public string WhyItFailed { get; set; }

        /// <summary>Actionable fix suggestions (maps to AiAnalysisResult.QuickFix).</summary>
        public string QuickFix { get; set; }

        /// <summary>LLM confidence score in [0.0, 1.0].</summary>
        public double Confidence { get; set; }

        /// <summary>Constant source tag for traceability (spec §4 Principle 3).</summary>
        public string Source => "llm";
    }

    /// <summary>
    /// Phase 4 (Plugin L6): LLM diagnosis client contract.
    ///
    /// Implementations read Azure OpenAI configuration from env vars and call
    /// the LLM with a structured prompt built by
    /// <see cref="FailureAnalysisBLL.BuildCopyForAiPrompt"/>. The client is a
    /// fallback: it is only invoked when the rule-based
    /// <see cref="FailureAnalysisBLL"/> returns empty or low-confidence results.
    ///
    /// Contract (spec §4 Principle 1, 6):
    ///   - Timeout: 60s per call
    ///   - Retry: 1 retry on transient failure
    ///   - Fallback: return null after retry exhaustion (never throw — caller
    ///     falls back to rule-based result as-is)
    /// </summary>
    public interface ILlmDiagnosisClient
    {
        /// <summary>
        /// Whether the LLM is configured (env vars present). When false,
        /// <see cref="DiagnoseAsync"/> returns null immediately without
        /// attempting a call.
        /// </summary>
        bool IsConfigured { get; }

        /// <summary>
        /// Invoke the LLM with a structured failure-diagnosis prompt.
        /// Returns null if the LLM is not configured, times out, or returns
        /// an unparseable response. Never throws.
        /// </summary>
        /// <param name="structuredPrompt">The CopyForAiText prompt built by
        /// <see cref="FailureAnalysisBLL.BuildCopyForAiPrompt"/>.</param>
        Task<LlmDiagnosisResult> DiagnoseAsync(string structuredPrompt);
    }

    /// <summary>
    /// Phase 4 (Plugin L6): Placeholder LLM diagnosis client.
    ///
    /// Reads AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_KEY / AZURE_OPENAI_DEPLOYMENT
    /// from the environment. <see cref="DiagnoseAsync"/> currently returns null
    /// (placeholder) — the actual Azure OpenAI HTTP call will be wired in a
    /// follow-up task. Structured logging is emitted so the console can track
    /// plugin status even while the LLM is a stub.
    ///
    /// Design notes:
    ///   - Env var names follow the task spec (AZURE_OPENAI_*) and are kept
    ///     distinct from the Python pipeline's OPENAI_API_KEY so the two
    ///     integrations can be configured independently.
    ///   - The class is sealed and non-static so it can be instantiated by
    ///     <see cref="FailureAnalysisBLL"/>'s default constructor and replaced
    ///     by a mock in unit tests via constructor injection.
    /// </summary>
    public sealed class LlmDiagnosisClient : ILlmDiagnosisClient
    {
        private const string PluginName = "L6";
        private const string Stage = "post-run";
        private const int TimeoutSeconds = 60;

        private readonly string _endpoint;
        private readonly string _apiKey;
        private readonly string _deployment;

        /// <summary>
        /// Create a client reading configuration from environment variables.
        /// Missing env vars are tolerated: <see cref="IsConfigured"/> returns
        /// false and <see cref="DiagnoseAsync"/> short-circuits to null.
        /// </summary>
        public LlmDiagnosisClient()
        {
            _endpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT") ?? string.Empty;
            _apiKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY") ?? string.Empty;
            _deployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT") ?? string.Empty;
        }

        /// <inheritdoc />
        public bool IsConfigured =>
            !string.IsNullOrWhiteSpace(_endpoint)
            && !string.IsNullOrWhiteSpace(_apiKey)
            && !string.IsNullOrWhiteSpace(_deployment);

        /// <inheritdoc />
        public async Task<LlmDiagnosisResult> DiagnoseAsync(string structuredPrompt)
        {
            if (!IsConfigured)
            {
                LogStructured("skipped", artifactCount: 0, cost: 0.0,
                    reason: "AZURE_OPENAI_* env vars not set — falling back to rule-based result");
                return await Task.FromResult<LlmDiagnosisResult>(null);
            }

            if (string.IsNullOrWhiteSpace(structuredPrompt))
            {
                LogStructured("skipped", artifactCount: 0, cost: 0.0,
                    reason: "structured prompt is empty — nothing to diagnose");
                return await Task.FromResult<LlmDiagnosisResult>(null);
            }

            // Placeholder: actual Azure OpenAI HTTP call will be implemented in a
            // follow-up task. For now we emit a "not_invoked" structured log and
            // return null so the caller falls back to the rule-based result
            // (spec §4 Principle 1 — graceful fallback, no regression).
            LogStructured("not_invoked", artifactCount: 0, cost: 0.0,
                reason: "LlmDiagnosisClient is a placeholder — Azure OpenAI call not yet wired");

            return await Task.FromResult<LlmDiagnosisResult>(null);
        }

        /// <summary>
        /// Emit a structured JSON log line consumable by HarnessConsole.
        /// Format: {"plugin":"L6","stage":"post-run","status":"...","artifact_count":N,"cost":X.XX,"reason":"..."}
        /// </summary>
        private static void LogStructured(string status, int artifactCount, double cost, string reason = null)
        {
            var payload = new
            {
                plugin = PluginName,
                stage = Stage,
                status,
                artifact_count = artifactCount,
                cost = cost.ToString("F4"),
                reason = reason ?? string.Empty
            };
            LogHelper.Info($"[LlmDiagnosisClient] {JsonConvert.SerializeObject(payload)}");
        }
    }
}
