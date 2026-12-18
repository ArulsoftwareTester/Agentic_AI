using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.BatchRun;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;


namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class BatchRunController : ControllerBase
    {
        private BatchRunBLL batchRunBLL = new BatchRunBLL();
        private BatchRunRelationShipBLL batchRunRelationShipBLL = new BatchRunRelationShipBLL();
        private TestCaseBLL testCaseBLL = new TestCaseBLL();
        private TestCaseRunHistoryEntityBLL testCaseRunHistoryEntityBLL = new TestCaseRunHistoryEntityBLL();

        /// <summary>
        /// 获取批量运行列表和数据汇总
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<BatchRunStatisticsModel>>> GetList(BatchRunListParam param)
        {
            TData<List<BatchRunStatisticsModel>> result = new TData<List<BatchRunStatisticsModel>>();
            try
            {
                var statisticsList = await testCaseBLL.GetBatchRunStatisticsList(param);
                if (statisticsList == null || !statisticsList.Any())
                {
                    result.Tag = 0;
                    result.Message = "未找到批量运行记录";
                    result.Data = new List<BatchRunStatisticsModel>();
                    return result;
                }

                result.Tag = 1;
                result.Message = "获取成功";
                result.Data = statisticsList;
                result.Total = statisticsList.Count;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = new List<BatchRunStatisticsModel>();
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 批量运行实体扩展模型（包含测试阶段名称和环境URL）
        /// </summary>
        public class BatchRunEntityExtended : BatchRunEntity
        {
            /// <summary>
            /// 测试阶段名称
            /// </summary>
            public string TestingPhaseName { get; set; }
            
            /// <summary>
            /// 环境URL
            /// </summary>
            public string URL { get; set; }
        }

        /// <summary>
        /// 获取批量运行详情
        /// </summary>
        /// <param name="id">主键ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<BatchRunEntityExtended>> GetEntity(long id)
        {
            TData<BatchRunEntityExtended> result = new TData<BatchRunEntityExtended>();
            try
            {
                // 获取批量运行实体
                var batchRunResult = await batchRunBLL.GetEntity(id);
                if (batchRunResult.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到指定的批量运行记录";
                    return result;
                }

                // 创建扩展模型
                var extendedEntity = new BatchRunEntityExtended
                {
                    Id = batchRunResult.Data.Id,
                    ProjectId = batchRunResult.Data.ProjectId,
                    ParallelRuntimeEnvironment = batchRunResult.Data.ParallelRuntimeEnvironment,
                    RetentionTime = batchRunResult.Data.RetentionTime,
                    EnvironmentId = batchRunResult.Data.EnvironmentId,
                    TestingPhase = batchRunResult.Data.TestingPhase,
                    SiteRepleaseVersion = batchRunResult.Data.SiteRepleaseVersion,
                    RunStatus = batchRunResult.Data.RunStatus,
                    BaseCreateTime = batchRunResult.Data.BaseCreateTime,
                    BaseModifyTime = batchRunResult.Data.BaseModifyTime,
                    BaseCreatorId = batchRunResult.Data.BaseCreatorId,
                    BaseModifierId = batchRunResult.Data.BaseModifierId,
                   
                };

                // 获取测试阶段名称
                var testingPhaseService = new TestingPhaseService();
                var testingPhase = await testingPhaseService.GetEntity(batchRunResult.Data.TestingPhase);
                if (testingPhase != null)
                {
                    extendedEntity.TestingPhaseName = testingPhase.TestingPhaseName;
                }

                // 获取环境URL
                if (batchRunResult.Data.EnvironmentId > 0)
                {
                    var environmentService = new EnvironmentService();
                    var environment = await environmentService.GetEntity(batchRunResult.Data.EnvironmentId);
                    if (environment != null)
                    {
                        extendedEntity.URL = environment.TargetServerURL;
                    }
                }

                result.Data = extendedEntity;
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 保存批量运行（新增/修改）
        /// </summary>
        /// <param name="entity">批量运行实体</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> SaveForm([FromBody] BatchRunEntity entity)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 参数验证
                if (entity == null)
                {
                    result.Tag = 0;
                    result.Message = "参数不能为空";
                    return result;
                }

                if (entity.ProjectId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "项目ID不能为空";
                    return result;
                }

                if (entity.EnvironmentId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "环境ID不能为空";
                    return result;
                }

                // 增加判断：如果入参的Id不为空并查到对应的数据了就做更新操作
                if (!entity.Id.IsNullOrZero())
                {
                    var existingEntity = await batchRunBLL.GetEntity(entity.Id.Value);
                    if (existingEntity.Data == null)
                    {
                        result.Tag = 0;
                        result.Message = "未找到指定的批量运行记录，无法更新";
                        return result;
                    }
                }

                // 调用BLL层保存数据
                result = await batchRunBLL.SaveForm(entity);
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "保存失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }
        
        /// <summary>
        /// 批量运行实体扩展模型（包含选中的测试用例ID列表）
        /// </summary>
        public class BatchRunEntityWithSelectedCases : BatchRunEntity
        {
            /// <summary>
            /// 用户勾选的测试用例ID列表，多个ID用逗号分隔
            /// </summary>
            public string SelectedTestCaseIds { get; set; }
        }
        
        /// <summary>
        /// 保存批量运行（新增/修改），包含选中的测试用例
        /// </summary>
        /// <param name="entity">批量运行实体</param>
        /// <returns></returns>
        [HttpPost("SaveFormWithSelectedCases")]
        public async Task<TData<string>> SaveFormWithSelectedCases([FromBody] BatchRunEntityWithSelectedCases entity)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 参数验证
                if (entity == null)
                {
                    result.Tag = 0;
                    result.Message = "参数不能为空";
                    return result;
                }

                if (entity.ProjectId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "项目ID不能为空";
                    return result;
                }

                if (entity.EnvironmentId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "环境ID不能为空";
                    return result;
                }

                // 增加判断：如果入参的Id不为空并查到对应的数据了就做更新操作
                if (!entity.Id.IsNullOrZero())
                {
                    var existingEntity = await batchRunBLL.GetEntity(entity.Id.Value);
                    if (existingEntity.Data == null)
                    {
                        result.Tag = 0;
                        result.Message = "未找到指定的批量运行记录，无法更新";
                        return result;
                    }
                }

                var existingBatchRuns = await batchRunBLL.GetList(new YiSha.Model.Param.AIMCPPlaywright.BatchRunListParam
                {
                    ProjectId = entity.ProjectId,
                    EnvironmentId = entity.EnvironmentId
                });

                var batchRunEntity = new BatchRunEntity
                {
                    Id = entity.Id,
                    ProjectId = entity.ProjectId,
                    ParallelRuntimeEnvironment = entity.ParallelRuntimeEnvironment,
                    RetentionTime = entity.RetentionTime,
                    EnvironmentId = entity.EnvironmentId,
                    TestingPhase = entity.TestingPhase,
                    SiteRepleaseVersion = entity.SiteRepleaseVersion,
                    RunStatus = entity.RunStatus,
                    SelectedTestCaseIds = entity.SelectedTestCaseIds
                };

                result = await batchRunBLL.SaveForm(batchRunEntity);

                if (result.Tag == 1 && existingBatchRuns != null && existingBatchRuns.Data.Any())
                {
                    try
                    {
                        var idsToDelete = string.Join(",", existingBatchRuns.Data.Select(r => r.Id));
                        await batchRunBLL.DeleteForm(idsToDelete);
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error($"Failed to cleanup old BatchRun records: {ex.Message}", ex);
                    }
                }
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "保存失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 删除批量运行
        /// </summary>
        /// <param name="ids">主键ID集合，多个用逗号分隔</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteForm([FromBody] string ids)
        {
            TData result = await batchRunBLL.DeleteForm(ids);
            return result;
        }

        /// <summary>
        ///第二步中获取module列表： 获取所有Module信息，包括根据BatchRunId查询到的Module
        /// </summary>
        /// <param name="batchRunId">批量运行ID</param>
        /// <param name="projectId">项目ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<object>> GetAllModuleInfo(long batchRunId, long projectId)
        {
            TData<object> result = new TData<object>();
            try
            {
                var projectTestCaseList = await testCaseBLL.GetList(new TestCaseListParam { ProjectId = projectId.ToString() });
                var allRunHistories = await testCaseRunHistoryEntityBLL.GetList(new TestCaseRunHistoryParam());
                var lockedTestCaseIds = new HashSet<long>(
                    (allRunHistories?.Data ?? new List<TestCaseRunHistoryEntity>())
                    .Where(h => h.IsLockQuery && h.TestCaseId > 0)
                    .Select(h => h.TestCaseId)
                    .Distinct()
                );

                var batchRunModules = new List<ModuleWithLockedCount>();
                var relationList = await batchRunRelationShipBLL.GetList(new BatchRunRelationShipListParam { BatchRunId = batchRunId });
                if (relationList != null && relationList.Data.Any())
                {
                    var modules = relationList.Data.Select(r => r.Module ?? "未分类").Distinct().ToList();
                    var filteredTestCases = (projectTestCaseList?.Data ?? new List<TestCaseEntity>())
                        .Where(tc => modules.Contains(tc.Module ?? "未分类"))
                        .ToList();

                    if (filteredTestCases.Any())
                    {
                        var moduleGroups = filteredTestCases.GroupBy(tc => tc.Module ?? "未分类");
                        foreach (var group in moduleGroups)
                        {
                            var moduleName = group.Key;
                            var lockedCount = group.Count(tc => tc.Id.HasValue && lockedTestCaseIds.Contains(tc.Id.Value));
                            var relation = relationList.Data.FirstOrDefault(r => r.Module == moduleName);

                            batchRunModules.Add(new ModuleWithLockedCount
                            {
                                Module = moduleName,
                                LockedCount = lockedCount,
                                Tester = relation?.Tester ?? string.Empty,
                                Id = relation?.Id.ToString() ?? string.Empty
                            });
                        }
                    }
                }

                var allProjectModules = new List<ModuleWithLockedCount>();
                if (projectTestCaseList != null && projectTestCaseList.Data.Any())
                {
                    var moduleGroups = projectTestCaseList.Data.GroupBy(tc => tc.Module ?? "未分类");
                    foreach (var group in moduleGroups)
                    {
                        var lockedCount = group.Count(tc => tc.Id.HasValue && lockedTestCaseIds.Contains(tc.Id.Value));
                        allProjectModules.Add(new ModuleWithLockedCount
                        {
                            Module = group.Key,
                            LockedCount = lockedCount
                        });
                    }
                }

                result.Tag = 1;
                result.Message = "获取成功";
                result.Data = new { BatchRunModule = batchRunModules, AllProjectModule = allProjectModules };
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = null;
            }
            return result;
        }

        /// <summary>
        /// 带有锁定case数量的Module模型
        /// </summary>
        public class ModuleWithLockedCount
        {
            /// <summary>
            /// 模块名称
            /// </summary>
            public string Module { get; set; }

            /// <summary>
            /// 锁定状态的测试用例数量
            /// </summary>
            public int LockedCount { get; set; }
            /// <summary>
            /// 测试人员
            /// </summary>
            public string Tester { get; set; }
            /// <summary>
            /// 绑定的moduleId
            /// </summary>
            public string Id { get; set; }
        }


        /// <summary>
        /// 根据BatchId获取锁定状态的测试用例运行历史
        /// </summary>
        /// <param name="batchId">批次ID</param>
        /// <param name="environmentId">环境ID</param>
        /// <returns>锁定状态的测试用例运行历史列表</returns>
        [HttpGet]
        public async Task<TData<List<LockedTestCaseRunHistoryModel>>> GetLockedTestCasesByBatchId(long batchId, string environmentId)
        {
            var result = new TData<List<LockedTestCaseRunHistoryModel>>();
            try
            {
                var relationParam = new BatchRunRelationShipListParam { BatchRunId = batchId };
                var relationList = await batchRunRelationShipBLL.GetList(relationParam);
                var relatedRelations = relationList.Data ?? new List<BatchRunRelationShipEntity>();

                if (!relatedRelations.Any())
                {
                    result.Tag = 0;
                    result.Message = "没有找到与该批次关联的Module";
                    result.Data = new List<LockedTestCaseRunHistoryModel>();
                    return result;
                }

                var modules = relatedRelations.Select(r => r.Module ?? "未分类").Distinct().ToList();

                var batchRun = await batchRunBLL.GetEntity(batchId);
                List<TestCaseEntity> filteredTestCases = new List<TestCaseEntity>();
                if (batchRun != null && batchRun.Data != null)
                {
                    var testCaseList = await testCaseBLL.GetList(new TestCaseListParam { ProjectId = batchRun.Data.ProjectId.ToString() });
                    if (testCaseList != null && testCaseList.Data.Any())
                    {
                        filteredTestCases = testCaseList.Data.Where(tc => modules.Contains(tc.Module ?? "未分类")).ToList();
                    }
                }

                var testCaseMap = filteredTestCases
                    .Where(tc => tc.Id.HasValue)
                    .ToDictionary(tc => tc.Id.Value, tc => tc);

                var testCaseIds = filteredTestCases.Select(tc => tc.Id.Value).Distinct().ToList();

                var lockedTestCases = new List<LockedTestCaseRunHistoryModel>();

                if (testCaseIds.Any())
                {
                    long envId = environmentId.ParseToLong();
                    var allHistories = await testCaseRunHistoryEntityBLL.GetList(new TestCaseRunHistoryParam());
                    var lockedHistories = (allHistories?.Data ?? new List<TestCaseRunHistoryEntity>())
                        .Where(h => testCaseIds.Contains(h.TestCaseId)
                                 && h.IsLockQuery
                                 && h.EnvironmentId == envId)
                        .ToList();

                    foreach (var history in lockedHistories)
                    {
                        if (!testCaseMap.TryGetValue(history.TestCaseId, out var testCase))
                        {
                            continue;
                        }

                        lockedTestCases.Add(new LockedTestCaseRunHistoryModel
                        {
                            Id = history.Id.ToString(),
                            TestId = testCase.TestId,
                            TestName = testCase.TestName,
                            Module = testCase.Module,
                            RunResult = history.RunResult.ParseToInt(),
                            RunStatus = history.RunStatus.ParseToInt(),
                            EnvironmentId = environmentId,
                            RunTime = history.BaseCreateTime,
                            RoleId = history.RoleId,
                            RunGuid = history.RunGuid,
                            PostResult = history.PostResult,
                            IsLockQuery = history.IsLockQuery,
                            MD5 = testCase.MD5,
                            TestStepComplete = testCase.TestStepComplete,
                            TestPhase = testCase.TestPhase,
                            Preconditions = testCase.Preconditions,
                            TestCaseDetail = testCase.TestCaseDetail,
                            IssueSummary = history.IssueSummary,
                            ProblemCategory = history.ProblemCategory,
                            ScreenName = history.ScreenName,
                            StartRunTime = history.StartRunTime,
                            EndRunTime = history.EndRunTime
                        });
                    }
                }

                result.Tag = 1;
                result.Message = "获取成功";
                result.Data = lockedTestCases;
                result.Total = lockedTestCases.Count;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = new List<LockedTestCaseRunHistoryModel>();
                LogHelper.Error(ex);
            }
            return result;
        }
    }
}
