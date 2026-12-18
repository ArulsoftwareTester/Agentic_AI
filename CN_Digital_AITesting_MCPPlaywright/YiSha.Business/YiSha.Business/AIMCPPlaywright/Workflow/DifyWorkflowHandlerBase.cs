using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Workflow
{
    /// <summary>
    /// Base class for handlers that wrap the legacy Dify HTTP call. Provides
    /// the common "resolve AIWorkFlowEntity → call DifyWorkFlowHelper → return
    /// WorkflowResult" pipeline so concrete handlers only override the parts
    /// that actually differ: input building and output parsing.
    ///
    /// Thin-wrapper handlers (Standardize / FailureAnalysis / BatchStatus /
    /// TestCaseStandardize) override nothing beyond BuildInputs — they preserve
    /// EXACT current behavior. New-behavior handlers (BreakingChange*) override
    /// BuildInputs to inject ontology context into the Dify prompt inputs.
    /// </summary>
    public abstract class DifyWorkflowHandlerBase : IWorkflowHandler
    {
        protected readonly AIWorkFlowBLL _aiWorkFlowBLL;

        /// <summary>The WorkFlowEnum this handler serves (single by default;
        /// override SupportedWorkFlows to serve multiple).</summary>
        protected abstract WorkFlowEnum PrimaryFlow { get; }

        public virtual WorkFlowEnum[] SupportedWorkFlows => new[] { PrimaryFlow };

        protected DifyWorkflowHandlerBase(AIWorkFlowBLL aiWorkFlowBLL)
        {
            _aiWorkFlowBLL = aiWorkFlowBLL ?? throw new ArgumentNullException(nameof(aiWorkFlowBLL));
        }

        public async Task<WorkflowResult> ExecuteAsync(WorkflowContext ctx, CancellationToken ct = default)
        {
            if (ctx.ProjectId <= 0)
            {
                return WorkflowResult.Error($"Invalid ProjectId={ctx.ProjectId} for {PrimaryFlow}");
            }

            // 1. Resolve AIWorkFlowEntity (BaseUrl + ApiKey) — same lookup the
            //    legacy call sites did via TestCaseBLL.GetAIWorkFlowEntity /
            //    BreakingChangeBLL.GetAIWorkFlowEntity (both call AIWorkFlowBLL.GetList).
            var entity = await ResolveWorkFlowEntity(ctx.ProjectId);
            if (entity == null || string.IsNullOrWhiteSpace(entity.BaseUrl))
            {
                return WorkflowResult.Error(
                    $"No AIWorkFlowEntity configured for project={ctx.ProjectId}, flow={PrimaryFlow}. " +
                    "Configure the workflow endpoint in Admin → AIWorkFlow.");
            }

            // 2. Build inputs (subclass-specific).
            var inputs = BuildInputs(ctx);
            if (inputs == null || inputs.Count == 0)
            {
                return WorkflowResult.Error($"Handler {GetType().Name} produced empty inputs for {PrimaryFlow}");
            }

            // 3. Call Dify (subclass can override call strategy).
            var (status, responseJson) = await CallDifyAsync(entity, ctx, inputs, ct);

            // 4. Translate Dify status → WorkflowStatus.
            if (!string.Equals(status, "ok", StringComparison.OrdinalIgnoreCase))
            {
                return status.IndexOf("timeout", StringComparison.OrdinalIgnoreCase) >= 0
                    ? WorkflowResult.Timeout($"Dify {PrimaryFlow} timed out: {responseJson}")
                    : WorkflowResult.Error($"Dify {PrimaryFlow} returned status={status}: {responseJson}", responseJson);
            }

            // 5. Parse response (subclass-specific; default = pass through raw).
            var parsed = ParseResponse(responseJson, ctx);
            return WorkflowResult.Ok(responseJson, parsed, $"{PrimaryFlow} OK");
        }

        /// <summary>Resolve the AIWorkFlowEntity for this handler's PrimaryFlow.
        /// Default: AIWorkFlowBLL.GetList by projectId + PrimaryFlow, first hit.</summary>
        protected virtual async Task<AIWorkFlowEntity> ResolveWorkFlowEntity(long projectId)
        {
            var param = new AIWorkFlowListParam { ProjectId = projectId, WorkFlowEnum = PrimaryFlow };
            var list = await _aiWorkFlowBLL.GetList(param);
            return list?.Data?.FirstOrDefault();
        }

        /// <summary>Build the Dify inputs dict from context. Subclass-specific.
        /// Base provides the common "user" + "response_mode" keys; subclass
        /// adds its own keys.</summary>
        protected virtual Dictionary<string, string> BuildInputs(WorkflowContext ctx)
        {
            var inputs = new Dictionary<string, string>(ctx.Inputs ?? new Dictionary<string, string>());
            return inputs;
        }

        /// <summary>Call Dify. Default: CallWorkFlow (handles streaming detection).
        /// Subclasses override to use CallWorkFlowWithNoTimeLimit or
        /// CallWorkFlowWithTimeout when the legacy call site used those.</summary>
        protected virtual async Task<(string Status, string ResponseJson)> CallDifyAsync(
            AIWorkFlowEntity entity,
            WorkflowContext ctx,
            Dictionary<string, string> inputs,
            CancellationToken ct)
        {
            var helper = new DifyWorkFlowHelper(entity.BaseUrl, entity.ApiKey);
            var request = new DefyTestCaseWorkFlowRequest
            {
                response_mode = ctx.ResponseMode ?? "blocking",
                user = ctx.User ?? string.Empty,
                inputs = inputs,
            };

            // Preserve legacy timeout semantics: 0 = no limit, >0 = with timeout.
            if (ctx.TimeoutSeconds > 0)
            {
                var (s, r) = await helper.CallWorkFlowWithTimeout(request, ctx.TimeoutSeconds);
                return (s, r);
            }
            var (status, response) = await helper.CallWorkFlow(request);
            return (status, response);
        }

        /// <summary>Parse the Dify response body into a typed object.
        /// Default: return null (caller uses raw ResponseJson).
        /// Subclasses override to extract the "data.outputs.output" payload
        /// and deserialize into the shape the legacy call site expected.</summary>
        protected virtual object ParseResponse(string responseJson, WorkflowContext ctx)
        {
            return null;
        }
    }
}
