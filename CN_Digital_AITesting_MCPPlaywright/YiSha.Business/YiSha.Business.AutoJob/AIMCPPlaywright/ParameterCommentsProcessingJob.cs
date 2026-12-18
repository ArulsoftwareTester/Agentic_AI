using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// Group中Parameter调用AI工作流Job相关
    /// </summary>
    public class ParameterCommentsProcessingJob : IJobTask
    {
        private TestCaseRunHistoryEntityBLL testCaseRunHistoryBLL = new();
        private TestGroupRunHistoryBLL testGroupRunHistoryBLL = new();
        private TestGroupCaseMappingBLL testGroupCaseMappingBLL = new();
        private AIWorkFlowBLL _aiWorkFlowBLL = new();
        private ProjectBLL projectBLL = new();
        private TestCaseCurrentRunningBLL testCaseCurrentRunningBLL = new();
        private DebugInfoBLL _debugBll = new DebugInfoBLL();
        /// <summary>
        /// 使用ParameterCommentsProcessing的用户名
        /// </summary>
        public const string _identifyEffectUserName = "ai_test@centific.com";
        public async Task<TData> Start()
        {
            TData result = new() { Tag = 1 };
            //执行ParameterCommentsProcessing流程
            await Run();
            return result;
        }

        /// <summary>
        /// 执行ParameterCommentsProcessing流程
        /// 查询	TestGroupRunHistoryEntity.RunStatus=0	通过查询	TestGroupRunHistoryEntity.TestGroupId关联TestGroupCaseMappingEntity.Id,查询到		TestGroupCaseMappingEntity.TestCaseId，关联到	TestCaseRunHistoryEntity.Id
        /// </summary>
        /// <returns></returns>
        public async Task Run()
        {
            //查询	TestGroupRunHistoryEntity.RunStatus=0
            TestGroupRunHistoryListParam testGroupRunHistoryListParam = new() { RunStatus = TestCaseRunStatus.NoRun };
            TData<List<TestGroupRunHistoryEntity>> testGroupRunHistoryEntityData = await testGroupRunHistoryBLL.GetList(testGroupRunHistoryListParam);
            if (testGroupRunHistoryEntityData.Data.Count > 0)
            {
                foreach (var testGroupRunHistoryEntity in testGroupRunHistoryEntityData.Data.AsParallel())
                {
                    //获取项目信息
                    ProjectEntity project = (await projectBLL.GetEntity(testGroupRunHistoryEntity.ProjectId)).Data;

                    //等待获取到可用的容器数量
                    int containerCount = await WaitUsableContainerCount(project);
                    //更新testGroupRunHistoryEntity状态
                    testGroupRunHistoryEntity.RunStatus = TestCaseRunStatus.Running;
                    await testGroupRunHistoryBLL.SaveForm(testGroupRunHistoryEntity);

                    //通过查询	TestGroupRunHistoryEntity.TestGroupId关联TestGroupCaseMappingEntity.Id
                    TestGroupCaseMappingListParam testGroupCaseMappingListParam = new() { TestGroupId = testGroupRunHistoryEntity.TestGroupId };
                    TData<List<TestGroupCaseMappingEntity>> testGroupCaseMappingEntityData = await testGroupCaseMappingBLL.GetList(testGroupCaseMappingListParam);
                    if (testGroupCaseMappingEntityData.Data.Count > 0)
                    {
                        //按照SortOrder顺序执行
                        List<TestGroupCaseMappingEntity> testGroupCaseMappingEntitys = [.. testGroupCaseMappingEntityData.Data.OrderBy(o => o.SortOrder)];

                        //查询到		TestGroupCaseMappingEntity.TestCaseId，关联到	TestCaseRunHistoryEntity.Id
                        TestCaseRunHistoryParam testCaseRunHistoryParam = new() { EnvironmentId = testGroupRunHistoryEntity.EnvironmentId, TestCaseIdList = [.. testGroupCaseMappingEntitys.Select(s => s.TestcaseId)] };
                        TData<List<TestCaseRunHistoryEntity>> testCaseRunHistoryEntityData = await testCaseRunHistoryBLL.GetList(testCaseRunHistoryParam);
                        //ParameterCommentsProcessing更新Parameter信息
                        List<ParameterCommentsProcessingResult> parameterCommentsProcessingResults = await ToAiFlow(testGroupRunHistoryEntity.ProjectId.ToString(), testCaseRunHistoryEntityData.Data);
                        //parameterCommentsProcessingResults按testcaseId分组
                        Dictionary<string, List<ParameterCommentsProcessingResult>> parameterCommentsProcessingResultDics = parameterCommentsProcessingResults.GroupBy(g => g.testcaseId).ToDictionary(k => k.Key, v => v.ToList());
                        for (int i = 0; i < testGroupCaseMappingEntitys.Count; i++)
                        {
                            //根据TestGroupCaseMappingEntity.TestCaseId，关联到	TestCaseRunHistoryEntity
                            TestCaseRunHistoryEntity testCaseRunHistoryEntity = testCaseRunHistoryEntityData.Data.FirstOrDefault(w => w.TestCaseId == testGroupCaseMappingEntitys[i].TestcaseId);
                            //不是首条的话,需要等待上一条是否完成
                            if (i > 0)
                            {
                                //上一条的TestCaseRunHistoryEntity ID
                                TestCaseRunHistoryEntity lastTestCaseRunHistoryEntity = testCaseRunHistoryEntityData.Data.FirstOrDefault(w => w.TestCaseId == testGroupCaseMappingEntitys[i - 1].TestcaseId);
                                //等待上一条的TestCaseRunHistoryEntity的RunStatus变化后返回最新TestCaseRunHistoryEntity
                                await WaitForTestCaseRunHistoryEntityRunStatus(lastTestCaseRunHistoryEntity.Id.Value, TestCaseRunStatus.Finished);
                                //等待获取到可用的容器
                                await WaitUsableContainerCount(project);
                                //将结果更新到数据库,更新RunStatus=1，RunResult=0
                                await PutParameterSaveTestCaseRunHistoryEntity(testCaseRunHistoryEntity, parameterCommentsProcessingResultDics);
                            }
                            else
                            {
                                //等待获取到可用的容器
                                await WaitUsableContainerCount(project);
                                //将结果更新到数据库,更新RunStatus=1，RunResult=0
                                await PutParameterSaveTestCaseRunHistoryEntity(testCaseRunHistoryEntity, parameterCommentsProcessingResultDics);
                            }
                        }

                        //最后一条的TestCaseRunHistoryEntity ID
                        TestCaseRunHistoryEntity lastTestOneCaseRunHistoryEntity = testCaseRunHistoryEntityData.Data.FirstOrDefault(w => w.TestCaseId == testGroupCaseMappingEntitys[testGroupCaseMappingEntitys.Count - 1].TestcaseId);
                        //等待最后一条的TestCaseRunHistoryEntity的RunStatus变化后返回最新TestCaseRunHistoryEntity
                        await WaitForTestCaseRunHistoryEntityRunStatus(lastTestOneCaseRunHistoryEntity.Id.Value, TestCaseRunStatus.Finished);
                    }

                    //更新testGroupRunHistoryEntity状态
                    testGroupRunHistoryEntity.RunStatus = TestCaseRunStatus.Finished;
                    await testGroupRunHistoryBLL.SaveForm(testGroupRunHistoryEntity);
                }
            }
        }
        /// <summary>
        /// 等待获取到可用的容器数量
        /// </summary>
        /// <returns></returns>
        private async Task<int> WaitUsableContainerCount(ProjectEntity project)
        {
            var maxWaitTime = TimeSpan.FromMinutes(30);
            var startTime = DateTime.Now;

            var initialRunning = await testCaseCurrentRunningBLL.GetList(new TestCaseCurrentRunningListParam() { ScreenName = ScreenNameEnum.Single, ProjectId = project.Id.Value });
            int containerLimit = GetScreenContainerCount(project, ScreenNameEnum.Single);
            int currentRunning = initialRunning.Data?.Count ?? 0;

            await _debugBll.SaveDebugInfoAsync(0, new List<DebugInfoEntry> {
                DebugInfoCollector.ContainerLifecycle(
                    $"Container wait start: projectId={project?.Id}, containerLimit={containerLimit}, currentRunning={currentRunning}",
                    detail: $"Waiting for container slot to become available"
                )
            });

            while (true)
            {
                if (DateTime.Now - startTime > maxWaitTime)
                {
                    await _debugBll.SaveDebugInfoAsync(0, new List<DebugInfoEntry> {
                        DebugInfoCollector.ContainerLifecycle(
                            $"Container wait TIMEOUT after 30 minutes: projectId={project?.Id}, containerLimit={containerLimit}",
                            detail: $"No container slot became available in 30 minutes. All {containerLimit} slots occupied.",
                            suggestion: "Check for zombie test cases stuck in Running state. Consider increasing container count for the project."
                        )
                    });
                    LogHelper.Error($"[WaitUsableContainerCount] Timeout after 30 minutes waiting for container availability. ProjectId={project.Id}");
                    return 0;
                }

                var RunningCount = await testCaseCurrentRunningBLL.GetList(new TestCaseCurrentRunningListParam() { ScreenName = ScreenNameEnum.Single, ProjectId = project.Id.Value });
                int limitedNum = GetScreenContainerCount(project, ScreenNameEnum.Single);
                if (RunningCount.Data.Count < limitedNum)
                {
                    return limitedNum - RunningCount.Data.Count;
                }
                await Task.Delay(10000);
            }
        }
        /// <summary>
        /// 根据项目场景获取容器数量
        /// </summary>
        /// <param name="project"></param>
        /// <param name="screenName"></param>
        /// <returns></returns>
        private int GetScreenContainerCount(ProjectEntity project, ScreenNameEnum screenName)
        {
            if (screenName == ScreenNameEnum.Single)
            {
                return PostTestCaseToAIAgentJob.DefaultSigleRunCount;
            }
            else if (screenName == ScreenNameEnum.Batch)
            {
                return PostTestCaseToAIAgentJob.DefaultBatchRunCount;
            }
            return 0;
        }
        /// <summary>
        /// 等待TestCaseRunHistoryEntity的RunStatus变化后返回最新TestCaseRunHistoryEntity
        /// </summary>
        /// <param name="testCaseRunHistoryEntity"></param>
        /// <param name="testCaseRunStatus"></param>
        /// <returns></returns>
        public async Task<TestCaseRunHistoryEntity> WaitForTestCaseRunHistoryEntityRunStatus(long testCaseRunHistoryEntityId, TestCaseRunStatus testCaseRunStatus)
        {
            var maxWaitTime = TimeSpan.FromMinutes(30);
            var startTime = DateTime.Now;

            TestCaseRunHistoryEntity testCaseRunHistory = null;
            while (true)
            {
                if (DateTime.Now - startTime > maxWaitTime)
                {
                    LogHelper.Error($"[WaitForTestCaseRunHistoryEntityRunStatus] Timeout after 30 minutes waiting for run status change. TestCaseRunHistoryEntityId={testCaseRunHistoryEntityId}");
                    return null;
                }

                testCaseRunHistory = (await testCaseRunHistoryBLL.GetEntity(testCaseRunHistoryEntityId)).Data;
                if (testCaseRunHistory.RunStatus == testCaseRunStatus)
                {
                    break;
                }
                await Task.Delay(5000);
            }
            return testCaseRunHistory;
        }
        /// <summary>
        /// ParameterCommentsProcessing更新Parameter信息
        /// </summary>
        /// <returns></returns>
        public async Task<List<ParameterCommentsProcessingResult>> ToAiFlow(string projectId, List<TestCaseRunHistoryEntity> testCaseRunHistoryEntities)
        {
            List<ParameterCommentsProcessingResult> parameterCommentsProcessingResults = [];
            //获取需要调用的ParameterCommentsProcessingReuqest
            List<ParameterCommentsProcessingResult> parameterCommentsProcessingRequests = await GetParameterCommentsProcessingReuqest(testCaseRunHistoryEntities);
            if (parameterCommentsProcessingRequests.Count > 0)
            {
                // 获取ParameterCommentsProcessing专用的AIWorkFlowEntity
                AIWorkFlowEntity aIWorkFlowEntity = await GetAIWorkFlowEntity(projectId.ParseToLong(), WorkFlowEnum.ParameterCommentsProcessing);
                DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);

                //请求体构建
                Dictionary<string, string> inputDIC = new()
                        {
                            {"parameterComments", JsonConvert.SerializeObject(parameterCommentsProcessingRequests)}
                        };
                var postResult = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(new DefyTestCaseWorkFlowRequest()
                {
                    response_mode = "blocking",
                    user = _identifyEffectUserName,
                    inputs = inputDIC
                });

                if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                {
                    JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                    JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                    if (outputToken != null)
                    {
                        string output = outputToken.ToString();
                        parameterCommentsProcessingResults = JsonConvert.DeserializeObject<List<ParameterCommentsProcessingResult>>(output);
                    }
                }
            }
            return parameterCommentsProcessingResults;
        }
        /// <summary>
        /// 获取需要调用的ParameterCommentsProcessingReuqest
        /// </summary>
        /// <param name="testCaseRunHistoryEntities"></param>
        /// <returns></returns>
        public async Task<List<ParameterCommentsProcessingResult>> GetParameterCommentsProcessingReuqest(List<TestCaseRunHistoryEntity> testCaseRunHistoryEntities)
        {
            List<ParameterCommentsProcessingResult> parameterCommentsProcessingResults = [];
            foreach (var testCaseRunHistoryEntitie in testCaseRunHistoryEntities)
            {
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                if (!string.IsNullOrWhiteSpace(testCaseRunHistoryEntitie.TestStepComplete))
                {
                    string testStepCompleteJsonStr = SecurityHelper.Base64Decoded(testCaseRunHistoryEntitie.TestStepComplete);
#pragma warning restore CS0618
                    JObject testStepCompleteJobject = JObject.Parse(testStepCompleteJsonStr);
                    IEnumerable<JToken> setps = testStepCompleteJobject["steps"];
                    foreach (var setp in setps)
                    {
                        string parameter = setp.Value<string>("parameter");
                        if (!string.IsNullOrWhiteSpace(parameter))
                        {
                            ParameterCommentsProcessingResult parameterCommentsProcessingResult = new()
                            {
                                parameter = parameter,
                                step_no = setp.Value<int>("step_no"),
                                testcaseId = testCaseRunHistoryEntitie.TestCaseId.ToString()
                            };
                            parameterCommentsProcessingResults.Add(parameterCommentsProcessingResult);
                        }
                    }
                }
            }
            return parameterCommentsProcessingResults;
        }
        /// <summary>
        /// 将结果更新到数据库,更新RunStatus=1，RunResult=0
        /// </summary>
        /// <param name="testCaseRunHistoryEntities"></param>
        /// <returns></returns>
        public async Task PutParameterSaveTestCaseRunHistoryEntity(TestCaseRunHistoryEntity testCaseRunHistoryEntitie, Dictionary<string, List<ParameterCommentsProcessingResult>> parameterCommentsProcessingResultDics)
        {
            string testCaseId = testCaseRunHistoryEntitie.TestCaseId.ToString();
            if (parameterCommentsProcessingResultDics.TryGetValue(testCaseId, out List<ParameterCommentsProcessingResult> value))
            {
                testCaseRunHistoryEntitie.TestStepCompleteParameter = JsonConvert.SerializeObject(value);
            }
            testCaseRunHistoryEntitie.RunStatus = TestCaseRunStatus.NoStart;
            testCaseRunHistoryEntitie.RunResult = TestCaseRunResult.NotRun;
            await testCaseRunHistoryBLL.SaveForm(testCaseRunHistoryEntitie);
        }
        /// <summary>
        /// 获取ParameterCommentsProcessing专用的AIWorkFlowEntity
        /// </summary>
        /// <returns></returns>
        private async Task<AIWorkFlowEntity> GetAIWorkFlowEntity(long projectId, WorkFlowEnum workFlowEnum)
        {
            var result = new AIWorkFlowEntity();
            AIWorkFlowListParam aIWorkFlowListParam = new() { ProjectId = projectId, WorkFlowEnum = workFlowEnum };
            //获取
            var workFlowEntityList = await _aiWorkFlowBLL.GetList(aIWorkFlowListParam);
            if (workFlowEntityList.Data?.Count > 0)
            {
                result = workFlowEntityList.Data.FirstOrDefault();
            }
            return result;
        }
    }
}
