using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.BreakingChange;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Workflow
{
    /// <summary>
    /// BreakingChange ADD handler — generates new test cases for a breaking change
    /// that introduces new features (WorkFlowEnum.GenerateTestCaseFromPRDFile).
    ///
    /// Hybrid ontology approach: same as Update handler — C# pre-filter (预筛) +
    /// LLM precision judgment (精判). Uses CallWorkFlowWithNoTimeLimit (legacy
    /// behavior: long-running, no timeout) since case generation can take minutes.
    ///
    /// Context.Properties expected keys:
    ///   - "BreakingChangeEntity" (BreakingChangeEntity) — required
    ///   - "OntologyImpactContext" (OntologyImpactContext) — optional, soft-gate
    /// </summary>
    public class BreakingChangeAddHandler : DifyWorkflowHandlerBase
    {
        public BreakingChangeAddHandler(AIWorkFlowBLL aiWorkFlowBLL)
            : base(aiWorkFlowBLL) { }

        protected override WorkFlowEnum PrimaryFlow => WorkFlowEnum.GenerateTestCaseFromPRDFile;

        protected override Dictionary<string, string> BuildInputs(WorkflowContext ctx)
        {
            if (!ctx.Properties.TryGetValue("BreakingChangeEntity", out var bcRaw) ||
                bcRaw is not BreakingChangeEntity bc)
            {
                throw new InvalidOperationException(
                    "BreakingChangeAddHandler requires ctx.Properties['BreakingChangeEntity']");
            }

            var inputs = new Dictionary<string, string>
            {
                ["chapterName"] = bc.ChangeTitle ?? string.Empty,
                ["newFeatureDescription"] = bc.ChangeDescription ?? string.Empty,
                ["projectId"] = bc.ProjectId.ToString(),
            };

            // P-WorkflowIoC: inject ontology impact context (hybrid: C# pre-filter + LLM 精判).
            if (ctx.Properties.TryGetValue("OntologyImpactContext", out var oicRaw) &&
                oicRaw is OntologyImpactContext oic)
            {
                inputs["ontologyContext"] = oic.ToDifyInputJson();
            }

            return inputs;
        }

        /// <summary>
        /// Override to use CallWorkFlowWithNoTimeLimit (legacy behavior for Add:
        /// case generation is long-running, no timeout limit).
        /// </summary>
        protected override async Task<(string Status, string ResponseJson)> CallDifyAsync(
            AIWorkFlowEntity entity,
            WorkflowContext ctx,
            Dictionary<string, string> inputs,
            CancellationToken ct)
        {
            var helper = new DifyWorkFlowHelper(entity.BaseUrl, entity.ApiKey);
            // CallWorkFlowWithNoTimeLimit accepts object and serializes via JsonConvert.
            // Use the same request shape as DefyTestCaseWorkFlowRequest for consistency.
            var postData = new
            {
                user = ctx.User ?? string.Empty,
                response_mode = ctx.ResponseMode ?? "blocking",
                inputs = inputs,
            };
            return await helper.CallWorkFlowWithNoTimeLimit(postData);
        }

        protected override object ParseResponse(string responseJson, WorkflowContext ctx)
        {
            // Mirror legacy parsing: data.outputs.output → base64 decode →
            // TestCases → List<BreakingChangeAndTestCaseMappingOfAdd>
            var result = new List<BreakingChangeAndTestCaseMappingOfAdd>();
            try
            {
                var root = JObject.Parse(responseJson);
                var outputToken = root.SelectToken("data.outputs.output");
                if (outputToken == null) return result;

                string decoded = SecurityHelper.Base64Decoded(outputToken.ToString());
                var decodedObj = JObject.Parse(decoded);
                var testCasesStr = decodedObj.GetValue("TestCases")?.ToString();
                if (!string.IsNullOrWhiteSpace(testCasesStr))
                {
                    result = JsonConvert.DeserializeObject<List<BreakingChangeAndTestCaseMappingOfAdd>>(testCasesStr)
                             ?? new List<BreakingChangeAndTestCaseMappingOfAdd>();
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[BreakingChangeAddHandler] ParseResponse failed: {ex.Message}");
            }
            return result;
        }
    }
}
