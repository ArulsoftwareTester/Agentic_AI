using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json;
using Newtonsoft.Json.Converters;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Workflow
{
    /// <summary>
    /// BreakingChange UPDATE handler — identifies which existing test cases are
    /// affected by a breaking change (WorkFlowEnum.IdentifyEffectOnBreakingChange).
    ///
    /// Hybrid ontology approach (user decision): C# pre-filter (预筛) + LLM
    /// precision judgment (精判). OntologyImpactContext is injected into Dify
    /// inputs so the LLM can reason about entity relationships when judging
    /// case-level impact.
    ///
    /// Context.Properties expected keys:
    ///   - "BreakingChangeEntity" (BreakingChangeEntity) — required
    ///   - "TestCaseGroup" (List&lt;TestCaseEntity&gt;) — required, one group per call
    ///   - "OntologyImpactContext" (OntologyImpactContext) — optional, soft-gate
    /// </summary>
    public class BreakingChangeUpdateHandler : DifyWorkflowHandlerBase
    {
        public BreakingChangeUpdateHandler(AIWorkFlowBLL aiWorkFlowBLL)
            : base(aiWorkFlowBLL) { }

        protected override WorkFlowEnum PrimaryFlow => WorkFlowEnum.IdentifyEffectOnBreakingChange;

        protected override Dictionary<string, string> BuildInputs(WorkflowContext ctx)
        {
            if (!ctx.Properties.TryGetValue("BreakingChangeEntity", out var bcRaw) ||
                bcRaw is not BreakingChangeEntity bc)
            {
                throw new InvalidOperationException(
                    "BreakingChangeUpdateHandler requires ctx.Properties['BreakingChangeEntity']");
            }

            if (!ctx.Properties.TryGetValue("TestCaseGroup", out var groupRaw) ||
                groupRaw is not List<TestCaseEntity> testCases)
            {
                throw new InvalidOperationException(
                    "BreakingChangeUpdateHandler requires ctx.Properties['TestCaseGroup']");
            }

            // Build testCaseJsonList — mirror legacy BreakingChangeBLL.BreakChangeAiFlowOfUpdate format.
            var mapList = testCases.Select(s => new
            {
                TestCaseId = s.Id.ToString(),
                bc.Module,
                TestCase = s.TestName,
                TestSteps = s.TestCaseDetail,
                ExpectResult = s.ExpectedResult,
            }).ToList();

            var request = new { TestCaseJsonList = mapList };
            var jsonSettings = new JsonSerializerSettings();
            jsonSettings.Converters.Add(new StringEnumConverter());
            string requestBody = JsonConvert.SerializeObject(request, jsonSettings);
            string requestBodyB64 = SecurityHelper.Base64Encoded(requestBody);

            var inputs = new Dictionary<string, string>
            {
                ["testCaseJsonList"] = requestBodyB64,
                ["breakingChangeId"] = bc.Id.ToString(),
                ["changeTitle"] = bc.ChangeTitle ?? string.Empty,
                ["changeDescription"] = bc.ChangeDescription ?? string.Empty,
            };

            // P-WorkflowIoC: inject ontology impact context (hybrid: C# pre-filter + LLM 精判).
            // Soft-gate: if ontology not configured, proceed WITHOUT context (graceful degradation).
            if (ctx.Properties.TryGetValue("OntologyImpactContext", out var oicRaw) &&
                oicRaw is OntologyImpactContext oic)
            {
                inputs["ontologyContext"] = oic.ToDifyInputJson();
            }

            return inputs;
        }

        protected override object ParseResponse(string responseJson, WorkflowContext ctx)
        {
            // Mirror legacy parsing: data.outputs.output → base64 decode →
            // BreakingChangeAndTestCaseMappingTable → List<BreakingChangeAndTestCaseMappingEntity>
            var result = new List<BreakingChangeAndTestCaseMappingEntity>();
            try
            {
                var root = JObject.Parse(responseJson);
                var outputToken = root.SelectToken("data.outputs.output");
                if (outputToken == null) return result;

                string decoded = SecurityHelper.Base64Decoded(outputToken.ToString());
                var decodedObj = JObject.Parse(decoded);
                var tableStr = decodedObj.SelectToken("BreakingChangeAndTestCaseMappingTable")?.ToString();
                if (!string.IsNullOrWhiteSpace(tableStr))
                {
                    result = JsonConvert.DeserializeObject<List<BreakingChangeAndTestCaseMappingEntity>>(tableStr)
                             ?? new List<BreakingChangeAndTestCaseMappingEntity>();
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[BreakingChangeUpdateHandler] ParseResponse failed: {ex.Message}");
            }
            return result;
        }
    }
}
