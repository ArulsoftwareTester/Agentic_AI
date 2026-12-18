using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.DependencyInjection;
using Newtonsoft.Json;
using Newtonsoft.Json.Converters;
using Newtonsoft.Json.Linq;
using NLog.Web.LayoutRenderers;
using NPOI.SS.UserModel;
using NPOI.XSSF.UserModel;
using Pipelines.Sockets.Unofficial.Arenas;
using System;
using System.Collections.Generic;
using System.Data;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.EF.Migrations;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.BreakingChange;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Business.AIMCPPlaywright.Workflow;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-10-22 14:21
    /// 描 述：业务类
    /// </summary>
    public class BreakingChangeBLL
    {
        private readonly BreakingChangeImportHistoryBLL breakingChangeImportHistoryBLL = new BreakingChangeImportHistoryBLL();
        private BreakingChangeService breakingChangeService = new BreakingChangeService();
        private BreakingChangeAndTestCaseMappingService breakingChangeAndTestCaseMappingService = new BreakingChangeAndTestCaseMappingService();
        private TestCaseService testCaseService = new TestCaseService();
        private TestCaseBLL testCaseBLL = new TestCaseBLL();
        /// <summary>
        /// 使用BreakingChange的鉴权key的name
        /// </summary>
        public const string _IdentifyEffectOnBreakingChange = "OneForma_IdentifyEffectOnBreakingChange";
        /// <summary>
        /// 使用BreakingChange的用户名
        /// </summary>
        public const string _identifyEffectOnBreakingChangeUserName = "ai_test@centific.com";
        private AIWorkFlowBLL _aiWorkFlowBLL = new();
        /// <summary>
        /// 调用AI每次testcase分组数量
        /// </summary>
        public const int TeseCaseDataGroupIndex = 5;
        #region 获取数据

        /// <summary>
        /// 查询所有版本号
        /// </summary>
        /// <param name="module"></param>
        /// <returns></returns>
        public async Task<TData<List<VersionListResult>>> GetVersionList(string projectId)
        {
            TData<List<VersionListResult>> obj = new()
            {
                Data = await breakingChangeService.GetVersionList(projectId)
            };
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 查询所有历史版本号
        /// </summary>
        /// <returns></returns>
        public async Task<TData<List<VersionListResult>>> GetHistoryVersionList(string projectId)
        {
            TData<List<VersionListResult>> obj = new()
            {
                Data = new List<VersionListResult>()
            };

            try
            {
                // 查询历史版本数据
                var historyList = await breakingChangeImportHistoryBLL.GetList(new BreakingChangeImportHistoryListParam() { projectId = projectId.ParseToLong() });
                if (historyList.Data != null && historyList.Data.Any())
                {
                    // 提取唯一的版本号，并按版本号排序
                    var versionGroups = historyList.Data
                        .GroupBy(h => h.ReleaseVersion)
                        .Select(g => new VersionListResult
                        {
                            Version = g.Key,
                            batchId = g.First().BatchId?.ToString() ?? string.Empty
                        })
                        .OrderByDescending(v => v.Version) // 按版本号降序排列
                        .ToList();

                    obj.Data = versionGroups;
                    obj.Total = versionGroups.Count;
                }
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "获取历史版本号失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return obj;
        }
        public async Task<TData<List<BreakingChangeEntity>>> GetList(BreakingChangeListParam param)
        {
            TData<List<BreakingChangeEntity>> obj = new TData<List<BreakingChangeEntity>>();
            obj.Data = await breakingChangeService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<BreakingChangeEntity>>> GetPageList(BreakingChangeListParam param, Pagination pagination)
        {
            TData<List<BreakingChangeEntity>> obj = new TData<List<BreakingChangeEntity>>();
            obj.Data = await breakingChangeService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<BreakingChangeEntity>> GetEntity(long id)
        {
            TData<BreakingChangeEntity> obj = new TData<BreakingChangeEntity>();
            obj.Data = await breakingChangeService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        /// <summary>
        /// 查询BreakingChange统计结果
        /// </summary>
        /// <param name="module"></param>
        /// <param name="releaseVersion"></param>
        /// <returns></returns>
        public async Task<TData<BreakingChangeStatisticsResult>> GetBreakingChangeStatistics(string batchId, string releaseVersion)
        {
            TData<BreakingChangeStatisticsResult> obj = new TData<BreakingChangeStatisticsResult>();
            obj.Data = await breakingChangeService.GetBreakingChangeStatistics(batchId, releaseVersion);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        /// <summary>
        /// 上传BreakingChange文件并处理数据（不保存到数据库）
        /// </summary>
        /// <param name="file">Excel文件</param>
        /// <param name="releaseVersion">版本号</param>
        /// <returns>处理后的数据，等待确认导入</returns>
        public async Task<TData<object>> UploadBreakingChange(IFormFile file, string releaseVersion, string projectId)
        {
            TData<object> obj = new TData<object>();
            try
            {
                // 验证文件类型
                if (file == null || file.Length == 0)
                {
                    obj.Message = "请选择要上传的文件";
                    return obj;
                }

                if (!Path.GetExtension(file.FileName).Equals(".xlsx", StringComparison.OrdinalIgnoreCase))
                {
                    obj.Message = "请上传Excel文件(.xlsx格式)";
                    return obj;
                }

                // 处理上传的数据
                int successCount = 0;

                // 创建两个集合用于存储上传的数据
                var breakingChangesList = new List<BreakingChangeEntity>();
                var newFeaturesList = new List<BreakingChangeEntity>();

                // 验证版本号参数
                if (string.IsNullOrEmpty(releaseVersion))
                {
                    obj.Message = "请提供版本号";
                    return obj;
                }

                // 获取当前最高的ReleaseVersion
                string maxVersion = await GetMaxReleaseVersion(projectId);

                // 判断当前版本是否过低
                if (!string.IsNullOrEmpty(maxVersion) && IsVersionLower(releaseVersion, maxVersion))
                {
                    obj.Message = $"上传失败：当前版本 {releaseVersion} 低于系统中已存在的最高版本 {maxVersion}";
                    return obj;
                }

                // 使用NPOI读取Excel文件
                using (var stream = file.OpenReadStream())
                {
                    XSSFWorkbook workbook = new XSSFWorkbook(stream);

                    // 处理每个sheet
                    for (int sheetIndex = 0; sheetIndex < workbook.NumberOfSheets; sheetIndex++)
                    {
                        ISheet sheet = workbook.GetSheetAt(sheetIndex);
                        if (sheet == null || sheet.LastRowNum < 1) continue; // 跳过空sheet

                        // 转换当前sheet为DataTable
                        DataTable dataTable = SheetToDataTable(sheet);
                        if (dataTable == null || dataTable.Rows.Count == 0) continue;

                        // 检查sheet类型并处理数据
                        if (IsBreakingChangesSheet(dataTable))
                        {
                            // 处理Breaking Changes List表
                            var result = await ProcessBreakingChangesSheet(dataTable, breakingChangesList, releaseVersion, projectId);
                            successCount += result;
                        }
                        else if (IsNewFeaturesSheet(dataTable))
                        {
                            // 处理New Feature Description表
                            var result = await ProcessNewFeaturesSheet(dataTable, newFeaturesList, releaseVersion, projectId);
                            successCount += result;
                        }
                    }
                }

                // 在入库前将CompareStatus归零
                await ResetCompareStatus(breakingChangesList, newFeaturesList, releaseVersion);

                // 构建返回数据对象，将BreakingChangeEntity中的ProjectId转换为string类型
                var resultData = new
                {
                    TotalCount = successCount,
                    BreakingChangesList = breakingChangesList.Select(bc => new
                    {
                        Id = bc.Id,
                        ChangeName = bc.ChangeName,
                        ChangeDescription = bc.ChangeDescription,
                        ChangeStatus = bc.ChangeStatus,
                        ReleaseVersion = bc.ReleaseVersion,
                        ChangeID = bc.ChangeID,
                        Module = bc.Module,
                        ChangeType = bc.ChangeType,
                        ChangeTitle = bc.ChangeTitle,
                        CompareStatus = bc.CompareStatus,
                        BatchId = bc.BatchId,
                        ProjectId = bc.ProjectId.ToString(), // 转换为string类型
                        BaseCreateTime = bc.BaseCreateTime,
                        BaseCreatorId = bc.BaseCreatorId,
                        BaseModifyTime = bc.BaseModifyTime,
                        BaseModifierId = bc.BaseModifierId,
                        BaseVersion = bc.BaseVersion
                    }).ToList(),
                    NewFeatureDescriptionList = newFeaturesList.Select(nf => new
                    {
                        Id = nf.Id,
                        ChangeName = nf.ChangeName,
                        ChangeDescription = nf.ChangeDescription,
                        ChangeStatus = nf.ChangeStatus,
                        ReleaseVersion = nf.ReleaseVersion,
                        ChangeID = nf.ChangeID,
                        Module = nf.Module,
                        ChangeType = nf.ChangeType,
                        ChangeTitle = nf.ChangeTitle,
                        CompareStatus = nf.CompareStatus,
                        BatchId = nf.BatchId,
                        ProjectId = nf.ProjectId.ToString(), // 转换为string类型
                        BaseCreateTime = nf.BaseCreateTime,
                        BaseCreatorId = nf.BaseCreatorId,
                        BaseModifyTime = nf.BaseModifyTime,
                        BaseModifierId = nf.BaseModifierId,
                        BaseVersion = nf.BaseVersion
                    }).ToList(),
                    ProjectId = projectId // 确保ProjectId是string类型
                };

                // 不保存到数据库，只返回处理好的数据供前端确认
                obj.Tag = 1;
                obj.Message = $"成功处理{successCount}条BreakingChange记录，等待确认导入";
                obj.Data = resultData;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "上传失败：" + ex.Message;
                LogHelper.Error("上传BreakingChange失败：" + ex.Message);
            }
            return obj;
        }

        /// <summary>
        /// 确认导入BreakingChange数据到数据库
        /// </summary>
        /// <param name="breakingChangesList">Breaking Changes列表</param>
        /// <param name="newFeaturesList">New Features列表</param>
        /// <param name="releaseVersion">版本号</param>
        /// <returns>导入结果</returns>
        public async Task<TData<object>> ConfirmImportBreakingChange(List<BreakingChangeEntity> breakingChangesList, List<BreakingChangeEntity> newFeaturesList, string releaseVersion)
        {
            TData<object> obj = new TData<object>();
            try
            {
                // 验证参数
                if (breakingChangesList == null || newFeaturesList == null || string.IsNullOrEmpty(releaseVersion))
                {
                    obj.Message = "参数不完整";
                    return obj;
                }

                // 生成批次ID（使用时间戳作为批次ID）
                long batchId = DateTime.Now.Ticks;

                // 为breakingChangesList中的每个实体设置批次ID
                foreach (var entity in breakingChangesList)
                {
                    entity.BatchId = batchId;
                }

                // 为newFeaturesList中的每个实体设置批次ID
                foreach (var entity in newFeaturesList)
                {
                    entity.BatchId = batchId;
                }

                // 保存数据到数据库
                await SaveForm(breakingChangesList);
                await SaveForm(newFeaturesList);

                // 保存导入历史记录
                await SaveImportHistory(breakingChangesList, newFeaturesList, releaseVersion, batchId);

                int totalCount = breakingChangesList.Count + newFeaturesList.Count;
                obj.Tag = 1;
                obj.Message = $"成功导入{totalCount}条BreakingChange记录到数据库";
                // 获取ProjectId（使用第一个实体的ProjectId）
                long projectId = 0;
                if (breakingChangesList.Any())
                {
                    projectId = breakingChangesList.First().ProjectId;
                }
                else if (newFeaturesList.Any())
                {
                    projectId = newFeaturesList.First().ProjectId;
                }
                obj.Data = new { TotalCount = totalCount, BatchId = batchId.ToString(), ProjectId = projectId.ToString() };
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "导入失败：" + ex.Message;
                LogHelper.Error("确认导入BreakingChange失败：" + ex.Message);
            }
            return obj;
        }
        #endregion

        #region Roll Back功能

        /// <summary>
        /// Roll Back操作：根据releaseVersion和batchId从历史表查询数据并替换到当前表
        /// </summary>
        /// <param name="releaseVersion">版本号</param>
        /// <param name="batchId">批次ID</param>
        /// <returns>Roll Back结果</returns>
        public async Task<TData<object>> RollBack(string releaseVersion, string batchId)
        {
            TData<object> obj = new TData<object>();
            try
            {
                // 验证参数
                if (string.IsNullOrEmpty(releaseVersion))
                {
                    obj.Message = "请提供版本号";
                    obj.Tag = 0;
                    return obj;
                }

                if (string.IsNullOrEmpty(batchId))
                {
                    obj.Message = "请提供批次ID";
                    obj.Tag = 0;
                    return obj;
                }

                // 调用服务层RollBack方法
                var result = await breakingChangeService.RollBackData(releaseVersion, batchId);

                if (result.Tag == 1)
                {
                    obj.Tag = 1;
                    obj.Message = "Roll Back操作执行成功";
                    obj.Data = new { ReleaseVersion = releaseVersion, BatchId = batchId };
                }
                else
                {
                    obj.Tag = 0;
                    obj.Message = "Roll Back操作执行失败：未找到对应的历史数据或操作过程中出现错误";
                }
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Roll Back操作失败：" + ex.Message;
                LogHelper.Error("Roll Back操作失败：" + ex.Message);
            }
            return obj;
        }

        #endregion

        #region 私有方法
        /// <summary>
        /// 获取当前系统中的最高版本号
        /// </summary>
        /// <returns>最高版本号</returns>
        private async Task<string> GetMaxReleaseVersion(string projectId)
        {
            try
            {
                // 获取所有module的版本列表
                var allModules = await breakingChangeService.GetList(null);
                var distinctModules = allModules.Select(m => m.Module).Distinct();

                string maxVersion = string.Empty;

                foreach (var module in distinctModules)
                {
                    var versionList = await breakingChangeService.GetVersionList(projectId);
                    foreach (var version in versionList)
                    {
                        if (string.IsNullOrEmpty(maxVersion) || IsVersionHigher(version.Version, maxVersion))
                        {
                            maxVersion = version.Version;
                        }
                    }
                }

                return maxVersion;
            }
            catch (Exception ex)
            {
                LogHelper.Error("获取最高版本号失败：" + ex.Message);
                return string.Empty;
            }
        }

        /// <summary>
        /// 比较版本号，判断version1是否高于version2
        /// </summary>
        /// <param name="version1">版本号1</param>
        /// <param name="version2">版本号2</param>
        /// <returns>如果version1高于version2返回true，否则返回false</returns>
        private bool IsVersionHigher(string version1, string version2)
        {
            try
            {
                // 简单的版本号比较逻辑（假设版本号格式为x.y.z）
                var parts1 = version1.Split('.').Select(int.Parse).ToArray();
                var parts2 = version2.Split('.').Select(int.Parse).ToArray();

                for (int i = 0; i < Math.Min(parts1.Length, parts2.Length); i++)
                {
                    if (parts1[i] > parts2[i]) return true;
                    if (parts1[i] < parts2[i]) return false;
                }

                // 如果前面的部分都相同，则长度较长的版本号更高
                return parts1.Length > parts2.Length;
            }
            catch
            {
                // 如果版本号格式不正确，进行字符串比较
                return string.Compare(version1, version2) > 0;
            }
        }

        /// <summary>
        /// 比较版本号，判断version1是否低于version2
        /// </summary>
        /// <param name="version1">版本号1</param>
        /// <param name="version2">版本号2</param>
        /// <returns>如果version1低于version2返回true，否则返回false</returns>
        private bool IsVersionLower(string version1, string version2)
        {
            return !IsVersionHigher(version1, version2) && version1 != version2;
        }

        /// <summary>
        /// 将对应ReleaseVersion+ChangeID的CompareStatus归零
        /// </summary>
        /// <param name="breakingChangesList">Breaking Changes列表</param>
        /// <param name="newFeaturesList">New Features列表</param>
        /// <param name="releaseVersion">版本号</param>
        private async Task ResetCompareStatus(List<BreakingChangeEntity> breakingChangesList, List<BreakingChangeEntity> newFeaturesList, string releaseVersion)
        {
            try
            {
                // 合并所有处理过的记录
                var allEntities = new List<BreakingChangeEntity>();
                allEntities.AddRange(breakingChangesList);
                allEntities.AddRange(newFeaturesList);

                // 为每个实体将CompareStatus归零
                foreach (var entity in allEntities)
                {
                    entity.CompareStatus = null; // 或者设置为默认值
                }

                // 不保存到数据库，只修改内存中的对象状态
            }
            catch (Exception ex)
            {
                LogHelper.Error("重置CompareStatus失败：" + ex.Message);
            }
        }

        /// <summary>
        /// 保存导入历史记录
        /// </summary>
        /// <param name="breakingChangesList">Breaking Changes列表</param>
        /// <param name="newFeaturesList">New Features列表</param>
        /// <param name="releaseVersion">版本号</param>
        /// <param name="batchId">批次id</param>
        private async Task SaveImportHistory(List<BreakingChangeEntity> breakingChangesList, List<BreakingChangeEntity> newFeaturesList, string releaseVersion, long? batchId)
        {
            try
            {
                // 合并所有处理过的记录
                var allEntities = new List<BreakingChangeEntity>();
                allEntities.AddRange(breakingChangesList);
                allEntities.AddRange(newFeaturesList);

                // 为每条记录创建并保存历史记录
                foreach (var entity in allEntities)
                {
                    var historyEntity = new BreakingChangeImportHistoryEntity
                    {
                        ReleaseVersion = releaseVersion,
                        ChangeID = entity.ChangeID,
                        Module = entity.Module,
                        ChangeTitle = entity.ChangeTitle,
                        ChangeDescription = entity.ChangeDescription,
                        ChangeType = entity.ChangeType,
                        CompareStatus = null,
                        BatchId = batchId,
                        ChangeName = entity.ChangeName,
                        ChangeStatus = entity.ChangeStatus,
                        ProjectId = entity.ProjectId
                    };

                    await breakingChangeImportHistoryBLL.SaveForm(historyEntity);
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error("保存BreakingChange导入历史记录失败：" + ex.Message);
            }
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(BreakingChangeEntity entity)
        {
            TData<string> obj = new TData<string>();
            await breakingChangeService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }
        public async Task<TData<List<BreakingChangeEntity>>> SaveForm(List<BreakingChangeEntity> entitys)
        {
            TData<List<BreakingChangeEntity>> obj = new TData<List<BreakingChangeEntity>>();
            await breakingChangeService.SaveForm(entitys);
            obj.Data = entitys;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await breakingChangeService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        /// <summary>
        /// 删除module下该版本号所有BreakingChange
        /// </summary>
        /// <param name="ids"></param>
        /// <returns></returns>
        public async Task<TData> DeleteFormModuleAndVersion(string batchId, string type)
        {
            TData obj = new TData();
            await breakingChangeService.DeleteFormModuleAndVersion(batchId, type);
            obj.Tag = 1;
            return obj;
        }



        /// <summary>
        /// 调用AI 工作流相关 Update相关
        /// </summary>
        /// <returns></returns>
        public async Task<List<BreakingChangeAndTestCaseMappingEntity>> BreakChangeAiFlowOfUpdate(BreakingChangeEntity breakingChangeEntity)
        {
            List<BreakingChangeAndTestCaseMappingEntity> breakingChangeAndTestCaseMappingEntities = [];

            //根据BreakingChange查询到关联的TestCase列表
            List<TestCaseEntity> testCaseEntitys = await GetBreakingChangeAndTestCaseEntity(breakingChangeEntity);

            if (testCaseEntitys.Count > 0)
            {
                // P-WorkflowIoC: resolve orchestrator + ontologyBLL from DI (soft: null = legacy path)
                var orchestrator = GlobalContext.ServiceProvider?.GetService<Workflow.WorkflowOrchestrator>();
                var ontologyBLL = GlobalContext.ServiceProvider?.GetService<OntologyBLL>();

                // P-WorkflowIoC: ontology pre-filter (C# side, hybrid: C# 预筛 + LLM 精判)
                OntologyImpactContext impactContext = null;
                if (ontologyBLL != null)
                {
                    var projectName = await ResolveProjectNameAsync(breakingChangeEntity.ProjectId);
                    if (!string.IsNullOrEmpty(projectName))
                    {
                        var changeText = $"{breakingChangeEntity.ChangeTitle} {breakingChangeEntity.ChangeDescription}";
                        var impactResult = await ontologyBLL.BuildImpactContextAsync(projectName, changeText);
                        if (impactResult.Tag == 1 && impactResult.Data != null)
                        {
                            impactContext = impactResult.Data;
                            LogHelper.Info($"[BreakingChange-Update] Ontology impact context loaded: {impactResult.Message}");
                        }
                    }
                }

                //按照预定的分组数量分组
                var groupingsByIndex = testCaseEntitys
                    .Select((value, index) => new { value, index })
                    .GroupBy(g => g.index / TeseCaseDataGroupIndex)
                    .ToList();

                foreach (var grouping in groupingsByIndex)
                {
                    var groupTestCases = grouping.Select(g => g.value).ToList();

                    // P-WorkflowIoC: try orchestrator dispatch first (new path with ontology injection)
                    if (orchestrator != null)
                    {
                        var ctx = new WorkflowContext
                        {
                            ProjectId = breakingChangeEntity.ProjectId,
                            User = _identifyEffectOnBreakingChangeUserName,
                            ResponseMode = "blocking",
                            Properties =
                            {
                                ["BreakingChangeEntity"] = breakingChangeEntity,
                                ["TestCaseGroup"] = groupTestCases,
                            },
                        };
                        if (impactContext != null)
                        {
                            ctx.Properties["OntologyImpactContext"] = impactContext;
                        }

                        var wfResult = await orchestrator.DispatchAsync(WorkFlowEnum.IdentifyEffectOnBreakingChange, ctx);
                        if (wfResult.Status == WorkflowStatus.Ok && wfResult.Parsed is List<BreakingChangeAndTestCaseMappingEntity> list)
                        {
                            breakingChangeAndTestCaseMappingEntities.AddRange(list);
                            continue; // skip legacy path for this group
                        }

                        // Orchestrator failed — log and fall through to legacy path
                        LogHelper.Warn($"[BreakingChange-Update] Orchestrator dispatch failed (status={wfResult.Status}), falling back to legacy: {wfResult.Message}");
                    }

                    // Legacy path: direct DifyWorkFlowHelper call (preserves exact prior behavior)
                    {
                        var mapList = groupTestCases.Select(s => new { TestCaseId = s.Id.ToString(), breakingChangeEntity.Module, TestCase = s.TestName, TestSteps = s.TestCaseDetail, ExpectResult = s.ExpectedResult }).ToList();
                        var request = new { TestCaseJsonList = mapList };
                        //枚举类转换成string
                        JsonSerializerSettings jsonSerializerSettings = new();
                        jsonSerializerSettings.Converters.Add(item: new StringEnumConverter());
                        string requestBody = JsonConvert.SerializeObject(request, jsonSerializerSettings);
                        //将json转换成base64
                        string requestBodyStr = SecurityHelper.Base64Encoded(requestBody);

                        // 获取BreakChange专用的AIWorkFlowEntity
                        AIWorkFlowEntity aIWorkFlowEntity = await GetAIWorkFlowEntity(breakingChangeEntity.ProjectId);
                        DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);

                        //请求体构建
                        Dictionary<string, string> inputDIC = new()
                            {
                                {"testCaseJsonList", requestBodyStr},
                                {"breakingChangeId",breakingChangeEntity.Id.ToString() },
                                {"changeTitle",breakingChangeEntity.ChangeTitle },
                                {"changeDescription",breakingChangeEntity.ChangeDescription }
                            };
                        var postResult = await difyWorkFlowHelper.CallWorkFlow(new DefyTestCaseWorkFlowRequest()
                        {
                            response_mode = "blocking",
                            user = _identifyEffectOnBreakingChangeUserName,
                            inputs = inputDIC
                        });
                        if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                        {
                            JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                            JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                            if (outputToken != null)
                            {
                                string respJsonStr = SecurityHelper.Base64Decoded(outputToken.ToString());
                                respJsonStr = JObject.Parse(respJsonStr).SelectToken("BreakingChangeAndTestCaseMappingTable")?.ToString();
                                if (!string.IsNullOrWhiteSpace(respJsonStr))
                                {
                                    var breakingChangeAndTestCaseMappingEntitiesDeser = JsonConvert.DeserializeObject<List<BreakingChangeAndTestCaseMappingEntity>>(respJsonStr);
                                    //加上已有的返回结果
                                    breakingChangeAndTestCaseMappingEntities.AddRange(breakingChangeAndTestCaseMappingEntitiesDeser);
                                }
                            }
                        }
                    }
                }
            }
            return breakingChangeAndTestCaseMappingEntities;
        }
        /// <summary>
        /// 调用AI 工作流相关 Add相关
        /// </summary>
        /// <returns></returns>
        public async Task<List<BreakingChangeAndTestCaseMappingOfAdd>> BreakChangeAiFlowOfAdd(BreakingChangeEntity breakingChangeEntity)
        {
            List<BreakingChangeAndTestCaseMappingOfAdd> breakingChangeAndTestCaseMappingEntities = [];

            // P-WorkflowIoC: resolve orchestrator + ontologyBLL from DI
            var orchestrator = GlobalContext.ServiceProvider?.GetService<Workflow.WorkflowOrchestrator>();
            var ontologyBLL = GlobalContext.ServiceProvider?.GetService<OntologyBLL>();

            // P-WorkflowIoC: ontology pre-filter (C# side, hybrid: C# 预筛 + LLM 精判)
            OntologyImpactContext impactContext = null;
            if (ontologyBLL != null)
            {
                var projectName = await ResolveProjectNameAsync(breakingChangeEntity.ProjectId);
                if (!string.IsNullOrEmpty(projectName))
                {
                    var changeText = $"{breakingChangeEntity.ChangeTitle} {breakingChangeEntity.ChangeDescription}";
                    var impactResult = await ontologyBLL.BuildImpactContextAsync(projectName, changeText);
                    if (impactResult.Tag == 1 && impactResult.Data != null)
                    {
                        impactContext = impactResult.Data;
                        LogHelper.Info($"[BreakingChange-Add] Ontology impact context loaded: {impactResult.Message}");
                    }
                }
            }

            // P-WorkflowIoC: try orchestrator dispatch first (new path with ontology injection)
            if (orchestrator != null)
            {
                var ctx = new WorkflowContext
                {
                    ProjectId = breakingChangeEntity.ProjectId,
                    User = _identifyEffectOnBreakingChangeUserName,
                    ResponseMode = "blocking",
                    Properties =
                    {
                        ["BreakingChangeEntity"] = breakingChangeEntity,
                    },
                };
                if (impactContext != null)
                {
                    ctx.Properties["OntologyImpactContext"] = impactContext;
                }

                var wfResult = await orchestrator.DispatchAsync(WorkFlowEnum.GenerateTestCaseFromPRDFile, ctx);
                if (wfResult.Status == WorkflowStatus.Ok && wfResult.Parsed is List<BreakingChangeAndTestCaseMappingOfAdd> list)
                {
                    return list;
                }

                LogHelper.Warn($"[BreakingChange-Add] Orchestrator dispatch failed (status={wfResult.Status}), falling back to legacy: {wfResult.Message}");
            }

            // Legacy path: direct DifyWorkFlowHelper call (preserves exact prior behavior)
            {
                // 获取BreakChange专用的AIWorkFlowEntity
                AIWorkFlowEntity aIWorkFlowEntity = await testCaseBLL.GetAIWorkFlowEntity(breakingChangeEntity.ProjectId, WorkFlowEnum.GenerateTestCaseFromPRDFile);
                DifyWorkFlowHelper difyWorkFlowHelper = new(aIWorkFlowEntity.BaseUrl, aIWorkFlowEntity.ApiKey);

                //调用AI接口，无超时时间限制
                (string Status, string ResponseStr) callWorkFlowResp = await difyWorkFlowHelper.CallWorkFlowWithNoTimeLimit(new
                {
                    user = _identifyEffectOnBreakingChangeUserName,
                    response_mode = "blocking",
                    inputs = new
                    {
                        chapterName = breakingChangeEntity.ChangeTitle,
                        newFeatureDescription = breakingChangeEntity.ChangeDescription,
                        projectId = breakingChangeEntity.ProjectId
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
                        breakingChangeAndTestCaseMappingEntities = JsonConvert.DeserializeObject<List<BreakingChangeAndTestCaseMappingOfAdd>>(testCasesStr);
                    }
                }
            }

            return breakingChangeAndTestCaseMappingEntities;
        }

        /// <summary>
        /// P-WorkflowIoC: resolve project name from ProjectId (for ontology lookup).
        /// OntologyBLL.BuildImpactContextAsync expects projectName (e.g., "oneforma"),
        /// but BreakingChangeEntity only carries ProjectId.
        /// </summary>
        private async Task<string> ResolveProjectNameAsync(long projectId)
        {
            try
            {
                var projectBLL = new ProjectBLL();
                var result = await projectBLL.GetEntity(projectId);
                return result?.Data?.Name;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[BreakingChange] ResolveProjectNameAsync failed for projectId={projectId}: {ex.Message}");
                return null;
            }
        }
        /// <summary>
        /// 将BreakingChangeAndTestCaseMappingOfAdd转换成TestCaseTempEntity
        /// </summary>
        /// <param name="breakingChangeAndTestCaseMappingOfAdds"></param>
        /// <returns></returns>
        public List<TestCaseTempEntity> MapToTestCaseTempEntity(List<BreakingChangeAndTestCaseMappingOfAdd> breakingChangeAndTestCaseMappingOfAdds, BreakingChangeEntity breakingChangeEntity)
        {
            return breakingChangeAndTestCaseMappingOfAdds.Select(s => new TestCaseTempEntity()
            {
                TestId = s.TestCaseID,
                Module = s.Module,
                TestName = s.TestCaseName,
                TestCaseDetail = s.TestSteps,
                Priority = s.Priority.ParseToInt(),
                TestPhase = s.TestPhase,
                ExpectedResult = s.ExpectedResult,
                ReleaseVersion = breakingChangeEntity.ReleaseVersion,
                ProjectId = breakingChangeEntity.ProjectId,
                BrckingChangeId = breakingChangeEntity.Id.Value
            }
            ).ToList();
        }
        #endregion

        #region 私有方法



        /// <summary>
        /// 将Excel Sheet转换为DataTable
        /// </summary>
        public DataTable SheetToDataTable(ISheet sheet)
        {
            DataTable dataTable = new DataTable();

            // 获取第一行作为列名
            IRow headerRow = sheet.GetRow(0);
            if (headerRow == null) return null;

            // 创建列
            for (int j = 0; j < headerRow.LastCellNum; j++)
            {
                ICell cell = headerRow.GetCell(j);
                if (cell != null)
                {
                    string columnName = cell.ToString().Trim();
                    dataTable.Columns.Add(columnName);
                }
                else
                {
                    dataTable.Columns.Add($"Column{j}");
                }
            }

            // 填充数据行
            for (int i = 1; i <= sheet.LastRowNum; i++)
            {
                IRow row = sheet.GetRow(i);
                if (row != null)
                {
                    DataRow dataRow = dataTable.NewRow();
                    bool hasData = false;

                    for (int j = 0; j < headerRow.LastCellNum; j++)
                    {
                        ICell cell = row.GetCell(j);
                        if (cell != null)
                        {
                            dataRow[j] = cell.ToString().Trim();
                            hasData = true;
                        }
                        else
                        {
                            dataRow[j] = string.Empty;
                        }
                    }

                    if (hasData) // 只添加有数据的行
                    {
                        dataTable.Rows.Add(dataRow);
                    }
                }
            }

            return dataTable;
        }

        /// <summary>
        /// 判断是否为Breaking Changes List表
        /// </summary>
        public bool IsBreakingChangesSheet(DataTable dataTable)
        {
            return dataTable.Columns.Contains("Module") &&
                   dataTable.Columns.Contains("Change Title") &&
                   dataTable.Columns.Contains("Change Description");
        }

        /// <summary>
        /// 判断是否为New Feature Description表
        /// </summary>
        public bool IsNewFeaturesSheet(DataTable dataTable)
        {
            return dataTable.Columns.Contains("Chapter Name") &&
                   dataTable.Columns.Contains("New Feature Description");
        }

        /// <summary>
        /// 处理Breaking Changes List表数据
        /// </summary>
        /// <param name="dataTable">数据表</param>
        /// <param name="breakingChangesList">结果列表</param>
        /// <param name="releaseVersion">版本号</param>
        public async Task<int> ProcessBreakingChangesSheet(DataTable dataTable, List<BreakingChangeEntity> breakingChangesList, string releaseVersion, string projectId)
        {
            int count = 0;

            foreach (DataRow row in dataTable.Rows)
            {
                string module = row["Module"].ToString().Trim();
                string changeTitle = row["Change Title"].ToString().Trim();
                string changeDescription = row["Change Description"].ToString().Trim();

                // 验证必填字段
                if (!string.IsNullOrEmpty(changeTitle) && !string.IsNullOrEmpty(module))
                {
                    // 创建BreakingChange实体
                    var entity = new BreakingChangeEntity
                    {
                        Module = module,
                        ChangeTitle = changeTitle,
                        ChangeDescription = changeDescription,
                        ChangeStatus = ChangeStatusEnum.Pending, // 0表示待处理
                        ChangeID = $"BC_{DateTime.Now.ToString("yyyyMMdd")}{(breakingChangesList.Count + 1):000}",
                        ChangeType = "0", //更新
                        ReleaseVersion = releaseVersion, // 设置版本号
                        ProjectId = projectId.ParseToLong()
                    };

                    // 不保存到数据库，直接添加到集合中
                    count++;
                    // 生成一个临时ID用于标识
                    entity.Id = DateTime.Now.Ticks; // 使用时间戳作为临时ID
                    breakingChangesList.Add(entity);
                }
            }

            return count;
        }

        /// <summary>
        /// 处理New Feature Description表数据
        /// </summary>
        /// <param name="dataTable">数据表</param>
        /// <param name="newFeaturesList">结果列表</param>
        /// <param name="releaseVersion">版本号</param>
        public async Task<int> ProcessNewFeaturesSheet(DataTable dataTable, List<BreakingChangeEntity> newFeaturesList, string releaseVersion, string projectId)
        {
            int count = 0;
            foreach (DataRow row in dataTable.Rows)
            {
                string chapterName = row["Chapter Name"].ToString().Trim();
                string newFeatureDescription = row["New Feature Description"].ToString().Trim();
                // 验证必填字段
                if (!string.IsNullOrEmpty(chapterName) && !string.IsNullOrEmpty(newFeatureDescription))
                {
                    // 创建BreakingChange实体 - 将Chapter Name作为Module和Change Title
                    var entity = new BreakingChangeEntity
                    {
                        Module = "", // 设置Module字段（必填）
                        ChangeTitle = "",
                        ChangeName = chapterName, // 设置ChangeName字段
                        ChangeDescription = newFeatureDescription,
                        ChangeStatus = ChangeStatusEnum.Pending, // 使用枚举值而不是数字
                        ChangeType = "2", // 新增
                        ChangeID = "",
                        ReleaseVersion = releaseVersion,// 设置版本号
                        ProjectId = projectId.ParseToLong()
                    };
                    try
                    {
                        // 不保存到数据库，直接添加到集合中
                        count++;
                        // 生成一个临时ID用于标识
                        entity.Id = DateTime.Now.Ticks; // 使用时间戳作为临时ID
                        newFeaturesList.Add(entity);
                    }
                    catch (Exception ex)
                    {
                        // 记录异常信息以便调试
                        LogHelper.Error(ex);
                    }
                }
            }

            return count;
        }

        /// <summary>
        /// 获取BreakingChange专用的AIWorkFlowEntity
        /// </summary>
        /// <returns></returns>
        private async Task<AIWorkFlowEntity> GetAIWorkFlowEntity(long projectId)
        {
            var result = new AIWorkFlowEntity();
            AIWorkFlowListParam aIWorkFlowListParam = new() { ProjectId = projectId, WorkFlowEnum = WorkFlowEnum.IdentifyEffectOnBreakingChange };
            //获取
            var workFlowEntityList = await _aiWorkFlowBLL.GetList(aIWorkFlowListParam);
            if (workFlowEntityList.Data?.Count > 0)
            {

                result = workFlowEntityList.Data.FirstOrDefault();
            }
            return result;
        }
        /// <summary>
        /// 根据BreakingChange查询到关联的TestCase列表
        /// </summary>
        /// <param name="breakingChangeEntity"></param>
        /// <returns></returns>
        private async Task<List<TestCaseEntity>> GetBreakingChangeAndTestCaseEntity(BreakingChangeEntity breakingChangeEntity)
        {
            List<TestCaseEntity> testCaseEntities = [];
            TestCaseListParam testCaseListParam = new()
            {
                Module = breakingChangeEntity.Module
            };
            //根据module查询出所有相关testcase
            testCaseEntities = await testCaseService.GetList(testCaseListParam);
            return testCaseEntities;
        }
        /// <summary>
        /// 下载历史版本数据
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        public async Task<TData<byte[]>> DownloadHistoryData(string releaseVersion, string batchId)
        {
            TData<byte[]> obj = new TData<byte[]>();
            try
            {
                // 验证版本号参数
                if (string.IsNullOrEmpty(releaseVersion))
                {
                    obj.Message = "请提供版本号";
                    obj.Tag = 0;
                    return obj;
                }

                // 构建查询参数
                BreakingChangeListParam param = new BreakingChangeListParam
                {
                    ReleaseVersion = releaseVersion,
                    BatchId = batchId
                };

                // 获取对应版本的数据
                var result = await GetList(param);
                if (result == null || result.Data == null || result.Data.Count == 0)
                {
                    obj.Message = $"未找到版本 {releaseVersion} 的数据";
                    obj.Tag = 0;
                    return obj;
                }

                // 生成Excel文件
                byte[] excelBytes = await GenerateExcel(result.Data);

                obj.Data = excelBytes;
                obj.Message = "下载成功";
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                obj.Message = "生成Excel失败：" + ex.Message;
                obj.Tag = 0;
                LogHelper.Error(ex);
            }
            return obj;
        }

        /// <summary>
        /// 生成Excel文件
        /// </summary>
        /// <param name="dataList">数据列表</param>
        /// <returns>Excel文件字节数组</returns>
        private async Task<byte[]> GenerateExcel(List<BreakingChangeEntity> dataList)
        {
            // 创建工作簿
            XSSFWorkbook workbook = new XSSFWorkbook();

            // 根据ChangeID是否为空分组数据
            var breakingChanges = dataList.Where(item => !string.IsNullOrEmpty(item.ChangeID)).ToList();
            var newFeatures = dataList.Where(item => string.IsNullOrEmpty(item.ChangeID)).ToList();

            // 如果有Breaking Changes数据，创建对应的sheet
            if (breakingChanges.Any())
            {
                ISheet breakingChangeSheet = workbook.CreateSheet("Breaking Changes List");

                // 创建标题行
                IRow breakingChangeHeader = breakingChangeSheet.CreateRow(0);
                breakingChangeHeader.CreateCell(0).SetCellValue("ChangeID");
                breakingChangeHeader.CreateCell(1).SetCellValue("Module");
                breakingChangeHeader.CreateCell(2).SetCellValue("ChangeTitle");
                breakingChangeHeader.CreateCell(3).SetCellValue("ChangeDescription");
                breakingChangeHeader.CreateCell(4).SetCellValue("ChangeStatus");
                breakingChangeHeader.CreateCell(5).SetCellValue("ChangeType");
                breakingChangeHeader.CreateCell(6).SetCellValue("ReleaseVersion");

                // 填充数据
                int bcRowIndex = 1;
                foreach (var item in breakingChanges)
                {
                    IRow row = breakingChangeSheet.CreateRow(bcRowIndex);
                    row.CreateCell(0).SetCellValue(item.ChangeID);
                    row.CreateCell(1).SetCellValue(item.Module);
                    row.CreateCell(2).SetCellValue(item.ChangeTitle);
                    row.CreateCell(3).SetCellValue(item.ChangeDescription);
                    row.CreateCell(4).SetCellValue(GetChangeStatusText(item.ChangeStatus));
                    row.CreateCell(5).SetCellValue(GetChangeTypeText(item.ChangeType));
                    row.CreateCell(6).SetCellValue(item.ReleaseVersion);
                    bcRowIndex++;
                }

                // 自动调整列宽
                for (int i = 0; i < 7; i++)
                {
                    breakingChangeSheet.AutoSizeColumn(i);
                }
            }

            // 如果有New Features数据，创建对应的sheet
            if (newFeatures.Any())
            {
                ISheet newFeatureSheet = workbook.CreateSheet("New Feature Description");

                // 创建标题行
                IRow newFeatureHeader = newFeatureSheet.CreateRow(0);
                newFeatureHeader.CreateCell(0).SetCellValue("Chapter Name");
                newFeatureHeader.CreateCell(1).SetCellValue("New Feature Description");

                // 填充数据
                int nfRowIndex = 1;
                foreach (var item in newFeatures)
                {
                    IRow row = newFeatureSheet.CreateRow(nfRowIndex);
                    row.CreateCell(0).SetCellValue(item.ChangeName);
                    row.CreateCell(1).SetCellValue(item.ChangeDescription);
                    nfRowIndex++;
                }

                // 自动调整列宽
                for (int i = 0; i < 2; i++)
                {
                    newFeatureSheet.AutoSizeColumn(i);
                }
            }

            // 将工作簿转换为字节数组
            using (MemoryStream ms = new MemoryStream())
            {
                workbook.Write(ms);
                return ms.ToArray();
            }
        }

        /// <summary>
        /// 获取变更状态文本
        /// </summary>
        /// <param name="status"></param>
        /// <returns></returns>
        private string GetChangeStatusText(ChangeStatusEnum? status)
        {
            switch (status)
            {
                case ChangeStatusEnum.Pending:
                    return "待处理";
                case ChangeStatusEnum.Processing:
                    return "处理中";
                case ChangeStatusEnum.Completed:
                    return "已完成";
                default:
                    return "未知";
            }
        }

        /// <summary>
        /// 获取变更类型文本
        /// </summary>
        /// <param name="type"></param>
        /// <returns></returns>
        private string GetChangeTypeText(string type)
        {
            switch (type)
            {
                case "0":
                    return "更新";
                case "1":
                    return "删除";
                case "2":
                    return "新增";
                default:
                    return "未知";
            }
        }

        #endregion
    }
}
