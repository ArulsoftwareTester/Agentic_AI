using Microsoft.AspNetCore.Mvc;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.BatchRun;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.Library;
using YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-08 14:23
    /// 描 述：业务类
    /// </summary>
    public class TestCaseBLL
    {
        private TestCaseService testCaseService = new TestCaseService();
        private FileUploadBLL fileUploadBLL = new();
        private TestCasePreProcessBLL testCasePreProcessBLL = new();
        private AIWorkFlowBLL _aiWorkFlowBLL = new();
        private TestCaseRunHistoryEntityService testCaseRunHistoryEntityService = new();
        private SuiteBLL suiteBLL = new();
        /// <summary>
        /// 使用上传PRD文件的鉴权key的name
        /// </summary>
        public const string _GenerateTestCaseFromPRDFileName = "OneForma_GenerateTestCaseFromPRDFile";
        /// <summary>
        /// 使用上传PRD文件的用户名
        /// </summary>
        public const string _GenerateTestCaseFromPRDUserName = "ai_test@centific.com";

        /// <summary>
        /// 查询测试用例及运行历史
        /// </summary>
        public async Task<List<TestCaseDetailModel>> GetTestCaseWithRunHistoryByIds(
            List<long> testCaseIds,
            long environmentId,
            string sortField = "TestCaseId",
            string sortType = "desc")
        {
            return await testCaseService.GetTestCaseWithRunHistoryByIds(testCaseIds, environmentId, sortField, sortType);
        }

        /// <summary>
        /// 根据模块查询测试用例及运行历史
        /// </summary>
        public async Task<List<TestCaseDetailModel>> GetTestCaseWithRunHistoryByModules(
            List<string> modules,
            long environmentId,
            string sortField = "TestCaseId",
            string sortType = "desc")
        {
            return await testCaseService.GetTestCaseWithRunHistoryByModules(modules, environmentId, sortField, sortType);
        }

        /// <summary>
        /// 根据批次ID获取模块执行状态统计
        /// </summary>
        public async Task<List<ModuleStatisticsModel>> GetModuleExecutionStatusByBatchRunId(
            long batchRunId,
            long environmentId)
        {
            return await testCaseService.GetModuleExecutionStatusByBatchRunId(batchRunId, environmentId);
        }

        /// <summary>
        /// 获取失败用例ProblemCategory TOP10统计
        /// </summary>
        public async Task<List<ProblemsResultStatisticsModel>> GetProblemsResultTopTenStatistics(
            long batchRunId,
            long environmentId)
        {
            return await testCaseService.GetProblemsResultTopTenStatistics(batchRunId, environmentId);
        }

        /// <summary>
        /// 获取模块测试用例统计数据
        /// </summary>
        public async Task<List<ModuleTestCaseStatisticsModel>> GetModuleTestCaseStatistics(
            long? batchRunId,
            long environmentId,
            long? projectId)
        {
            return await testCaseService.GetModuleTestCaseStatistics(batchRunId, environmentId, projectId);
        }

        /// <summary>
        /// 批量获取批次运行统计数据
        /// </summary>
        public async Task<List<BatchRunStatisticsModel>> GetBatchRunStatisticsList(
            List<BatchRunEntity> batchRunList,
            List<BatchRunRelationShipEntity> allRelationList,
            List<TestCaseEntity> allTestCaseList,
            List<TestCaseRunHistoryEntity> allHistoryList)
        {
            return await testCaseService.GetBatchRunStatisticsList(batchRunList, allRelationList, allTestCaseList, allHistoryList);
        }

        public async Task<List<BatchRunStatisticsModel>> GetBatchRunStatisticsList(BatchRunListParam param)
        {
            return await testCaseService.GetBatchRunStatisticsList(param);
        }

        public async Task<List<BatchRunModuleModel>> GetGetBatchRunSuitModelByRunBatchIds(
          long BatchRunid)
        {
            return await testCaseService.GetBatchRunSuitModel(BatchRunid);
        }

        public TestCaseEntity TestCaseEntity { get; }
        #region Sql 
        public async Task<TData> MarkAsMonitor(string TestCaseIds)
        {
            return await testCaseService.MarkAsMonitor(TestCaseIds);
        }

        public async Task<BatchRunReportModel> GetBatchRunReportDetail(long batchRunId)
        {
            return await testCaseService.GetBatchRunReportDetail(batchRunId);
        }

        public async Task<TData<List<string>>> GetDistinctModules(string projectId)
        {
            TData<List<string>> obj = new TData<List<string>>();
            obj.Data = await testCaseService.GetDistinctModules(projectId);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 获取所有测试用例的 RoleId 列表（去重并按字母顺序排列）。
        /// </summary>
        public async Task<TData<List<string>>> GetDistinctRoles(string projectId)
        {
            TData<List<string>> obj = new TData<List<string>>();
            obj.Data = await testCaseService.GetDistinctRoles(projectId);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 获取项目总用例数
        /// </summary>
        /// <param name="projectId">项目ID</param>
        /// <returns>项目总用例数</returns>
        public async Task<int> GetProjectTestCaseCount(long projectId)
        {
            return await testCaseService.GetProjectTestCaseCount(projectId);
        }
        #endregion
        #region 获取数据
        public async Task<TData<TestCaseSummaryEntity>> GetSuitTestCaseSummaryData(long SuitId, string TestCaseIds, long? environmentId = null)
        {
            TData<TestCaseSummaryEntity> obj = new TData<TestCaseSummaryEntity>();
            obj.Data = await testCaseService.GetSuitTestCaseSummaryData(TestCaseIds, environmentId);
            obj.Tag = 1;
            return obj;
        }

        public async Task<Dictionary<long, TestCaseSummaryEntity>> GetSuitTestCaseSummaryDataBatch(
            Dictionary<long, List<long>> suiteTestCaseMappings, long? environmentId = null)
        {
            var result = new Dictionary<long, TestCaseSummaryEntity>();

            var allTestCaseIds = suiteTestCaseMappings.Values
                .SelectMany(ids => ids)
                .Distinct()
                .ToList();

            if (!allTestCaseIds.Any())
            {
                foreach (var suiteId in suiteTestCaseMappings.Keys)
                {
                    result[suiteId] = new TestCaseSummaryEntity
                    {
                        Count = 0, Pass = 0, Fail = 0,
                        Running = 0, NoStartCount = 0, NoRunCount = 0, CancelledCount = 0
                    };
                }
                return result;
            }

            // P-Fix-SuiteDetailStatusSync (2026-07-30): Query per-suite with SuiteId filter
            // so Suite list picks the same run as Detail page (which filters by SuiteId).
            // Previously queried all test cases without SuiteId filter, causing mismatch when
            // a case runs in multiple suites: Suite list showed the latest run across ALL
            // suites, while Detail showed the latest run in the SPECIFIC suite.
            foreach (var (suiteId, testCaseIds) in suiteTestCaseMappings)
            {
                if (!testCaseIds.Any())
                {
                    result[suiteId] = new TestCaseSummaryEntity
                    {
                        Count = 0, Pass = 0, Fail = 0,
                        Running = 0, NoStartCount = 0, NoRunCount = 0, CancelledCount = 0
                    };
                    continue;
                }

                // Pass suiteId to filter runs by this specific suite
                var displayStatuses = await testCaseRunHistoryEntityService.GetDisplayStatusSummaryBatch(
                    testCaseIds, environmentId, suiteId);

                var matchedStatuses = testCaseIds
                    .Where(id => displayStatuses.ContainsKey(id))
                    .Select(id => displayStatuses[id])
                    .ToList();

                var summary = new TestCaseSummaryEntity
                {
                    Count = matchedStatuses.Count,
                    Pass = matchedStatuses.Count(s => s.RunResult == (int)TestCaseRunResult.Success),
                    Fail = matchedStatuses.Count(s => s.RunResult == (int)TestCaseRunResult.Failure),
                    Running = matchedStatuses.Count(s => s.RunStatus == (int)TestCaseRunStatus.Running),
                    NoStartCount = matchedStatuses.Count(s => s.RunStatus == (int)TestCaseRunStatus.NoStart),
                    NoRunCount = matchedStatuses.Count(s => s.RunStatus == (int)TestCaseRunStatus.NoRun && s.RunResult == (int)TestCaseRunResult.NotRun),
                    CancelledCount = matchedStatuses.Count(s => s.RunResult == (int)TestCaseRunResult.Cancelled)
                };

                result[suiteId] = summary;
            }

            return result;
        }
        public async Task<TData<TestCaseSummaryEntity>> GetLibraryTestCaseSummaryData(long LibraryId)
        {
            TData<TestCaseSummaryEntity> obj = new TData<TestCaseSummaryEntity>();
            obj.Data = await testCaseService.GetLibraryTestCaseSummaryData(LibraryId);
            obj.Tag = 1;
            return obj;
        }
        public async Task<List<LibraryTestCaseSummaryEntity>> GetLibraryTestCaseSummaryDataBatch(List<long> libraryIds)
        {
            return await testCaseService.GetLibraryTestCaseSummaryDataBatch(libraryIds);
        }
        public async Task<TData<TestCaseEntity>> GetNeedToRunTestCase()
        {
            TData<TestCaseEntity> obj = new TData<TestCaseEntity>();
            obj.Data = await testCaseService.GetNeedToRunTestCase();
            obj.Tag = 1;
            return obj;
        }
        public async Task<TData<List<TestCaseEntity>>> GetList(TestCaseListParam param)
        {
            TData<List<TestCaseEntity>> obj = new TData<List<TestCaseEntity>>();
            obj.Data = await testCaseService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestCaseEntity>>> GetPageList(TestCaseListParam param, Pagination pagination)
        {
            TData<List<TestCaseEntity>> obj = new()
            {
                Data = await testCaseService.GetPageList(param, pagination),
                Total = pagination.TotalCount,
                Tag = 1
            };
            return obj;
        }
        /// <summary>
        /// （Suit页面）获取testcase 列表,增加环境Id入参
        /// </summary>
        /// <param name="param"></param>
        /// <param name="pagination"></param>
        /// <returns></returns>
        public async Task<TData<List<TestCaseModel>>> GetSuiteTestCasePageList(TestCaseListParam param, Pagination pagination)
        {
            var resolvedIds = await ResolveSuiteTestCaseIds(param);
            if (resolvedIds.Tag == 0)
            {
                return new TData<List<TestCaseModel>>() { Tag = 0, Message = resolvedIds.Message };
            }

            TData<List<TestCaseModel>> obj = new();
            obj.Data = await testCaseService.GetSuiteTestCasePageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<string>>> ResolveSuiteTestCaseIds(TestCaseListParam param)
        {
            TData<List<string>> obj = new() { Tag = 1 };

            if (!string.IsNullOrEmpty(param.SuiteId))
            {
                var suitEntity = await suiteBLL.GetEntity(param.SuiteId.ParseToLong());
                if (suitEntity.Data == null)
                {
                    return new TData<List<string>>() { Tag = 0, Message = "无效的套件ID" };
                }
                var suitTestCaseList = suitEntity.Data.TestCaseIds.Split(",", StringSplitOptions.RemoveEmptyEntries).ToList();
                if (param.TestCaseIds != null && param.TestCaseIds.Count != 0)
                {
                    param.TestCaseIds.AddRange(suitTestCaseList);
                    param.TestCaseIds = [.. param.TestCaseIds.Distinct()];
                }
                else
                {
                    param.TestCaseIds = suitTestCaseList;
                }
            }

            if (param.MapType != null && (param.MapType.Trim() == "0" || param.MapType.Trim() == "2"))
            {
                BreakingChangeAndTestCaseMappingBLL breakingChangeAndTestCaseMappingBLL = new();
                var bkmList = await breakingChangeAndTestCaseMappingBLL.GetList(new BreakingChangeAndTestCaseMappingListParam
                {
                    Type = param.MapType.Trim(),
                    TestCaseIdList = param.TestCaseIds,
                });
                var bkmTestCaseIds = bkmList.Data.Select(s => s.TestCaseID.ToString()).Distinct().ToList();
                if (param.TestCaseIds != null && param.TestCaseIds.Count != 0)
                {
                    param.TestCaseIds = param.TestCaseIds.Intersect(bkmTestCaseIds).ToList();
                }
            }

            return obj;
        }

        public virtual async Task<TData<TestCaseEntity>> GetEntity(long id)
        {
            TData<TestCaseEntity> obj = new TData<TestCaseEntity>();
            obj.Data = await testCaseService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TestCaseEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }
        public async Task<TData<string>> SaveForm(List<TestCaseEntity> entityList)
        {
            TData<string> obj = new TData<string>();
            await testCaseService.SaveForm(entityList);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// Direct SQL UPDATE of TestStepComplete field (bypasses SaveForm optimistic-lock).
        /// Spec: Task 1.2 — used by UpdateTestStepComplete endpoint when harness standardize
        /// persists TSC immediately after IntentHints.
        /// </summary>
        public async Task<TData<int>> UpdateTestStepCompleteFieldAsync(long caseId, string testStepCompleteJson)
        {
            TData<int> obj = new TData<int>();
            // Harness may post a skeleton TSC rebuilt from IntentHints (no DB access
            // to the original), which carries no "platform" key; keep the existing one
            // or App cases get routed to Playwright on the next run.
            var existing = await testCaseService.GetEntity(caseId);
            testStepCompleteJson = TestPlatformHelper.PreservePlatformOnOverwrite(
                existing?.TestStepComplete, testStepCompleteJson);
            int rows = await testCaseService.UpdateTestStepCompleteFieldAsync(caseId, testStepCompleteJson);
            obj.Data = rows;
            obj.Tag = rows > 0 ? 1 : 0;
            obj.Message = rows > 0 ? "OK" : $"TestCaseEntity not found or deleted: id={caseId}";
            return obj;
        }

        /// <summary>
        /// Direct SQL UPDATE of AccountId field (bypasses SaveForm optimistic-lock).
        /// P-Enhance-AutoSelectAdmin (2026-08-21): used by OrchestratorEngine to persist
        /// the auto-selected admin account to TestCaseEntity.AccountId, so subsequent
        /// runs use priority-2 (direct lookup) instead of re-running selection logic.
        /// </summary>
        public async Task<TData<int>> UpdateAccountIdFieldAsync(long caseId, long? accountId)
        {
            TData<int> obj = new TData<int>();
            int rows = await testCaseService.UpdateAccountIdFieldAsync(caseId, accountId);
            obj.Data = rows;
            obj.Tag = rows > 0 ? 1 : 0;
            obj.Message = rows > 0 ? "OK" : $"TestCaseEntity not found or deleted: id={caseId}";
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        /// <summary>
        /// 增加或更新相关TestCaseRunHistoryEntity
        /// </summary>
        /// <param name="entity"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        public async Task<TData<string>> SaveOrUpdateFormTestCaseRunHistoryEntity(TestCaseEntity entity, string environmentId)
        {
            //查询TestCaseRunHistoryEntity参数请求
            TestCaseRunHistoryParam testCaseRunHistoryParam = new()
            {
                TestCaseId = entity.Id
            };
            List<TestCaseRunHistoryEntity> testCaseRunHistoryEntities = await testCaseRunHistoryEntityService.GetList(testCaseRunHistoryParam);
            //没有的话则插入
            if (testCaseRunHistoryEntities.Count == 0)
            {
                // 将TestCaseEntity转换成TestCaseRunHistoryEntity
                TestCaseRunHistoryEntity testCaseRunHistoryEntity = MapToTestCaseRunHistoryEntity(entity, environmentId);
                await testCaseRunHistoryEntityService.SaveForm(testCaseRunHistoryEntity);
            }
            //有的话更新环境ID
            else
            {
                testCaseRunHistoryEntities.ForEach(f => f.EnvironmentId = environmentId.ParseToLong());
                await testCaseRunHistoryEntityService.SaveForm(testCaseRunHistoryEntities);
            }
            TData<string> obj = new()
            {
                Data = entity.Id.ParseToString(),
                Tag = 1
            };
            return obj;
        }
        /// <summary>
        /// （首页）通过文件PRD上传TestCase
        /// </summary>
        /// <param name="file"></param>
        /// <returns></returns>
        public async Task<TData<List<object>>> UploadTestCaseByPRD(TData<string> UploadFileobj, string testPhase, [FromQuery] string projectId)
        {
            TData<List<object>> result = new();

            //保存记录到数据库
            var saveFileObj = await fileUploadBLL.SaveForm(new FileUploadEntity() { OriginalFileName = UploadFileobj.Message, FilePath = UploadFileobj.Data });

            // 获取上传PRD专用的AIWorkFlowEntity
            AIWorkFlowEntity aIWorkFlowEntity = await GetAIWorkFlowEntity(projectId.ParseToLong(), WorkFlowEnum.GenerateTestCaseFromPRDFile);

            //上传文件到dify
            DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);
            //PRD文件上传请求,返回文件ID
            string uploadFileId = await difyWorkFlowHelper.DifyUploadFileReturnUploadFileId(new DifyUploadFileRequest()
            {
                User = _GenerateTestCaseFromPRDUserName,
                FilePath = UploadFileobj.Data
            });

            //上传文件成功
            if (!string.IsNullOrWhiteSpace(uploadFileId))
            {
                //调用AI接口，无超时时间限制
                (string Status, string ResponseStr) callWorkFlowResp = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(new
                {
                    user = _GenerateTestCaseFromPRDUserName,
                    response_mode = "blocking",
                    inputs = new
                    {
                        prdfile = new
                        {
                            transfer_method = "local_file",
                            upload_file_id = uploadFileId,
                            type = "document"
                        },
                        testphase = testPhase,
                        projectId = projectId
                    }
                });
                //返回成功则解析相关内容
                if (callWorkFlowResp.Status.ToLower() == "ok")
                {
                    //解析AI返回的结果
                    JObject jsonObject = JObject.Parse(callWorkFlowResp.ResponseStr);
                    //拿到结果
                    string output = jsonObject.SelectToken("data.outputs.output").ToString();
                    if (!string.IsNullOrWhiteSpace(output))
                    {
                        //进行Base64解密
                        string outputStr = SecurityHelper.Base64Decoded(output);
                        //TestCases实体
                        string testCasesStr = JObject.Parse(outputStr).GetValue("TestCases").ToString();
                        result.Data = JsonConvert.DeserializeObject<List<object>>(testCasesStr);
                        result.Total = result.Data.Count;
                        result.Tag = 1;
                    }
                }
            }
            else
            {
                result.Tag = 0;
                result.Message = "未读到任何数据！";
            }
            return result;
        }
        #endregion

        public async Task UpdateIsLockQuery(long testCaseId, bool isLockQuery)
        {
            var entity = await testCaseService.GetEntity(testCaseId);
            if (entity != null)
            {
                entity.IsLockQuery = isLockQuery;
                await entity.Modify();
                await testCaseService.SaveForm(entity);
            }
        }

        #region 私有方法
        /// <summary>
        /// 获取上传PRD专用的AIWorkFlowEntity
        /// </summary>
        /// <returns></returns>
        public async Task<AIWorkFlowEntity> GetAIWorkFlowEntity(long projectId, WorkFlowEnum workFlowEnum)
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
        /// 将TestCaseEntity转换成TestCaseRunHistoryEntity
        /// </summary>
        /// <param name="testCaseEntity">testCaseEntity</param>
        /// <param name="environmentId">环境Id</param>
        /// <param name="suiteId">套件Id</param>
        public static TestCaseRunHistoryEntity MapToTestCaseRunHistoryEntity(TestCaseEntity testCaseEntity, string environmentId, long suiteId = 0)
        {
            return RunHistoryFactory.CreateFromTestCaseEntity(
                testCaseEntity,
                environmentId.ParseToLong(),
                suiteId,
                testStepComplete: testCaseEntity.TestStepComplete);
        }
        #endregion
    }
}
