using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.SiteAware;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// 如果存在Processing的条目且当前时间减去update时间<预估处理时间则放弃任务等待，
    /// 如果当存在Processing的条目且前时间减去update时间>=预估处理时间则发送该条目重试，
    /// 如果不存在Processing的条目则使用状态为New的条目发送给dify。
    /// </summary>
    public class OptimizePostTestCaseToAIAgentJob : IJobTask
    {
        AIWorkFlowBLL aiWorkFlowBLL = new();
        CaseTempBLL caseTempBLL = new();
        OptimizeInsightBLL optimizeInsightBLL = new();
        OptimizeBatchLogBLL optimizeBatchLogBLL = new();
        /// <summary>
        /// 使用CaseArchive的用户名
        /// </summary>
        public const string _identifyEffectOnCaseArchiveUserName = "ai_test@centific.com";
        /// <summary>
        /// 
        /// </summary>
        /// <returns></returns>
        public async Task<TData> Start()
        {
            try
            {
                TData obj = new();
                //从CaseTemp中查询状态为New或Processing的条目
                var testCaseTempEntitys = await caseTempBLL.GetList(new CaseTempListParam() { StatusList = [CaseTempStatusEnum.New, CaseTempStatusEnum.Processing] });
                if (testCaseTempEntitys == null || testCaseTempEntitys.Data == null || testCaseTempEntitys.Data.Count > 0)
                {
                    //New和Processing都会被纳入执行范围，对于有Processing被纳入的情况，New就不需要执行了
                    bool isNewRun = testCaseTempEntitys.Data.Any(a => a.Status == CaseTempStatusEnum.Processing);
                    List<OptimizeTestCaseParam> OptimizeTestCaseParamList = new List<OptimizeTestCaseParam>();
                    foreach (var testCaseTempEntity in testCaseTempEntitys.Data)
                    {
                        OptimizeTestCaseParamList.Add(
                            new OptimizeTestCaseParam
                            {
                                CaseTempEntity = testCaseTempEntity,
                                isNewRun = isNewRun,
                                Key = testCaseTempEntity.Id.ToString()
                            }
                            );
                    }
                    MultiThreadRunner<OptimizeTestCaseParam> multiThreadRunner = new MultiThreadRunner<OptimizeTestCaseParam>(5, OptimizeTestCase, OptimizeTestCaseParamList);
                    await multiThreadRunner.ExecuteAsync();
                }
                obj.Tag = 1;
                return obj;
            }
            catch (Exception ex)
            {
                Console.WriteLine(ex.ToString());
                LogHelper.Error(ex.Message);
                return new TData { Tag = 0, Message = "An error occurred: " + ex.Message };
            }
        }
        public class OptimizeTestCaseParam : MultiTheadBaseKey
        {
            public CaseTempEntity CaseTempEntity { get; set; }
            public bool isNewRun { get; set; }
        }
        private async Task<object> OptimizeTestCase(OptimizeTestCaseParam optimizeTestCaseParam)
        {
            var testCaseTempEntity = optimizeTestCaseParam.CaseTempEntity;
            bool isNewRun = optimizeTestCaseParam.isNewRun;
            //现在的时间
            DateTime now = DateTime.Now;
            //CaseArchive预估处理时间
            int CaseArchiveEstimatedProcessingTime = GlobalContext.TestingCopilotConfig.CaseArchiveEstimatedProcessingTime;
            //Case已逝去的时间，分钟
            double totalMinutes = (now - testCaseTempEntity.BaseCreateTime.Value).TotalMinutes;
            //如果存在Processing的条目
            if (testCaseTempEntity.Status == CaseTempStatusEnum.Processing)
            {
                //如果存在Processing的条目且当前时间减去update时间<预估处理时间则放弃任务等待
                if (totalMinutes < CaseArchiveEstimatedProcessingTime)
                {
                    return new TData { Tag = 1 };
                }
                //如果当存在Processing的条目且前时间减去update时间>=预估处理时间则发送该条目重试，
                if (totalMinutes >= CaseArchiveEstimatedProcessingTime)
                {
                    //调用AI 工作流相关
                    var (caseArchiveAiFlowOutput, base64Result) = await CaseArchiveToAiFlow(testCaseTempEntity);
                    if (!caseArchiveAiFlowOutput.CaseTempId.IsNullOrZero())
                    {
                        //保存和更新CaseArchiveAiFlowOutput TestCaseTempEntity
                        await SaveOptimizeInsightEntity(testCaseTempEntity, caseArchiveAiFlowOutput, base64Result);
                    }
                }
            }
            //如果不存在Processing的条目则使用状态为New的条目发送给dify。
            else if (testCaseTempEntity.Status == CaseTempStatusEnum.New && !isNewRun)
            {
                //调用AI 工作流相关
                var (caseArchiveAiFlowOutput, base64Result) = await CaseArchiveToAiFlow(testCaseTempEntity);
                if (!caseArchiveAiFlowOutput.CaseTempId.IsNullOrZero())
                {
                    //保存和更新CaseArchiveAiFlowOutput TestCaseTempEntity
                    await SaveOptimizeInsightEntity(testCaseTempEntity, caseArchiveAiFlowOutput, base64Result);
                }
            }
            return new TData { Tag = 1 };
        }
        /// <summary>
        /// 保存和更新CaseArchiveAiFlowOutput TestCaseTempEntity
        /// </summary>
        /// <param name="testCaseTempEntity"></param>
        /// <param name="caseArchiveAiFlowOutput"></param>
        /// <param name="base64Result"></param>
        /// <returns></returns>
        public async Task SaveOptimizeInsightEntity(CaseTempEntity testCaseTempEntity, CaseArchiveAiFlowOutput caseArchiveAiFlowOutput, string base64Result = null)
        {
            //保存问题追踪
            OptimizeInsightEntity optimizeInsightEntity = new()
            {
                BaseCreateTime = DateTime.Now,
                CaseTempId = testCaseTempEntity.Id.Value,
                Problem = caseArchiveAiFlowOutput.OptimizeInsight?.Problem,
                Optimization = caseArchiveAiFlowOutput.OptimizeInsight?.Optimization,
                QualityInspection = caseArchiveAiFlowOutput.OptimizeInsight?.QualityInspection,
                TestCaseBase64Result = base64Result
            };
            await optimizeInsightBLL.SaveForm(optimizeInsightEntity);

            //状态为Finish，更新update时间戳。
            if (caseArchiveAiFlowOutput.CaseTemps.Count > 0)
            {
                for (int i = 0; i < caseArchiveAiFlowOutput.CaseTemps.Count; i++)
                {
                    CaseTempEntity testCaseTemp = JsonConvert.DeserializeObject<CaseTempEntity>(JsonConvert.SerializeObject(testCaseTempEntity));
                    //状态为Finish，更新update时间戳。
                    testCaseTemp.BaseModifyTime = DateTime.Now;
                    testCaseTemp.Status = CaseTempStatusEnum.Finished;
                    if (i != 0)
                    {
                        testCaseTemp.Id = null;
                    }
                    testCaseTemp.ReasonsOptimization = optimizeInsightEntity.Optimization;
                    testCaseTemp.TestCaseDetail = caseArchiveAiFlowOutput.CaseTemps[i].TestCaseDetail;
                    testCaseTemp.TestId = $"{testCaseTemp.TestId}00{i}";
                    testCaseTemp.RoleId = caseArchiveAiFlowOutput.CaseTemps[i].Role;
                    //保存 CaseTempEntity
                    await caseTempBLL.SaveForm(testCaseTemp);
                }

                // 根据OptimizeBatchLogId更新OptimizeBatchLog表的Status字段为1
                if (testCaseTempEntity.OptimizeBatchLogId > 0)
                {
                    var batchLogResult = await optimizeBatchLogBLL.GetEntity(testCaseTempEntity.OptimizeBatchLogId);
                    if (batchLogResult.Data != null)
                    {
                        var batchLog = batchLogResult.Data;
                        batchLog.Status = OptimizeBatchLogStatusEnum.Completed;
                        await optimizeBatchLogBLL.SaveForm(batchLog);
                    }
                }
            }
        }
        /// <summary>
        /// 调用AI 工作流相关
        /// </summary>
        /// <returns></returns>
        public async Task<(CaseArchiveAiFlowOutput, string)> CaseArchiveToAiFlow(CaseTempEntity testCaseTempEntitie)
        {
            CaseArchiveAiFlowOutput caseArchiveAiFlowOutput = new();
            string base64Result = null;
            // 获取使用 CaseArchive 专用的AIWorkFlowEntity
            AIWorkFlowEntity aIWorkFlowEntity = await GetAIWorkFlowEntity(testCaseTempEntitie.ProjectId);
            DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);

            //请求体构建
            Dictionary<string, string> inputDIC = new()
                        {
                            {"caseTempId", testCaseTempEntitie.Id.ToString()},
                            {"testSteps", testCaseTempEntitie.TestCaseDetail},
                            {"preconditions", testCaseTempEntitie.Preconditions},
                            {"expectResult", testCaseTempEntitie.ExpectedResult},
                            {"projectId", testCaseTempEntitie.ProjectId.ParseToString()},
                            {"role", testCaseTempEntitie.RoleId},
                        };
            var postResult = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(new DefyTestCaseWorkFlowRequest()
            {
                response_mode = "blocking",
                user = _identifyEffectOnCaseArchiveUserName,
                inputs = inputDIC
            });

            if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
            {
                JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                if (outputToken != null)
                {
                    base64Result = outputToken.ToString();
                    string output = SecurityHelper.Base64Decoded(base64Result);
                    caseArchiveAiFlowOutput = JsonConvert.DeserializeObject<CaseArchiveAiFlowOutput>(output);
                }
            }
            return (caseArchiveAiFlowOutput, base64Result);
        }

        /// <summary>
        /// 获取CaseArchive专用的AIWorkFlowEntity
        /// </summary>
        /// <returns></returns>
        private async Task<AIWorkFlowEntity> GetAIWorkFlowEntity(long projectId)
        {
            var result = new AIWorkFlowEntity();
            AIWorkFlowListParam aIWorkFlowListParam = new() { ProjectId = projectId, WorkFlowEnum = WorkFlowEnum.OptimizeCaseArchive };
            //获取
            var workFlowEntityList = await aiWorkFlowBLL.GetList(aIWorkFlowListParam);
            if (workFlowEntityList.Data?.Count > 0)
            {
                result = workFlowEntityList.Data.FirstOrDefault();
            }
            return result;
        }
    }
}
