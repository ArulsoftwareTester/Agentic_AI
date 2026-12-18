using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    public class FailureAnalysisService
    {
        private readonly TestCaseRunHistoryEntityService _runHistoryService = new TestCaseRunHistoryEntityService();
        private readonly TestCaseRunResultService _runResultService = new TestCaseRunResultService();
        private readonly AIWorkFlowService _aiWorkFlowService = new AIWorkFlowService();

        public async Task<TData<string>> AnalyzeFailureAsync(long runHistoryId)
        {
            TData<string> obj = new TData<string>();

            var runHistory = await _runHistoryService.GetEntity(runHistoryId);
            if (runHistory == null)
            {
                obj.Tag = 0;
                obj.Message = "TestCaseRunHistoryEntity not found";
                return obj;
            }

            if (runHistory.RunResult != TestCaseRunResult.Failure)
            {
                obj.Tag = 0;
                obj.Message = "Test case did not fail, no analysis needed";
                return obj;
            }

            try
            {
                var workFlowEntityList = await _aiWorkFlowService.GetList(new AIWorkFlowListParam());
                var analyzeWorkFlowEntity = workFlowEntityList?
                    .Where(entity => entity.ProjectId == runHistory.ProjectId
                        && entity.WorkFlowEnum == WorkFlowEnum.AnalyzeCaseRunIssueSummary)
                    .FirstOrDefault();

                if (analyzeWorkFlowEntity == null)
                {
                    obj.Tag = 0;
                    obj.Message = "AnalyzeCaseRunIssueSummary workflow not configured for this project";
                    return obj;
                }

                var failureDetails = await BuildFailureDetailsAsync(runHistory);

                Dictionary<string, string> inputDIC = new Dictionary<string, string>
                {
                    { "runGuid", runHistory.RunGuid }
                };

                var difyWorkFlowHelper = new DifyWorkFlowHelper(analyzeWorkFlowEntity.BaseUrl, analyzeWorkFlowEntity.ApiKey);
                var postResult = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(new DefyTestCaseWorkFlowRequest
                {
                    response_mode = "blocking",
                    user = "ai",
                    inputs = inputDIC
                });

                string aiSuggestion = string.Empty;
                string issueSummary = string.Empty;

                if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                {
                    JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                    var outputJsonStr = jsonObject.SelectToken("data.outputs.output")?.ToString();
                    JObject outputJson = JObject.Parse(outputJsonStr);
                    aiSuggestion = outputJson["aiSuggestion"]?.ToString();
                    issueSummary = outputJson["issueSummary"]?.ToString();
                }
                else
                {
                    LogHelper.Warn($"FailureAnalysis AI workflow returned non-OK status: {postResult.Status}, ResponseStr: {postResult.ResponseStr?.Substring(0, Math.Min(500, postResult.ResponseStr?.Length ?? 0))}");
                }

                if (!string.IsNullOrEmpty(aiSuggestion) && !string.IsNullOrEmpty(issueSummary))
                {
                    runHistory.AiSuggestion = aiSuggestion;
                    runHistory.IssueSummary = issueSummary;
                    await _runHistoryService.SaveForm(runHistory);
                }
                else
                {
                    LogHelper.Warn($"FailureAnalysis Dify returned empty output for RunHistoryId={runHistoryId}, Status={postResult.Status}");
                }

                obj.Data = aiSuggestion;
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"FailureAnalysisService.AnalyzeFailureAsync failed for RunHistoryId={runHistoryId}: {ex.Message}", ex);
                obj.Tag = 0;
                obj.Message = $"AI analysis failed: {ex.Message}";
            }

            return obj;
        }

        private async Task<string> BuildFailureDetailsAsync(TestCaseRunHistoryEntity runHistory)
        {
            try
            {
                var runResults = await _runResultService.GetList(new TestCaseRunResultListParam
                {
                    RunGuid = runHistory.RunGuid
                });

                if (runResults == null || !runResults.Any())
                    return string.Empty;

                var failedSteps = runResults
                    .Where(r => !string.IsNullOrEmpty(r.ActualResult))
                    .Where(r =>
                    {
                        try
                        {
                            var decoded = SecurityHelper.Base64Decoded(r.ActualResult);
                            return !decoded.Replace(" ", "").Contains("\"status\":\"passed\"");
                        }
                        catch { return false; }
                    })
                    .Select(r => new
                    {
                        TestSteps = r.TestSteps,
                        ExpectResult = r.ExpectResult,
                        ActualResult = SecurityHelper.Base64Decoded(r.ActualResult)
                    })
                    .ToList();

                return JsonConvert.SerializeObject(new
                {
                    Module = runHistory.Module,
                    TestName = runHistory.TestName,
                    TestCaseId = runHistory.TestCaseId,
                    RunGuid = runHistory.RunGuid,
                    FailedSteps = failedSteps
                });
            }
            catch (Exception ex)
            {
                LogHelper.Error($"BuildFailureDetailsAsync failed: {ex.Message}", ex);
                return string.Empty;
            }
        }
    }
}
