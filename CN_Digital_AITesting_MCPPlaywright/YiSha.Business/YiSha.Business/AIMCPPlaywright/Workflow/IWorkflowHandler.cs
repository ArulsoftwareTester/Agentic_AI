using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright.Workflow
{
    /// <summary>
    /// IoC dispatcher for AI workflow calls (replaces scattered DifyWorkFlowHelper
    /// call sites). Each handler declares which WorkFlowEnum values it supports;
    /// WorkflowOrchestrator routes by enum ("到了谁谁执行" — dispatch to the
    /// registered handler whose SupportedWorkFlows contains the requested enum).
    ///
    /// Scope (per unified-input-wizard spec + user directive):
    ///   - This dispatcher ONLY governs upload-time + breaking-change workflows.
    ///   - It does NOT touch the test-step execution orchestrator
    ///     (OrchestratorStepExecutor / OrchestratorEngine / CaseExecutionOrchestrator).
    ///   - siteware is abandoned; no handler covers it.
    ///
    /// Handler categories:
    ///   1. Thin wrappers (preserve EXACT current behavior): StandardizeHandler,
    ///      FailureAnalysisHandler, BatchStatusHandler, TestCaseStandardizeHandler.
    ///   2. New-behavior handlers: BreakingChangeUpdateHandler,
    ///      BreakingChangeAddHandler (inject ontology), UploadDocumentHandler.
    /// </summary>
    public interface IWorkflowHandler
    {
        /// <summary>WorkFlowEnum values this handler can serve.</summary>
        WorkFlowEnum[] SupportedWorkFlows { get; }

        /// <summary>Execute the workflow. Handler resolves its own AIWorkFlowEntity
        /// (BaseUrl + ApiKey) from ctx.ProjectId + its supported enum.</summary>
        Task<WorkflowResult> ExecuteAsync(WorkflowContext ctx, CancellationToken ct = default);
    }

    /// <summary>
    /// Status of a workflow execution. Mirrors DifyWorkFlowHelper's status strings
    /// so thin-wrapper handlers can pass through without translation.
    /// </summary>
    public enum WorkflowStatus
    {
        /// <summary>HTTP 200 + response parsed successfully.</summary>
        Ok,

        /// <summary>Request exceeded its time budget.</summary>
        Timeout,

        /// <summary>Network / HTTP / parse error.</summary>
        Error,

        /// <summary>No handler registered for the requested WorkFlowEnum.</summary>
        Unsupported,
    }

    /// <summary>
    /// Immutable input to a handler. Carries everything a handler needs to
    /// resolve its AIWorkFlowEntity, build the Dify request, and parse output.
    /// The Properties bag holds heterogeneous payloads (BreakingChangeEntity,
    /// TestCaseEntity, batch id, etc.) since call sites vary.
    /// </summary>
    public sealed class WorkflowContext
    {
        /// <summary>Project ID — used to resolve AIWorkFlowEntity (BaseUrl + ApiKey).</summary>
        public long ProjectId { get; init; }

        /// <summary>Project name (e.g., "oneforma") — used to load ontology.yaml
        /// for ontology-aware handlers. Optional; absent = skip ontology injection.</summary>
        public string ProjectName { get; init; }

        /// <summary>Optional run GUID (for trace correlation in logs).</summary>
        public string RunGuid { get; init; }

        /// <summary>Dify "user" field (account name / caller identity).</summary>
        public string User { get; init; }

        /// <summary>Dify "response_mode" — "blocking" or "streaming".</summary>
        public string ResponseMode { get; init; } = "blocking";

        /// <summary>Flat string inputs (the common case — Dify inputs dict).</summary>
        public Dictionary<string, string> Inputs { get; init; } = new();

        /// <summary>
        /// Heterogeneous payload bag for non-string entities. Keys are
        /// handler-defined (e.g., "BreakingChangeEntity", "TestCaseEntity").
        /// Handlers pull only what they need; absent keys → handler defaults.
        /// </summary>
        public Dictionary<string, object> Properties { get; init; } = new();

        /// <summary>Per-call timeout in seconds (0 = use handler default).</summary>
        public int TimeoutSeconds { get; init; }
    }

    /// <summary>
    /// Result of a workflow execution. Thin-wrapper handlers populate
    /// ResponseJson with the raw Dify body; new-behavior handlers populate
    /// Parsed with a typed object for downstream consumption.
    /// </summary>
    public sealed class WorkflowResult
    {
        public WorkflowStatus Status { get; init; }

        /// <summary>Raw HTTP response body (Dify JSON). Null on Unsupported.</summary>
        public string ResponseJson { get; init; }

        /// <summary>Handler-specific parsed object (e.g., List&lt;TestCaseMapping&gt;).</summary>
        public object Parsed { get; init; }

        /// <summary>Human-readable status / error message.</summary>
        public string Message { get; init; }

        public static WorkflowResult Ok(string responseJson, object parsed = null, string message = null) =>
            new() { Status = WorkflowStatus.Ok, ResponseJson = responseJson, Parsed = parsed, Message = message };

        public static WorkflowResult Timeout(string message) =>
            new() { Status = WorkflowStatus.Timeout, Message = message };

        public static WorkflowResult Error(string message, string responseJson = null) =>
            new() { Status = WorkflowStatus.Error, Message = message, ResponseJson = responseJson };

        public static WorkflowResult Unsupported(string message) =>
            new() { Status = WorkflowStatus.Unsupported, Message = message };
    }
}
