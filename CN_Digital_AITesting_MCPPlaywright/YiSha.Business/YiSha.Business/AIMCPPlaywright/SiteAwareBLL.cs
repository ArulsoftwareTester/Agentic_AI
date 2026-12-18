using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NLog.LayoutRenderers.Wrappers;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Linq.Expressions;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.SiteAware;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// SiteAware业务相关
    /// </summary>
    public class SiteAwareBLL
    {
        private EnvironmentBLL environmentBLL = new();
        private AgentAccountSecretBLL agentAccountSecretBLL = new();
        private PageCrawlingInformationBLL pageCrawlingInformationBLL = new();
        private ProjectBLL projectBLL = new();
        private AIWorkFlowBLL _aiWorkFlowBLL = new();
        private AgentAccountSecretBLL _agentAccountSecretBLL = new();
        private SiteAwareSyncLogService _siteAwareSyncLogService = new();
        /// <summary>
        /// 使用SiteAware的用户名
        /// </summary>
        public const string _identifyEffectOSiteAwareUserName = "ai_test@centific.com";
        /// <summary>
        /// 用于知识库保存向量库的分隔符
        /// </summary>
        private const string separator = "******";

        /// <summary>
        /// 获取SiteAware更新信息
        /// </summary>
        /// <returns></returns>
        public async Task<List<SiteAwareUpdateOutput>> GetSiteAwareUpdateOutput(string projectId)
        {
            var result = new List<SiteAwareUpdateOutput>();
            //根据project获取所有环境信息
            TData<List<EnvironmentEntity>> environmentEntityData = await environmentBLL.GetList(new EnvironmentListParam() { ProjectId = projectId });
            if (environmentEntityData.Data.Count > 0)
            {
                //查询同步状态
                List<SiteAwareSyncLogEntity> siteAwareSyncLogEntities = await _siteAwareSyncLogService.GetList(new SiteAwareSyncLogListParam() { ProjectId = projectId.ParseToLong() });
                List<EnvironmentEntity> environmentEntity = environmentEntityData.Data;
                //获取SiteWare结果
                TData<List<PageCrawlingInformationEntity>> pageCrawlingInformationEntityData = await pageCrawlingInformationBLL.GetList(new PageCrawlingInformationListParam() { ProjectId = projectId.ParseToLong() });
                result = [.. environmentEntity.Select(s => new SiteAwareUpdateOutput()
                {
                    EnvironmentId = s.Id.Value,
                    EnvironmentName = s.EnvironmentName,
                    ProjectId = s.ProjectId.ToString(),
                    LastUpdateTime = pageCrawlingInformationEntityData.Data.OrderByDescending(o=>o.BaseModifyTime).FirstOrDefault(f=>f.EnvironmentId==s.Id.Value)?.BaseModifyTime,
                    Description = s.Description,
                    HomePageURL = s.HomePageURL,
                    SiteAwareRunStatus=siteAwareSyncLogEntities.OrderByDescending(o=>o.BaseCreateTime).FirstOrDefault(f=>f.EnvironmentId==s.Id)?.SiteAwareRunStatus?? Enum.AIMCPPlaywright.SiteAwareRunStatusEmun.NoStart
                })];
            }
            return result;
        }
        /// <summary>
        /// 调用AI 工作流相关 循环
        /// </summary>
        /// <returns></returns>
        public async Task SiteAwareAiFlowAsync(SiteAwareParam siteAwareParam)
        {
            //环境相关
            TData<EnvironmentEntity> environmentEntityData = await environmentBLL.GetEntity(siteAwareParam.EnvironmentId.ParseToLong());
            EnvironmentEntity environmentEntity = environmentEntityData.Data;
            ProjectEntity projectEntity = (await projectBLL.GetEntity(siteAwareParam.ProjectId.ParseToLong())).Data;
            //根据ProjectId查询到关联的AgentAccountSecre列表
            TData<List<AgentAccountSecretEntity>> agentAccountSecretEntityDatas = await agentAccountSecretBLL.GetList(new AgentAccountSecretListParam() { EnvironmentId = siteAwareParam.EnvironmentId.ParseToLong() });

            // 删除PageCrawlingInformationEntity
            await DeletePageCrawlingInformationEntity(siteAwareParam);
            List<SiteAware_AgentAccount_Level_Param> SiteAware_AgentAccount_Level_Param_List = new List<SiteAware_AgentAccount_Level_Param>();
            foreach (var agentAccountSecretEntity in agentAccountSecretEntityDatas.Data)
            {
                SiteAware_AgentAccount_Level_Param_List.Add(new SiteAware_AgentAccount_Level_Param
                {
                    agentAccountSecretEntity = agentAccountSecretEntity,
                    siteAwareParam = siteAwareParam,
                    environmentEntity = environmentEntity,
                    Key = agentAccountSecretEntity.AccountName,
                    ProjectEntity = projectEntity
                });
            }

            MultiThreadRunner<SiteAware_AgentAccount_Level_Param> multiThreadRunner = new MultiThreadRunner<SiteAware_AgentAccount_Level_Param>(5, SiteAware_AgentAccount_Level, SiteAware_AgentAccount_Level_Param_List);
            await multiThreadRunner.ExecuteAsync();
        }
        public class SiteAware_AgentAccount_Level_Param : MultiTheadBaseKey
        {
            public AgentAccountSecretEntity agentAccountSecretEntity { get; set; }
            public SiteAwareParam siteAwareParam { get; set; }
            public EnvironmentEntity environmentEntity { get; set; }
            public ProjectEntity ProjectEntity { get; set; }
        }
        private async Task<object> SiteAware_AgentAccount_Level(SiteAware_AgentAccount_Level_Param param)
        {
            AgentAccountSecretEntity agentAccountSecretEntity = param.agentAccountSecretEntity;
            SiteAwareParam siteAwareParam = param.siteAwareParam;
            EnvironmentEntity environmentEntity = param.environmentEntity;
            //SiteAware深度限制
            int siteAwareLevelLimit = GlobalContext.TestingCopilotConfig.SiteAwareLevelLimit;
            //保存同步状态
            SiteAwareSyncLogEntity siteAwareSyncLogEntity = new()
            {
                ProjectId = siteAwareParam.ProjectId.ParseToLong(),
                EnvironmentId = siteAwareParam.EnvironmentId.ParseToLong(),
                SiteAwareRunStatus = SiteAwareRunStatusEmun.Inprogress,
                BaseCreateTime = DateTime.Now,
                RoleId = agentAccountSecretEntity.RoleId
            };
            await _siteAwareSyncLogService.SaveForm(siteAwareSyncLogEntity);
            //当SiteAware深度限制已经大于调用的深度，那么就结束了
            while (siteAwareLevelLimit >= siteAwareParam.level)
            {
                string output = await SiteAwareAiFlow(siteAwareParam, environmentEntity, agentAccountSecretEntity, param.ProjectEntity);
                //层次相关
                if (int.TryParse(output, out int outputNum))
                {
                    if (outputNum >= 0)
                    {
                        siteAwareParam.level++;
                    }
                    //返回不正常了就直接结束
                    else
                    {
                        siteAwareParam.level = 0;
                        break;
                    }
                }
                else
                {
                    //更新同步信息
                    siteAwareSyncLogEntity.Description += Environment.NewLine + output;
                }
            }
            //知识库 调用向量库 工作流相关
            int crawledQuantity = await KnowledgeBaseAiFlowVector(siteAwareParam, agentAccountSecretEntity.RoleId);
            //更新同步状态
            siteAwareSyncLogEntity.SiteAwareRunStatus = SiteAwareRunStatusEmun.Completed;
            siteAwareSyncLogEntity.BaseModifyTime = DateTime.Now;
            siteAwareSyncLogEntity.CrawledQuantity = crawledQuantity;
            await _siteAwareSyncLogService.SaveForm(siteAwareSyncLogEntity);
            siteAwareParam.level = 0;
            return new TData<string> { Tag = 1 };
        }
        /// <summary>
        /// 调用AI 工作流相关
        /// </summary>
        /// <returns></returns>
        public async Task<string> SiteAwareAiFlow(SiteAwareParam siteAwareParam, EnvironmentEntity environmentEntity, AgentAccountSecretEntity agentAccountSecretEntity, ProjectEntity projectEntity)
        {
            string output = null;
            if (null != agentAccountSecretEntity && null != environmentEntity)
            {
                //场景名称
                string screenNameStr = ScreenNameEnum.SiteAware.ToString().ToString();

                // 获取SiteAware专用的AIWorkFlowEntity
                AIWorkFlowEntity aIWorkFlowEntity = await GetAIWorkFlowEntity(siteAwareParam.ProjectId.ParseToLong(), WorkFlowEnum.Crawler);
                DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);
                var userCredentials = new
                {
                    url = environmentEntity.TargetServerURL,
                    name = agentAccountSecretEntity.AccountName,
                    password = agentAccountSecretEntity.Secret,
                    extensionSecret = agentAccountSecretEntity.ExtensionSecret
                };

                //请求体构建
                // 优先使用AgentAccountSecretEntity的HomePageURL，如果没有则使用EnvironmentEntity的HomePageURL
                string homePageUrl = !string.IsNullOrEmpty(agentAccountSecretEntity.HomePageURL) ? agentAccountSecretEntity.HomePageURL : environmentEntity.HomePageURL;
                Dictionary<string, string> inputDIC = new()
                        {
                            {"level", siteAwareParam.level.ToString()},
                            {"roleId", agentAccountSecretEntity.RoleId},
                            {"userCredentials", SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(userCredentials))},
                            {"homePageUrl",homePageUrl },
                            {"runGuid",Guid.NewGuid().ToString() },
                            {"projectId",siteAwareParam.ProjectId },
                            {"environmentId",environmentEntity.Id.ToString() },
                            {"screenName",screenNameStr }
                        };
                var postResult = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(new DefyTestCaseWorkFlowRequest()
                {
                    response_mode = "blocking",
                    user = _identifyEffectOSiteAwareUserName,
                    inputs = inputDIC
                });
                LogHelper.Info($"结束SiteAwareAiFlow：req={JsonConvert.SerializeObject(inputDIC)},resp={JsonConvert.SerializeObject(postResult)}");

                if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                {
                    JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                    JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                    if (outputToken != null)
                    {
                        output = outputToken.ToString();
                    }
                    else
                    {
                        output = postResult.ResponseStr;
                    }
                }
                else
                {
                    output = postResult.ResponseStr;
                }
            }
            return output;
        }

        /// <summary>
        /// 知识库 调用向量库 工作流相关
        /// </summary>
        /// <returns></returns>
        public async Task<int> KnowledgeBaseAiFlowVector(SiteAwareParam siteAwareParam, string roleId)
        {
            //知识库数据
            PageCrawlingInformationListParam pageCrawlingInformationListParam = new PageCrawlingInformationListParam() { ProjectId = siteAwareParam.ProjectId.ParseToLong(), EnvironmentId = siteAwareParam.EnvironmentId.ParseToLong(), RoleId = roleId };
            TData<List<PageCrawlingInformationEntity>> pageCrawlingInformationEntityDatas = await pageCrawlingInformationBLL.GetList(pageCrawlingInformationListParam);
            if (pageCrawlingInformationEntityDatas.Data.Count > 0)
            {
                //项目相关
                TData<ProjectEntity> projectEntityData = await projectBLL.GetEntity(siteAwareParam.ProjectId.ParseToLong());
                //环境相关
                TData<EnvironmentEntity> environmentEntityData = await environmentBLL.GetEntity(siteAwareParam.EnvironmentId.ParseToLong());
                EnvironmentEntity environmentEntity = environmentEntityData.Data;
                //转换知识库相关
                List<string> pageCrawlingInformationEntitys = pageCrawlingInformationEntityDatas.Data.Select(s => JsonConvert.SerializeObject(JObject.Parse(s.JsonResult))).ToList();
                string textStr = string.Join(separator, pageCrawlingInformationEntitys);
                //请求体构建
                object requestObject = new
                {
                    name = $"{projectEntityData.Data?.Name}-{environmentEntity.EnvironmentName}-{roleId}.txt",
                    text = textStr,
                    indexing_technique = "high_quality",
                    process_rule = new
                    {
                        mode = "custom",
                        rules = new
                        {
                            pre_processing_rules = new[] { new { id = "remove_extra_spaces", enabled = true } },
                            segmentation = new { separator, max_tokens = 4000 }
                        }
                    }
                };
                // 获取SiteAware专用的AIWorkFlowEntity
                AIWorkFlowEntity aIWorkFlowEntity = await GetAIWorkFlowEntity(siteAwareParam.ProjectId.ParseToLong(), WorkFlowEnum.KnowledgeBase);
                DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);
                //调用AI接口，无超时时间限制
                var postResult = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(requestObject);

                if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("document"))
                {
                    JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                    JToken outputToken = jsonObject.SelectToken("document.data_source_detail_dict.upload_file.name");
                    if (outputToken != null)
                    {
                        string name = outputToken.ToString();
                    }
                }
            }
            return pageCrawlingInformationEntityDatas.Data.Sum(s => JObject.Parse(s.JsonResult)["canGoTo"].Values().Count());
        }
        /// <summary>
        /// 删除PageCrawlingInformationEntity
        /// </summary>
        /// <param name="siteAwareParam"></param>
        /// <returns></returns>
        private async Task DeletePageCrawlingInformationEntity(SiteAwareParam siteAwareParam)
        {
            //查询知识库数据
            PageCrawlingInformationListParam pageCrawlingInformationListParam = new PageCrawlingInformationListParam() { ProjectId = siteAwareParam.ProjectId.ParseToLong(), EnvironmentId = siteAwareParam.EnvironmentId.ParseToLong() };
            TData<List<PageCrawlingInformationEntity>> pageCrawlingInformationEntityDatas = await pageCrawlingInformationBLL.GetList(pageCrawlingInformationListParam);
            List<string> pageCrawlingInformationEntityIds = pageCrawlingInformationEntityDatas.Data.Select(s => s.Id?.ToString()).ToList();
            if (pageCrawlingInformationEntityIds.Count > 0)
            {
                await pageCrawlingInformationBLL.DeleteForm(string.Join(",", pageCrawlingInformationEntityIds));
            }
        }
        /// <summary>
        /// 获取SiteAware专用的AIWorkFlowEntity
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
        /// <summary>
        /// 获取爬虫历史记录总条数
        /// </summary>
        /// <returns></returns>
        public async Task<int> GetGrabHistoryPageListTotal(GrabHistoryListParam grabHistoryListParam)
        {
            SiteAwareSyncLogListParam siteAwareSyncLogListParam = new()
            {
                ProjectId = grabHistoryListParam.ProjectId.ParseToLong(),
                EnvironmentId = grabHistoryListParam.EnvironmentId.ParseToLong()
            };
            int total = await _siteAwareSyncLogService.GetTotal(siteAwareSyncLogListParam);
            return total;
        }
        /// <summary>
        /// 获取爬虫历史记录
        /// </summary>
        /// <returns></returns>
        public async Task<List<GrabHistoryPageListOutPut>> GetGrabHistoryPageList(GrabHistoryListParam grabHistoryListParam)
        {
            SiteAwareSyncLogListParam siteAwareSyncLogListParam = new()
            {
                ProjectId = grabHistoryListParam.ProjectId.ParseToLong(),
                EnvironmentId = grabHistoryListParam.EnvironmentId.ParseToLong(),
                SiteAwareRunStatus = grabHistoryListParam.SiteAwareRunStatus
            };
            List<SiteAwareSyncLogEntity> siteAwareSyncLogEntities = await _siteAwareSyncLogService.GetPageList(siteAwareSyncLogListParam, (Pagination)grabHistoryListParam);

            //根据project获取所有环境信息
            TData<List<EnvironmentEntity>> environmentEntityData = await environmentBLL.GetList(new EnvironmentListParam() { ProjectId = grabHistoryListParam.ProjectId });
            //根据ProjectId查询到关联的AgentAccountSecre列表
            TData<List<AgentAccountSecretEntity>> agentAccountSecretEntityDatas = await agentAccountSecretBLL.GetList(new AgentAccountSecretListParam() { EnvironmentId = grabHistoryListParam.EnvironmentId.ParseToLong() });

            List<GrabHistoryPageListOutPut> grabHistoryPageListOutPuts = [.. siteAwareSyncLogEntities.Select(s =>
            new GrabHistoryPageListOutPut()
            {
                EnvironmentName=environmentEntityData.Data.FirstOrDefault(f=>f.Id==s.EnvironmentId)?.EnvironmentName,
                Account=agentAccountSecretEntityDatas.Data.FirstOrDefault(f=>f.RoleId==s.RoleId)?.RoleId,
                CrawledQuantity = s.CrawledQuantity,
                BaseCreateTime=s.BaseCreateTime,
                SiteAwareRunStatus=s.SiteAwareRunStatus
            })];
            return grabHistoryPageListOutPuts;
        }
    }
}
