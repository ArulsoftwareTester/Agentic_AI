using Microsoft.AspNetCore.Mvc;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Data.EF.Migrations;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.IdGenerator;
using YiSha.Model.APIInput.BatchSummary;
using YiSha.Model.APIInput.CaseArchive;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.SiteAware;
using YiSha.Model.Result.AIMCPPlaywright.TestCase;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class CaseArchiveController : ControllerBase
    {
        OptimizeBatchLogBLL optimizeBatchLogBLL = new OptimizeBatchLogBLL();
        CaseArchiveBLL caseArchiveBLL = new CaseArchiveBLL();
        CaseTempBLL caseTempBLL = new CaseTempBLL();
        TestCaseBLL testCaseBLL = new TestCaseBLL();
        OptimizeInsightBLL optimizeInsightBLL = new OptimizeInsightBLL();
        AIWorkFlowBLL aiWorkFlowBLL = new();
        LibraryBLL libraryBLL = new LibraryBLL();
        /// <summary>
        /// CaseTemp和CaseArchive的组合数据
        /// </summary>
        public class CaseTempAndArchive
        {
            /// <summary>
            /// CaseTemp数据
            /// </summary>
            public CaseTempEntity CaseTemp { get; set; }

            /// <summary>
            /// CaseArchive数据
            /// </summary>
            public CaseArchiveEntity CaseArchive { get; set; }

            /// <summary>
            /// OptimizeInsight数据
            /// </summary>
            public OptimizeInsightEntity OptimizeInsight { get; set; }
        }

        /// <summary>
        /// 测试用例状态汇总模型
        /// </summary>
        public class CaseTempStatusSummaryModel
        {
            /// <summary>
            /// 已优化数量（Status=2）
            /// </summary>
            public int Optimized { get; set; }
            /// <summary>
            /// 未优化数量（Status=0或1）
            /// </summary>
            public int NotOptimized { get; set; }
            /// <summary>
            /// 总数量
            /// </summary>
            public int Total { get; set; }
        }

        /// <summary>
        /// 根据批次ID将CaseTemp数据应用到Library
        /// </summary>
        /// <param name="batchId">批次ID</param>
        /// <param name="libraryId">LibraryID</param>
        /// <param name="projectId">ProjectID</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> ApplyBatchToLibrary(long batchId, string libraryId, string projectId)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 1. 根据批次ID查询casetemp表中OptimizeBatchLogId相等的数据
                var caseTempList = await caseTempBLL.GetList(new CaseTempListParam { OptimizeBatchLogId = batchId });
                if (caseTempList.Data == null || !caseTempList.Data.Any())
                {
                    result.Tag = 0;
                    result.Message = "未找到该批次的CaseTemp数据";
                    return result;
                }

                // 2. 根据caseTempList中的moduleName字段去重，创建对应的Library记录
                Dictionary<string, long> moduleLibraryMap = new Dictionary<string, long>();
                long defaultLibraryId = libraryId.ParseToLong();
                long projectIdLong = projectId.ParseToLong();

                // 获取所有唯一的moduleName
                var uniqueModules = caseTempList.Data.Select(ct => ct.Module).Distinct().ToList();

                // 为每个唯一的moduleName创建Library记录
                foreach (var moduleName in uniqueModules)
                {
                    if (!string.IsNullOrEmpty(moduleName))
                    {
                        // 先检查是否存在相同名称的Library
                        var existingLibraryList = await libraryBLL.GetList(new LibraryListParam { Name = moduleName, ProjectId = projectIdLong.ToString() });
                        long currentLibraryId = 0;

                        if (existingLibraryList.Data != null && existingLibraryList.Data.Any())
                        {
                            // 如果存在相同名称的Library，使用第一个
                            currentLibraryId = existingLibraryList.Data.First().Id.Value;
                        }
                        else
                        {
                            // 创建新的Library记录
                            var libraryEntity = new LibraryEntity
                            {
                                ProjectId = projectIdLong,
                                AccountId = 0, // 可以根据实际情况设置AccountId
                                Name = moduleName,
                                Description = $"Auto created library for module {moduleName}"
                            };

                            // 保存Library记录
                            var libraryResult = await libraryBLL.SaveForm(libraryEntity);
                            if (libraryResult.Tag != 1)
                            {
                                result.Tag = 0;
                                result.Message = $"创建Library记录失败（模块：{moduleName}）：" + libraryResult.Message;
                                return result;
                            }

                            currentLibraryId = libraryEntity.Id.Value;
                        }

                        // 将moduleName和对应的LibraryId存入字典
                        moduleLibraryMap[moduleName] = currentLibraryId;
                    }
                }

                // 3. 将符合条件的数据新增到TestCaseEntity表
                List<TestCaseEntity> testCaseEntities = new List<TestCaseEntity>();
                foreach (var caseTemp in caseTempList.Data)
                {
                    // 根据moduleName获取对应的LibraryId
                    long currentLibraryId = defaultLibraryId;
                    if (moduleLibraryMap.ContainsKey(caseTemp.Module))
                    {
                        currentLibraryId = moduleLibraryMap[caseTemp.Module];
                    }

                    // 直接使用CaseTemp数据创建TestCaseEntity对象
                    var testCaseEntity = new TestCaseEntity
                    {
                        ProjectId = projectIdLong,
                        LibraryId = currentLibraryId,
                        FileUploadId = caseTemp.FileUploadId,
                        TestId = caseTemp.TestId,
                        TestName = caseTemp.TestName,
                        TestCaseDetail = caseTemp.TestCaseDetail,
                        Module = caseTemp.Module,
                        Priority = caseTemp.Priority,
                        //  ExpectedResult = caseTemp.ExpectedResult,
                        Preconditions = caseTemp.Preconditions,
                        RoleId = caseTemp.RoleId,
                        OptimizeBatchLogId = caseTemp.OptimizeBatchLogId,
                        CasetempId = caseTemp.Id.Value,
                        CaseArchiveId = caseTemp.CaseArchiveId
                    };
                    testCaseEntities.Add(testCaseEntity);
                }

                // 4. 批量保存到TestCaseEntity表
                if (testCaseEntities.Any())
                {
                    var saveResult = await testCaseBLL.SaveForm(testCaseEntities);
                    if (saveResult.Tag != 1)
                    {
                        result.Tag = 0;
                        result.Message = "保存TestCaseEntity失败：" + saveResult.Message;
                        return result;
                    }
                }

                // 5. 根据批次Id更新OptimizeBatchLogEntity表的IsApply字段为1
                var batchLog = await optimizeBatchLogBLL.GetEntity(batchId);
                if (batchLog.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到该批次的OptimizeBatchLog数据";
                    return result;
                }

                // 更新IsApply字段
                batchLog.Data.IsApply = 1;
                var updateResult = await optimizeBatchLogBLL.SaveForm(batchLog.Data);
                if (updateResult.Tag != 1)
                {
                    result.Tag = 0;
                    result.Message = "更新OptimizeBatchLogEntity失败：" + updateResult.Message;
                    return result;
                }

                // 6. 返回成功结果
                result.Tag = 1;
                result.Message = "批次数据已成功应用到Library";
                result.Data = batchId.ToString();
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "操作失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 根据项目ID获取所有处理批次
        /// </summary>
        /// <param name="projectId"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<BatchSummaryModel>>> GetBatchesByProjectId(long projectId)
        {
            TData<List<BatchSummaryModel>> result = new TData<List<BatchSummaryModel>>();
            try
            {
                // 使用OptimizeBatchLogBLL根据项目ID获取批次记录
                var batchList = await optimizeBatchLogBLL.GetList(new OptimizeBatchLogListParam { ProjectId = projectId });
                if (batchList.Data != null && batchList.Data.Any())
                {
                    var batchSummaries = new List<BatchSummaryModel>();

                    // 收集所有批次的ID
                    var batchIds = batchList.Data.Where(b => b.Id.HasValue).Select(b => b.Id.Value).ToList();

                    // 批量查询所有批次的CaseTemp数据（优化后的case）
                    var allCaseTemps = new List<CaseTempEntity>();
                    // 批量查询所有批次的CaseArchive数据（原始case）
                    var allCaseArchives = new List<CaseArchiveEntity>();

                    if (batchIds.Any())
                    {
                        // 并行查询CaseTemp和CaseArchive数据，提高性能
                        var caseTempTasks = new List<Task>();
                        var caseArchiveTasks = new List<Task>();

                        foreach (var batchId in batchIds)
                        {
                            // 查询CaseTemp数据
                            caseTempTasks.Add(Task.Run(async () =>
                            {
                                var caseTemps = await caseTempBLL.GetList(new CaseTempListParam { OptimizeBatchLogId = batchId });
                                if (caseTemps.Data != null && caseTemps.Data.Any())
                                {
                                    lock (allCaseTemps)
                                    {
                                        allCaseTemps.AddRange(caseTemps.Data);
                                    }
                                }
                            }));

                            // 查询CaseArchive数据
                            caseArchiveTasks.Add(Task.Run(async () =>
                            {
                                var caseArchives = await caseArchiveBLL.GetList(new CaseArchiveListParam { OptimizeBatchLogId = batchId });
                                if (caseArchives.Data != null && caseArchives.Data.Any())
                                {
                                    lock (allCaseArchives)
                                    {
                                        allCaseArchives.AddRange(caseArchives.Data);
                                    }
                                }
                            }));
                        }

                        // 等待所有查询完成
                        await Task.WhenAll(caseTempTasks);
                        await Task.WhenAll(caseArchiveTasks);
                    }

                    // 按批次ID分组计算
                    var caseTempsByBatchId = allCaseTemps.GroupBy(ct => ct.OptimizeBatchLogId).ToDictionary(g => g.Key, g => g.ToList());
                    var caseArchivesByBatchId = allCaseArchives.GroupBy(ca => ca.OptimizeBatchLogId).ToDictionary(g => g.Key, g => g.ToList());

                    foreach (var batch in batchList.Data)
                    {
                        int totalCount = 0; // 原始case数量
                        int processedCount = 0; // 优化后的case数量

                        // 获取该批次的原始case数量（从CaseArchive表）
                        if (batch.Id.HasValue && caseArchivesByBatchId.ContainsKey(batch.Id.Value))
                        {
                            totalCount = caseArchivesByBatchId[batch.Id.Value].Count;
                        }

                        // 获取该批次的优化后case数量（从CaseTemp表）
                        if (batch.Id.HasValue && caseTempsByBatchId.ContainsKey(batch.Id.Value))
                        {
                            processedCount = caseTempsByBatchId[batch.Id.Value].Count;
                        }

                        // 创建批次汇总信息对象
                        var batchSummary = new BatchSummaryModel
                        {
                            Id = batch.Id.Value.ToString(),
                            ProjectId = batch.ProjectId,
                            UserName = batch.UserName,
                            Status = batch.Status,
                            StatusDescription = batch.Status?.GetDescription(),
                            ProcessedCount = processedCount,
                            TotalCount = totalCount,
                            UploadTime = batch.BaseCreateTime ?? DateTime.Now,
                            UploadTimeStr = (batch.BaseCreateTime ?? DateTime.Now).ToString("yyyy-MM-dd"),
                            IsApply = batch.IsApply,
                            PreprocessingName = batch.PreprocessingName
                        };
                        batchSummaries.Add(batchSummary);
                    }

                    // 根据UploadTime字段排序，最新的放在最前面
                    batchSummaries = batchSummaries.OrderByDescending(bs => bs.UploadTime).ToList();

                    result.Tag = 1;
                    result.Message = "获取成功";
                    result.Data = batchSummaries;
                    result.Total = batchSummaries.Count;
                }
                else
                {
                    result.Tag = 0;
                    result.Message = "暂无数据";
                    result.Data = new List<BatchSummaryModel>();
                    result.Total = 0;
                }
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = new List<BatchSummaryModel>();
                result.Total = 0;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 根据批次ID获取数据，根据IsTestCases字段决定查询哪个表
        /// </summary>
        /// <param name="input">查询参数，包含批次ID和IsTestCases字段</param>
        /// <param name="pagination">分页参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<dynamic>>> GetCaseTempByBatchId(CaseTempListParam input)
        {
            TData<List<dynamic>> result = new TData<List<dynamic>>();
            try
            {
                List<dynamic> dataList = new List<dynamic>();

                // 验证输入参数
                if (input == null)
                {
                    result.Tag = 0;
                    result.Message = "输入参数不能为空";
                    result.Data = dataList;
                    result.Total = 0;
                    return result;
                }

                // 根据IsTestCases字段的值决定查询哪个表
                if (input.IsTestCases == 1)
                {
                    // IsTestCases=1，查询原始数据[CaseArchiveEntity]表
                    // 创建CaseArchiveListParam对象，只传递相关参数
                    var caseArchiveParam = new CaseArchiveListParam
                    {
                        OptimizeBatchLogId = input.OptimizeBatchLogId,
                        testCaseId = input.testCaseId,
                        TestcaseName = input.TestcaseName,
                        TestStep = input.TestStep,
                        Module = input.Module,
                        Role = input.Role,
                        Priority = input.Priority
                    };

                    // 查询CaseArchive数据
                    var caseArchiveList = await caseArchiveBLL.GetPageList(caseArchiveParam, (Pagination)input);
                    result.Total = caseArchiveList.Total;

                    if (caseArchiveList.Data != null && caseArchiveList.Data.Any())
                    {
                        // 查询对应的CaseTemp数据
                        var caseTempList = await caseTempBLL.GetList(new CaseTempListParam { OptimizeBatchLogId = input.OptimizeBatchLogId });
                        var caseTempMap = caseTempList.Data?.GroupBy(ct => ct.CaseArchiveId)
                            .ToDictionary(
                                group => group.Key,
                                group =>
                                {
                                    var firstItem = group.First();
                                    return new { firstItem.ReasonsOptimization, firstItem.Status };
                                });

                        // 为每个CaseArchive添加对应的ReasonsOptimization和Status
                        foreach (var caseArchive in caseArchiveList.Data)
                        {
                            // 检查CaseArchive ID是否有效
                            if (!caseArchive.Id.HasValue)
                            {
                                continue;
                            }

                            // 构建返回对象
                            var caseTempData = caseTempMap.TryGetValue(caseArchive.Id.Value, out var tempData) ? tempData : null;

                            var dynamicObj = new
                            {
                                Id = caseArchive.Id.ToString(),
                                FileUploadId = caseArchive.FileUploadId,
                                TestId = caseArchive.TestId,
                                TestName = caseArchive.TestName,
                                TestCaseDetail = caseArchive.TestCaseDetail,
                                Module = caseArchive.Module,
                                Priority = caseArchive.Priority,
                                ExpectedResult = caseArchive.ExpectedResult,
                                Preconditions = caseArchive.Preconditions,
                                RoleId = caseArchive.RoleId,
                                OptimizeBatchLogId = caseArchive.OptimizeBatchLogId,
                                BaseCreateTime = caseArchive.BaseCreateTime,
                                BaseModifyTime = caseArchive.BaseModifyTime,
                                ReasonsOptimization = caseTempData?.ReasonsOptimization ?? "",
                                Status = caseTempData?.Status ?? 0
                            };

                            dataList.Add(dynamicObj);
                        }
                    }
                }
                else if (input.IsTestCases == 2)
                {
                    // IsTestCases=2，查询预处理数据CaseTempEntity表
                    var caseTempList = await caseTempBLL.GetPageList(input, (Pagination)input);
                    result.Total = caseTempList.Total;

                    if (caseTempList.Data != null && caseTempList.Data.Any())
                    {
                        dataList = caseTempList.Data.Cast<dynamic>().ToList();
                    }
                }
                else
                {
                    // 处理无效的IsTestCases值
                    result.Tag = 0;
                    result.Message = "无效的IsTestCases参数值";
                    result.Data = dataList;
                    result.Total = 0;
                    return result;
                }

                // 设置返回结果
                result.Tag = 1;
                result.Message = "获取成功";
                result.Data = dataList;
                // 确保Total值正确设置
                if (result.Total < 0)
                {
                    result.Total = 0;
                }
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = new List<dynamic>();
                result.Total = 0;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 根据CaseTemp ID获取CaseTemp、CaseArchive和OptimizeInsight数据
        /// </summary>
        /// <param name="caseTempId">CaseTemp ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<CaseTempAndArchive>> GetCaseArchiveByCaseTempId(long caseTempId)
        {
            TData<CaseTempAndArchive> result = new TData<CaseTempAndArchive>();
            try
            {
                // 1. 根据caseTempId查询CaseTempEntity数据
                var caseTempResult = await caseTempBLL.GetEntity(caseTempId);
                CaseTempEntity caseTempEntity = caseTempResult.Data;

                // 2. 初始化CaseArchiveEntity和查询ID
                CaseArchiveEntity caseArchiveEntity = null;
                long caseArchiveQueryId = caseTempId; // 默认使用caseTempId作为CaseArchiveEntity的查询ID

                // 3. 如果CaseTempEntity存在，使用它的CaseArchiveId查询CaseArchiveEntity
                if (caseTempEntity != null)
                {
                    caseArchiveQueryId = caseTempEntity.CaseArchiveId;
                }

                // 4. 查询CaseArchiveEntity数据
                var caseArchiveResult = await caseArchiveBLL.GetEntity(caseArchiveQueryId);
                caseArchiveEntity = caseArchiveResult.Data;

                // 5. 处理caseTempResult为空但caseArchiveResult不为空的情况
                if (caseTempEntity == null && caseArchiveEntity != null && caseArchiveEntity.Id.HasValue)
                {
                    // 使用caseArchive的Id查询caseTemp表
                    var caseTempByArchiveList = await caseTempBLL.GetList(new CaseTempListParam { CaseArchiveId = caseArchiveEntity.Id.Value });
                    if (caseTempByArchiveList.Data != null && caseTempByArchiveList.Data.Any())
                    {
                        caseTempEntity = caseTempByArchiveList.Data.First();
                    }
                }

                // 6. 根据caseTempId或查询到的caseTempEntity.Id查询OptimizeInsightEntity数据
                OptimizeInsightEntity optimizeInsightEntity = null;
                long optimizeInsightQueryId = caseTempId;
                if (caseTempEntity != null && caseTempEntity.Id.HasValue)
                {
                    optimizeInsightQueryId = caseTempEntity.Id.Value;
                }
                if (optimizeInsightQueryId > 0)
                {
                    var optimizeInsightResult = await optimizeInsightBLL.GetList(new OptimizeInsightListParam { CaseTempId = optimizeInsightQueryId });
                    if (optimizeInsightResult.Data != null && optimizeInsightResult.Data.Any())
                    {
                        optimizeInsightEntity = optimizeInsightResult.Data.First();
                    }
                }

                // 7. 创建组合数据对象
                var caseTempAndArchive = new CaseTempAndArchive
                {
                    CaseTemp = caseTempEntity,
                    CaseArchive = caseArchiveEntity,
                    OptimizeInsight = optimizeInsightEntity
                };

                // 7. 返回查询结果
                result.Tag = 1;
                result.Message = "获取成功";
                result.Data = caseTempAndArchive;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = null;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 撤销批次应用，从Library中删除相关测试用例
        /// </summary>
        /// <param name="batchId">批次ID</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> RevokeBatchFromLibrary(long batchId, string Reson)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 1. 根据批次ID查询testCaseEntity表中OptimizeBatchLogId相等的数据
                var testCaseList = await testCaseBLL.GetList(new TestCaseListParam { OptimizeBatchLogId = batchId });
                if (testCaseList.Data == null || !testCaseList.Data.Any())
                {
                    // 没有找到相关数据，直接更新批次状态
                    goto UpdateBatchStatus;
                }

                // 2. 从testCaseEntity中删除符合条件的数据
                var testCaseIds = testCaseList.Data.Select(tc => tc.Id.ToString()).ToList();
                var deleteResult = await testCaseBLL.DeleteForm(string.Join(",", testCaseIds));
                if (deleteResult.Tag != 1)
                {
                    result.Tag = 0;
                    result.Message = "删除TestCaseEntity数据失败：" + deleteResult.Message;
                    return result;
                }

            UpdateBatchStatus:
                // 3. 更新OptimizeBatchLog表中isapply字段为0
                var batchLog = await optimizeBatchLogBLL.GetEntity(batchId);
                if (batchLog.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到该批次的OptimizeBatchLog数据";
                    return result;
                }

                // 更新isapply字段
                batchLog.Data.IsApply = 0;
                batchLog.Data.Reson = Reson;
                var updateResult = await optimizeBatchLogBLL.SaveForm(batchLog.Data);
                if (updateResult.Tag != 1)
                {
                    result.Tag = 0;
                    result.Message = "更新OptimizeBatchLogEntity失败：" + updateResult.Message;
                    return result;
                }

                result.Tag = 1;
                result.Message = "批次已成功从Library中撤销";
                result.Data = batchId.ToString();
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "操作失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 根据批次ID获取CaseTemp表中Status字段的数据汇总信息
        /// </summary>
        /// <param name="batchId">批次ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<CaseTempStatusSummaryModel>> GetCaseTempStatusSummary(long batchId)
        {
            TData<CaseTempStatusSummaryModel> result = new TData<CaseTempStatusSummaryModel>();
            try
            {
                // 查询该批次的所有CaseTemp数据
                var allCaseTemps = await caseTempBLL.GetList(new CaseTempListParam { OptimizeBatchLogId = batchId });
                int totalCount = allCaseTemps.Data?.Count ?? 0;

                // 查询已优化数量（Status=2）
                var optimizedCaseTemps = await caseTempBLL.GetList(new CaseTempListParam { OptimizeBatchLogId = batchId, Status = CaseTempStatusEnum.Finished });
                int optimizedCount = optimizedCaseTemps.Data?.Count ?? 0;

                // 计算未优化数量（Status=0或1）
                int notOptimizedCount = totalCount - optimizedCount;

                // 创建汇总信息对象
                var statusSummary = new CaseTempStatusSummaryModel
                {
                    Optimized = optimizedCount,
                    NotOptimized = notOptimizedCount,
                    Total = totalCount
                };

                result.Tag = 1;
                result.Message = "获取成功";
                result.Data = statusSummary;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = null;
                LogHelper.Error(ex);
            }
            return result;
        }

        ///<summary>
        /// 调用AI 工作流优化case
        ///</summary>
        ///<param name="Id">用例ID</param>
        [HttpPost]
        public async Task<TData<TestCaseAiFlowOutput>> OptimizePostTestCaseToAIAgent(long Id)
        {
            TData<TestCaseAiFlowOutput> result = new TData<TestCaseAiFlowOutput>();
            try
            {
                // 1. 根据Id查询TestCaseEntity表
                var testCaseResult = await testCaseBLL.GetEntity(Id);
                if (testCaseResult.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到TestCaseEntity数据";
                    return result;
                }

                // 2. 调用CaseArchiveToAiFlow方法
                var aiFlowResult = await CaseArchiveToAiFlow(testCaseResult.Data);

                // 3. 检查返回结果是否异常
                if (aiFlowResult == null)
                {
                    result.Tag = 0;
                    result.Message = "AI工作流调用失败：未返回结果";
                    return result;
                }

                // 4. 如果CaseTemps列表中有多条数据，只保留第一条
                if (aiFlowResult.CaseTemps != null && aiFlowResult.CaseTemps.Count > 1)
                {
                    aiFlowResult.CaseTemps = new List<CaseTemp> { aiFlowResult.CaseTemps.First() };
                }

                // 5. 返回CaseArchiveToAiFlow的结果
                result.Tag = 1;
                result.Message = "调用成功";
                result.Data = aiFlowResult;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "调用失败：" + ex.Message;
                result.Data = null;
                LogHelper.Error(ex);
            }
            return result;
        }


        /// <summary>
        /// 获取所有测试用例的Module列表（去重并按字母顺序排列）
        /// </summary>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<string>>> GetCaseArchiveModuleList(string projectId)
        {
            TData<List<string>> result = new TData<List<string>>();
            try
            {
                // 直接使用SQL语句获取不同的Module列表
                var moduleResult = await caseArchiveBLL.GetDistinctModules(projectId);
                if (moduleResult.Data != null && moduleResult.Data.Any())
                {
                    result.Tag = 1;
                    result.Message = "获取成功";
                    result.Data = moduleResult.Data;
                    result.Total = moduleResult.Total;
                }
                else
                {
                    result.Tag = 1;
                    result.Message = "暂无数据";
                    result.Data = new List<string>();
                    result.Total = 0;
                }
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = new List<string>();
                result.Total = 0;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 调用AI 工作流相关
        /// </summary>
        /// <returns></returns>
        private async Task<TestCaseAiFlowOutput> CaseArchiveToAiFlow(TestCaseEntity TestCaseentity)
        {
            TestCaseAiFlowOutput caseArchiveAiFlowOutput = null;
            int maxRetries = 20;
            int retryCount = 0;
            int retryDelay = 10000; // 10分钟

            while (retryCount < maxRetries && !IsValid(caseArchiveAiFlowOutput))
            {
                // 获取使用 CaseArchive 专用的AIWorkFlowEntity
               AIWorkFlowEntity aIWorkFlowEntity = await GetAIWorkFlowEntity(TestCaseentity.ProjectId);
                DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);

                //请求体构建
                Dictionary<string, string> inputDIC = new()
                            {
                                {"caseTempId", TestCaseentity.Id.ToString()},
                                {"testSteps", TestCaseentity.TestCaseDetail},
                                {"expectResult", TestCaseentity.ExpectedResult},
                                {"preconditions", TestCaseentity.Preconditions},
                                {"projectId", TestCaseentity.ProjectId.ParseToString()},
                                {"role", TestCaseentity.RoleId},
                            };
                var postResult = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(new DefyTestCaseWorkFlowRequest()
                {
                    response_mode = "blocking",
                    user = "ai_test@centific.com",
                    inputs = inputDIC
                });

                if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                {
                    JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                    JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                    if (outputToken != null)
                    {
                        string output = outputToken.ToString();
                        output = SecurityHelper.Base64Decoded(output);
                        caseArchiveAiFlowOutput = JsonConvert.DeserializeObject<TestCaseAiFlowOutput>(output);
                    }
                }

                retryCount++;

                // 如果没有有效数据且未达到最大重试次数，则等待后重试
                if (!IsValid(caseArchiveAiFlowOutput) && retryCount < maxRetries)
                {
                    await Task.Delay(retryDelay);
                }
            }

            // 如果最终还是没有有效数据，返回一个空对象
            return caseArchiveAiFlowOutput ?? new TestCaseAiFlowOutput();
        }

        /// <summary>
        /// 检查TestCaseAiFlowOutput是否包含有效数据
        /// </summary>
        /// <param name="output"></param>
        /// <returns></returns>
        private bool IsValid(TestCaseAiFlowOutput output)
        {
            // 检查是否包含有效数据
            return output != null &&
                   !string.IsNullOrEmpty(output.CaseTempId) &&
                   output.CaseTemps?.Any() == true &&
                   output.OptimizeInsight != null;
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

        /// <summary>
        /// 保存优化后的测试用例，先将原始case保存到CaseArchive表，再更新优化后的内容到TestCaseEntity表
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> SaveOptimizedTestCase(SaveOptimizedTestCaseInput input)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 验证输入参数
                if (input == null || input.TestCaseId.IsNullOrZero())
                {
                    result.Tag = 0;
                    result.Message = "Invalid input parameters";
                    return result;
                }

                // 获取原始测试用例
                var originalTestCaseResult = await testCaseBLL.GetEntity(input.Id.ParseToLong());
                if (originalTestCaseResult == null || originalTestCaseResult.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "Original test case not found";
                    return result;
                }
                var originalTestCase = originalTestCaseResult.Data;

                // 1. 保存原始测试用例到CaseArchive表
                var caseArchiveEntity = new CaseArchiveEntity
                {
                    ProjectId = originalTestCase.ProjectId,
                    TestId = originalTestCase.TestId,
                    TestName = originalTestCase.TestName,
                    TestCaseDetail = originalTestCase.TestCaseDetail,
                    Module = originalTestCase.Module,
                    Priority = originalTestCase.Priority,
                    ExpectedResult = originalTestCase.ExpectedResult,
                    Preconditions = originalTestCase.Preconditions,
                    RoleId = originalTestCase.RoleId,
                    FileUploadId = originalTestCase.FileUploadId,
                    OptimizeBatchLogId = originalTestCase.OptimizeBatchLogId,
                    MD5 = originalTestCase.MD5
                };
                var archiveResult = await caseArchiveBLL.SaveForm(caseArchiveEntity);
                if (archiveResult.Tag != 1)
                {
                    result.Tag = 0;
                    result.Message = "Failed to save original test case to archive";
                    return result;
                }

                // 2. 更新测试用例为优化后的内容
                originalTestCase.TestCaseDetail = input.OptimizedTestCaseDetail;
                originalTestCase.ExpectedResult = input.OptimizedExpectedResult;
                originalTestCase.Preconditions = input.OptimizedPreconditions;
                originalTestCase.Module = input.OptimizedModule;
                originalTestCase.Priority = input.OptimizedPriority ?? 0;
                originalTestCase.RoleId = input.OptimizedRoleId;

                // 更新MD5以反映内容变化
                string contentForMd5 = $"{originalTestCase.ProjectId}|{originalTestCase.TestName}|{originalTestCase.ExpectedResult}|{originalTestCase.TestCaseDetail}";
                originalTestCase.MD5 = SecurityHelper.MD5Encrypt(contentForMd5);

                // 关联CaseArchiveId
                originalTestCase.CaseArchiveId = caseArchiveEntity.Id ?? 0;

                var updateResult = await testCaseBLL.SaveForm(originalTestCase);
                if (updateResult.Tag != 1)
                {
                    result.Tag = 0;
                    result.Message = "Failed to update test case with optimized content";
                    return result;
                }

                result.Tag = 1;
                result.Message = "Test case saved successfully";
                result.Data = originalTestCase.Id.ToString();
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "Error saving test case: " + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// PRD生成case批量保存数据到CaseArchive表
        /// </summary>
        /// <param name="entities">CaseArchive数据列表</param>
        /// <param name="projectId">项目ID</param>
        /// <returns>保存结果</returns>
        [HttpPost]
        public async Task<TData<string>> SaveCaseArchive([FromBody] List<CaseArchiveEntity> entities, [FromQuery] long projectId)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 验证输入参数
                if (entities == null || !entities.Any())
                {
                    result.Tag = 0;
                    result.Message = "输入数据列表不能为空";
                    return result;
                }

                if (projectId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "ProjectId不能为空";
                    return result;
                }
                // 批量保存CaseArchive数据
                int successCount = 0;
                // 直接生成FileUploadId (snowflake ID)
                long fileUploadId = IdGeneratorHelper.Instance.GetId();
                foreach (var entity in entities)
                {
                    try
                    {
                        // 设置项目ID
                        entity.ProjectId = projectId;
                        entity.FileUploadId = fileUploadId;
                        // 生成MD5确保唯一性
                        string contentForMd5 = $"{entity.ProjectId}|{entity.TestName}|{entity.ExpectedResult}|{entity.TestCaseDetail}";
                        entity.MD5 = SecurityHelper.MD5Encrypt(contentForMd5);
                        // 保存到CaseArchive表
                        var saveResult = await caseArchiveBLL.SaveForm(entity);
                        if (saveResult.Tag == 1)
                        {
                            successCount++;
                        }
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error($"保存CaseArchive数据失败：{ex.Message}");
                    }
                }
                if (successCount > 0)
                {
                    result.Tag = 1;
                    result.Message = $"成功保存{successCount}条数据";
                    result.Data = fileUploadId.ToString();
                }
                else
                {
                    result.Tag = 0;
                    result.Message = "没有成功保存的数据";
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
        /// 根据TestCaseEntity Id获取case详情，包括CaseArchive和OptimizeInsight数据
        /// </summary>
        /// <param name="testCaseId">TestCaseEntity Id</param>
        /// <returns>包含TestCase、CaseArchive和OptimizeInsight数据的组合对象</returns>
        [HttpGet]
        public async Task<TData<CaseDetailModel>> GetCaseDetailByTestCaseId(long testCaseId)
        {
            TData<CaseDetailModel> result = new TData<CaseDetailModel>();
            try
            {
                // 1. 根据testCaseId查询TestCaseEntity
                var testCaseResult = await testCaseBLL.GetEntity(testCaseId);
                if (testCaseResult.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到TestCaseEntity数据";
                    return result;
                }
                TestCaseEntity testCaseEntity = testCaseResult.Data;

                // 2. 使用TestCaseEntity中的CaseArchiveId查询CaseArchive表
                CaseArchiveEntity caseArchiveEntity = null;
                if (testCaseEntity.CaseArchiveId > 0)
                {
                    var caseArchiveResult = await caseArchiveBLL.GetEntity(testCaseEntity.CaseArchiveId);
                    caseArchiveEntity = caseArchiveResult.Data;
                }

                // 3. 直接使用TestCaseEntity中的CasetempId查询CaseTemp表
                CaseTempEntity caseTempEntity = null;
                long caseTempId = testCaseEntity.CasetempId;
                if (caseTempId > 0)
                {
                    var caseTempResult = await caseTempBLL.GetEntity(caseTempId);
                    caseTempEntity = caseTempResult.Data;
                }

                // 4. 直接使用TestCaseEntity中的CasetempId查询OptimizeInsightEntity表
                OptimizeInsightEntity optimizeInsightEntity = null;
                if (caseTempId > 0)
                {
                    var optimizeInsightList = await optimizeInsightBLL.GetList(new OptimizeInsightListParam { CaseTempId = caseTempId });
                    if (optimizeInsightList.Data != null && optimizeInsightList.Data.Any())
                    {
                        optimizeInsightEntity = optimizeInsightList.Data.First();
                    }
                }

                // 5. 创建组合对象并返回
                var caseDetailModel = new CaseDetailModel
                {
                    TestCase = testCaseEntity,
                    CaseArchive = caseArchiveEntity,
                    CaseTemp = caseTempEntity,
                    OptimizeInsight = optimizeInsightEntity
                };

                result.Tag = 1;
                result.Message = "获取成功";
                result.Data = caseDetailModel;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "获取失败：" + ex.Message;
                result.Data = null;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 案例详情模型，包含TestCase、CaseArchive、CaseTemp和OptimizeInsight数据
        /// </summary>
        public class CaseDetailModel
        {
            /// <summary>
            /// TestCaseEntity数据
            /// </summary>
            public TestCaseEntity TestCase { get; set; }

            /// <summary>
            /// CaseArchiveEntity数据
            /// </summary>
            public CaseArchiveEntity CaseArchive { get; set; }

            /// <summary>
            /// CaseTempEntity数据
            /// </summary>
            public CaseTempEntity CaseTemp { get; set; }

            /// <summary>
            /// OptimizeInsightEntity数据
            /// </summary>
            public OptimizeInsightEntity OptimizeInsight { get; set; }
        }

        /// <summary>
        /// 更新OptimizeBatchLogEntity表中的PreprocessingName字段
        /// </summary>
        /// <param name="batchId">批次ID</param>
        /// <param name="preprocessingName">新的预处理名称</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> UpdateBatchPreprocessingName(long batchId, string preprocessingName)
        {
            TData result = new TData();
            try
            {
                // 参数验证
                if (batchId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "批次ID不能为空";
                    return result;
                }

                if (string.IsNullOrEmpty(preprocessingName))
                {
                    result.Tag = 0;
                    result.Message = "预处理名称不能为空";
                    return result;
                }

                // 获取OptimizeBatchLogEntity数据
                var batchLog = await optimizeBatchLogBLL.GetEntity(batchId);
                if (batchLog.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到该批次的OptimizeBatchLog数据";
                    return result;
                }

                // 更新PreprocessingName字段
                batchLog.Data.PreprocessingName = preprocessingName;
                var updateResult = await optimizeBatchLogBLL.SaveForm(batchLog.Data);
                if (updateResult.Tag != 1)
                {
                    result.Tag = 0;
                    result.Message = "更新PreprocessingName失败：" + updateResult.Message;
                    return result;
                }

                result.Tag = 1;
                result.Message = "更新PreprocessingName成功";
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "操作失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }
    }
}