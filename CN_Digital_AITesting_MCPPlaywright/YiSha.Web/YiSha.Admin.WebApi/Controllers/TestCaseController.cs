using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Http.HttpResults;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Hosting;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using Pipelines.Sockets.Unofficial.Arenas;
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Model.APIInput.Suite;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.SiteAware;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Model.Result.AIMCPPlaywright.TestGroup;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Web.Code;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class TestCaseController : ControllerBase
    {
        private readonly IConfiguration _configuration;
        private readonly IStepLockProcessor _stepLockProcessor;
        private readonly IBatchLockProcessor _batchLockProcessor;
        private readonly ILockStatusProvider _lockStatusProvider;
        private readonly TestCaseEnqueueService _enqueueService;
        private readonly PreprocessService _preprocessService;
        private readonly RecordingWaiter _recordingWaiter;
        private readonly RecordingCoordinator _recordingCoordinator;

        public TestCaseController(
            IConfiguration configuration,
            IStepLockProcessor stepLockProcessor,
            IBatchLockProcessor batchLockProcessor,
            ILockStatusProvider lockStatusProvider,
            TestCaseEnqueueService enqueueService,
            PreprocessService preprocessService,
            RecordingWaiter recordingWaiter = null,
            RecordingCoordinator recordingCoordinator = null)
        {
            _configuration = configuration;
            _stepLockProcessor = stepLockProcessor;
            _batchLockProcessor = batchLockProcessor;
            _lockStatusProvider = lockStatusProvider;
            _enqueueService = enqueueService ?? throw new ArgumentNullException(nameof(enqueueService));
            _preprocessService = preprocessService ?? throw new ArgumentNullException(nameof(preprocessService));
            _recordingWaiter = recordingWaiter;
            _recordingCoordinator = recordingCoordinator;
        }

        FileUploadBLL fileUploadBLL = new FileUploadBLL();
        TestCasePreProcessBLL testCasePreProcessBLL = new TestCasePreProcessBLL();
        SuiteBLL suiteBLL = new SuiteBLL();
        TestCaseBLL testCaseBLL = new TestCaseBLL();
        LibraryBLL libraryBLL = new LibraryBLL();
        TestCaseRunResultBLL testCaseRunResultBLL = new TestCaseRunResultBLL();
        AccountBLL accountBLL = new AccountBLL();
        AgentAccountSecretBLL agentAccountSecretBLL = new AgentAccountSecretBLL();
        TestCaseCurrentRunningBLL testCaseCurrentRunningBLL = new TestCaseCurrentRunningBLL();
        SuitTestCaseMapBLL suitTestCaseMapBLL = new SuitTestCaseMapBLL();
        AIWorkFlowBLL aiWorkFlowBLL = new AIWorkFlowBLL();
        TestCaseReferenceBLL testCaseReferenceBLL = new TestCaseReferenceBLL();
        BreakingChangeBLL breakingChangeBLL = new BreakingChangeBLL();
        BreakingChangeAndTestCaseMappingBLL bkmapBLL = new BreakingChangeAndTestCaseMappingBLL();
        TestCaseTempBLL testCaseTempBLL = new TestCaseTempBLL();
        TestCaseRunHistoryEntityBLL testCaseRunHistoryBLL = new TestCaseRunHistoryEntityBLL();
        TestCaseRunHistoryEntityService testCaseRunHistoryEntityService = new TestCaseRunHistoryEntityService();
        EnvironmentBLL environmentBLL = new EnvironmentBLL();
        SiteAwareBLL siteAwareBLL = new SiteAwareBLL();
        CaseArchiveBLL caseArchiveBLL = new CaseArchiveBLL();
        OptimizeBatchLogBLL optimizeBatchLogBLL = new OptimizeBatchLogBLL();
        CaseTempBLL caseTempBLL = new CaseTempBLL();
        TestCaseVariableBLL testCaseVariableBLL = new TestCaseVariableBLL();
        DebugInfoBLL debugInfoBLL = new DebugInfoBLL();
        PrecheckRerunBLL precheckRerunBLL = new PrecheckRerunBLL();
        UiDriftBLL uiDriftBLL = new UiDriftBLL();
        /// <summary>
        /// 获取所有测试用例的Module列表（去重并按字母顺序排列）
        /// </summary>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<string>>> GetTestCaseModuleList(string projectId)
        {
            TData<List<string>> result = new TData<List<string>>();
            try
            {
                // 直接使用SQL语句获取不同的Module列表
                var moduleResult = await testCaseBLL.GetDistinctModules(projectId);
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
        /// 获取所有测试用例的 RoleId 列表（去重并按字母顺序排列）。
        /// 用于 /suite 页面 Role 筛选下拉框的选项数据源。
        /// </summary>
        /// <param name="projectId">项目ID（可选，传入时只返回该项目的角色）</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<string>>> GetTestCaseRoleList(string projectId)
        {
            TData<List<string>> result = new TData<List<string>>();
            try
            {
                var roleResult = await testCaseBLL.GetDistinctRoles(projectId);
                if (roleResult.Data != null && roleResult.Data.Any())
                {
                    result.Tag = 1;
                    result.Message = "获取成功";
                    result.Data = roleResult.Data;
                    result.Total = roleResult.Total;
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
        /// （首页）下载导入模板
        /// </summary>
        /// <returns></returns>
        [HttpGet]
        public TData<FileContentResult> DownLoadTemplate()
        {
            var result = FileHelper.DownloadFile("StaticFile/ImportTestCaseTemplate.xlsx", 0);
            return result;
        }

        /// <summary>
        /// 安全地获取测试步骤，处理可能的JSON解析错误
        /// </summary>
        /// <param name="testStepComplete">Base64编码的测试步骤JSON</param>
        /// <returns>格式化后的测试步骤字符串，如"1.步骤1 2.步骤2"</returns>
        private string GetTestSteps(string testStepComplete)
        {
            try
            {
                if (string.IsNullOrEmpty(testStepComplete))
                {
                    return null;
                }

                string decodedJson = testStepComplete;
                if (SecurityHelper.IsBase64String(testStepComplete))
                {
                    decodedJson = SecurityHelper.Base64Decoded(testStepComplete);
                }

                if (string.IsNullOrEmpty(decodedJson))
                {
                    return null;
                }

                TestStepEntity testStepEntity = JsonConvert.DeserializeObject<TestStepEntity>(decodedJson);
                if (testStepEntity?.steps == null || !testStepEntity.steps.Any())
                {
                    return null;
                }

                var stepStrings = testStepEntity.steps
                    .OrderBy(s => s.step_no)
                    .Select(s => $"{s.step_no}.{s.action}");

                return string.Join(" ", stepStrings);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"解析测试步骤JSON失败: {ex.Message}");
                return null;
            }
        }
        /// <summary>
        /// （首页）从Library将Testcase 添加到 Suite
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> AddTestCaseToSuiteFromLibrary(AddTestCaseToSuiteFromLibraryInput input)
        {
            // 结果对象
            var result = new TData<string> { Tag = 1 };
            // 参数验证
            if (input == null || input.TargetSuiteId == null || !input.TargetSuiteId.Any() ||
                input.TestCaseIds == null || !input.TestCaseIds.Any())
            {
                result.Tag = 0;
                result.Message = "Invalid input parameter";
                return result;
            }
            // 处理每个目标套件
            foreach (var suiteId in input.TargetSuiteId)
            {
                // 参数验证：确保suiteId有效
                if (string.IsNullOrEmpty(suiteId))
                {
                    continue; // 跳过无效的套件ID
                }

                // 获取套件实体
                var suiteResult = await suiteBLL.GetEntity(suiteId.ParseToLong());
                if (suiteResult == null || suiteResult.Data == null)
                {
                    continue; // 跳过不存在的套件
                }
                var suite = suiteResult.Data;
                // 验证套件的有效性，避免处理和保存异常数据
                if (suite.ProjectId <= 0 || string.IsNullOrEmpty(suite.Name?.Trim()))
                {
                    LogHelper.Error($"尝试更新无效套件(ID:{suiteId})：ProjectId={suite.ProjectId}, Name={(suite.Name == null ? "null" : suite.Name)}");
                    continue; // 跳过ProjectId无效或Name为空的套件
                }
                // 将套件中已有的测试用例ID转为HashSet，提高查找效率
                var existingTestCaseIds = new HashSet<string>(
                    string.IsNullOrEmpty(suite.TestCaseIds) ?
                    Array.Empty<string>() :
                    suite.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries)
                );
                // 找出需要添加的测试用例ID（排除已存在的）
                var testCaseIdsToAdd = input.TestCaseIds
                    .Where(id => !string.IsNullOrEmpty(id) && !existingTestCaseIds.Contains(id))
                    .ToList();

                // 如果没有需要添加的测试用例，跳过
                if (!testCaseIdsToAdd.Any())
                {
                    continue;
                }
                // 更新套件的TestCaseIds
                if (string.IsNullOrEmpty(suite.TestCaseIds))
                {
                    suite.TestCaseIds = string.Join(",", testCaseIdsToAdd);
                }
                else
                {
                    suite.TestCaseIds += "," + string.Join(",", testCaseIdsToAdd);
                }
                // 再次确保套件数据有效，然后保存更新
                if (suite.ProjectId > 0 && !string.IsNullOrEmpty(suite.Name?.Trim()))
                {
                    await suiteBLL.SaveForm(suite);
                }
                else
                {
                    LogHelper.Error($"更新前检测到套件(ID:{suiteId})数据无效：ProjectId={suite.ProjectId}, Name={(suite.Name == null ? "null" : suite.Name)}");
                }

                // P-Fix-BatchRole (2026-07-26): Update each test case's RoleId
                // when a Role is specified. This ensures the role is applied to
                // every case, not just the suite.
                if (!string.IsNullOrWhiteSpace(input.RoleId))
                {
                    foreach (var tcId in testCaseIdsToAdd)
                    {
                        if (long.TryParse(tcId, out long tcIdLong))
                        {
                            var tcResult = await testCaseBLL.GetEntity(tcIdLong);
                            if (tcResult?.Data != null)
                            {
                                tcResult.Data.RoleId = input.RoleId.Trim();
                                await testCaseBLL.SaveForm(tcResult.Data);
                            }
                        }
                    }
                    LogHelper.Info($"[AddTestCaseToSuiteFromLibrary] Updated RoleId={input.RoleId} for {testCaseIdsToAdd.Count} test cases in suite {suiteId}");
                }
            }
            return result;
        }

        /// <summary>
        /// （首页）导入界面 调整单个testcase 内容
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> UpdatePrePorcessTestCase(TestCasePreProcessEntity entity)
        {
            var result = await testCasePreProcessBLL.SaveForm(entity);
            return result;
        }

        /// <summary>
        /// 上传测试用例文件并将数据写入CaseArchiveEntity表
        /// </summary>
        /// <param name="file"></param>
        /// <param name="projectId"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<CaseArchiveEntity>>> UploadTestCaseToArchive(IFormFile file, [FromForm] long projectId)
        {
            TData<List<CaseArchiveEntity>> result = new TData<List<CaseArchiveEntity>>();
            TData<string> UploadFileobj = await FileHelper.UploadFile(10, file);
            if (UploadFileobj.Tag == 1)
            {
                var SaveFileObj = await fileUploadBLL.SaveForm(new FileUploadEntity() { OriginalFileName = UploadFileobj.Message, FilePath = UploadFileobj.Data, ProjectId = projectId });

                // 读取文件内容
                var FileDataList = new ExcelHelper<CaseArchiveEntity>().ImportFromExcel(UploadFileobj.Data);
                if (FileDataList != null && FileDataList.Any())
                {
                    // 检查导入数据是否超过最大限制
                    int maxImportLimit = GlobalContext.TestingCopilotConfig.MaxImportRecordLimit;
                    if (FileDataList.Count > maxImportLimit)
                    {
                        result.Tag = 0;
                        result.Message = $"导入数据超过最大限制！最大允许导入{maxImportLimit}条记录，当前导入{FileDataList.Count}条记录。";
                        return result;
                    }

                    foreach (var d in FileDataList)
                    {
                        if (string.IsNullOrEmpty(d.TestCaseDetail))
                        {
                            continue;
                        }
                        // 设置ProjectId
                        d.ProjectId = projectId;
                        // 使用ProjectId、TestName、ExpectedResult和TestCaseDetail生成MD5，确保唯一性计算准确
                        string contentForMd5 = $"{d.ProjectId}|{d.TestName}|{d.ExpectedResult}|{d.TestCaseDetail}";
                        d.MD5 = SecurityHelper.MD5Encrypt(contentForMd5);
                        d.FileUploadId = SaveFileObj.Data.ParseToLong();
                        // 保存到CaseArchive表
                        await caseArchiveBLL.SaveForm(d);
                    }

                    // 获取保存后的所有数据
                    var ReGetTestCaseList = await caseArchiveBLL.GetList(new CaseArchiveListParam { FileUploadId = SaveFileObj.Data.ParseToLong() });
                    result.Data = ReGetTestCaseList.Data;
                    result.Tag = 1;
                }
                else
                {
                    result.Tag = 0;
                    result.Message = "未读到任何数据！";
                }
            }
            else
            {
                result.Tag = 0;
                result.Message = UploadFileobj.Message;
            }
            return result;
        }

        /// <summary>
        /// （首页）确认预处理测试用例
        /// </summary>
        /// <param name="ProjectId"></param>
        /// <param name="FileUploadId"></param>
        /// <param name="TestAccountId"></param>
        /// <param name="PreprocessingName"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> MakeSurePreProcessTestCase(string ProjectId, string FileUploadId, string TestAccountId, string PreprocessingName)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 1. 从CaseArchive查询原始测试用例
                var caseArchiveList = await caseArchiveBLL.GetList(new CaseArchiveListParam { FileUploadId = FileUploadId.ParseToLong() });
                if (caseArchiveList.Data == null || !caseArchiveList.Data.Any())
                {
                    result.Tag = 0;
                    result.Message = "未找到原始测试用例";
                    return result;
                }

                // 2. 创建并插入批次记录
                var batchLogEntity = new OptimizeBatchLogEntity
                {
                    ProjectId = ProjectId.ParseToLong(),
                    UserName = "admin", // 可以从当前登录用户获取
                    Status = OptimizeBatchLogStatusEnum.Inprogress,
                    PreprocessingName = PreprocessingName,
                };
                var batchResult = await optimizeBatchLogBLL.SaveForm(batchLogEntity);
                long batchId = batchResult.Data.ParseToLong();
                if (batchId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "创建批次记录失败";
                    return result;
                }

                // 3. 更新CaseArchive表中的OptimizeBatchLogId字段
                foreach (var archiveEntity in caseArchiveList.Data)
                {
                    archiveEntity.OptimizeBatchLogId = batchId;
                    await caseArchiveBLL.SaveForm(archiveEntity);
                }

                // 4. 将原始测试用例插入CaseTemp，并标记相关批次id，以及将状态设置为New
                List<CaseTempEntity> tempEntities = new List<CaseTempEntity>();
                foreach (var archiveEntity in caseArchiveList.Data)
                {
                    var tempEntity = new CaseTempEntity
                    {
                        ProjectId = archiveEntity.ProjectId ?? 0,
                        FileUploadId = archiveEntity.FileUploadId ?? 0,
                        TestId = archiveEntity.TestId,
                        TestName = archiveEntity.TestName,
                        TestCaseDetail = archiveEntity.TestCaseDetail,
                        Module = archiveEntity.Module,
                        Priority = archiveEntity.Priority ?? 0,
                        ExpectedResult = archiveEntity.ExpectedResult,
                        Preconditions = archiveEntity.Preconditions,
                        RoleId = archiveEntity.RoleId,
                        Status = CaseTempStatusEnum.New,// 设置状态为New
                        OptimizeBatchLogId = batchId,
                        CaseArchiveId = archiveEntity.Id.ParseToLong()
                    };
                    tempEntities.Add(tempEntity);
                }

                // 批量保存到CaseTemp表
                foreach (var tempEntity in tempEntities)
                {
                    await caseTempBLL.SaveForm(tempEntity);
                }

                result.Tag = 1;
                result.Message = "预处理成功";
                result.Data = batchId.ToString();
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "预处理失败：" + ex.Message;
                LogHelper.Error($"MakeSurePreProcessTestCase异常: {ex.Message}", ex);
            }
            return result;
        }
        /// <summary>
        /// （首页）通过文件上传TestCase 文件需要包含以下列头，导入时会根据ProjectId、TestName、ExpectedResult、TestCaseDetail进行去重
        /// </summary>
        /// <param name="file"></param>
        /// <param name="projectId"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<TestCasePreProcessEntity>>> UploadTestCase(IFormFile file, [FromForm] long projectId)
        {
            TData<List<TestCasePreProcessEntity>> result = new TData<List<TestCasePreProcessEntity>>();
            TData<string> UploadFileobj = await FileHelper.UploadFile(10, file);
            if (UploadFileobj.Tag == 1)
            {
                var SaveFileObj = await fileUploadBLL.SaveForm(new FileUploadEntity() { OriginalFileName = UploadFileobj.Message, FilePath = UploadFileobj.Data, ProjectId = projectId });

                // 读取文件内容
                var FileDataList = new ExcelHelper<TestCasePreProcessEntity>().ImportFromExcel(UploadFileobj.Data);
                if (FileDataList != null && FileDataList.Any())
                {
                    foreach (var d in FileDataList)
                    {
                        if (string.IsNullOrEmpty(d.TestCaseDetail) || string.IsNullOrEmpty(d.Module))
                        {
                            continue;
                        }
                        // 设置ProjectId
                        d.ProjectId = projectId;
                        // 使用ProjectId、TestName、ExpectedResult和TestCaseDetail生成MD5，确保唯一性计算准确
                        string contentForMd5 = $"{d.ProjectId}|{d.TestName}|{d.ExpectedResult}|{d.TestCaseDetail}";
                        d.MD5 = SecurityHelper.MD5Encrypt(contentForMd5);
                        d.FileUploadId = SaveFileObj.Data.ParseToLong();
                        var SaveTestCasePreObj = await testCasePreProcessBLL.SaveForm(d);
                    }

                    //更新重复的数据
                    await testCasePreProcessBLL.CheckIsRepeated(SaveFileObj.Data.ParseToLong());
                    var ReGetTestCaseList = await testCasePreProcessBLL.GetList(new TestCasePreProcessListParam { FileUploadId = SaveFileObj.Data.ParseToLong() });
                    result.Data = ReGetTestCaseList.Data;
                    result.Tag = 1;
                }
                else
                {
                    result.Tag = 0;
                    result.Message = "未读到任何数据！";
                }
            }
            else
            {
                result.Tag = 0;
                result.Message = UploadFileobj.Message;
            }
            return result;
        }

        /// <summary>
        /// （首页）确认导入当前case数据
        /// </summary>
        /// <param name="ProjectId"></param>
        /// <param name="FileUploadId"></param>
        /// <param name="TestAccountId"></param>
        /// <param name="LibraryId"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> MakeSureImportBatchTestCase(string ProjectId, string FileUploadId, string TestAccountId, string LibraryId)
        {
            try
            {
                if (string.IsNullOrEmpty(ProjectId) || !long.TryParse(ProjectId, out long projectIdLong))
                {
                    return new TData<string> { Tag = 0, Message = "ProjectId 无效" };
                }

                if (string.IsNullOrEmpty(FileUploadId) || !long.TryParse(FileUploadId, out long fileUploadIdLong))
                {
                    return new TData<string> { Tag = 0, Message = "FileUploadId 无效" };
                }

                var fileEntity = await fileUploadBLL.GetEntity(fileUploadIdLong);
                if (fileEntity == null || fileEntity.Data == null)
                {
                    return new TData<string> { Tag = 0, Message = "File Upload Id 无效" };
                }

                var casePreProcessList = await testCasePreProcessBLL.GetList(new TestCasePreProcessListParam { FileUploadId = fileUploadIdLong });
                if (casePreProcessList.Data == null || !casePreProcessList.Data.Any())
                {
                    return new TData<string> { Tag = 0, Message = "没有找到测试用例数据" };
                }

                var modules = casePreProcessList.Data
                    .Where(c => !string.IsNullOrEmpty(c.Module))
                    .Select(c => c.Module)
                    .Distinct()
                    .ToList();

                if (modules.Count == 0)
                {
                    return new TData<string> { Tag = 0, Message = "没有找到有效的Module数据" };
                }

                var moduleToLibraryMap = await BuildModuleToLibraryMapAsync(modules, ProjectId, LibraryId);
                if (moduleToLibraryMap.Count == 0)
                {
                    return new TData<string> { Tag = 0, Message = "没有找到有效的Module数据" };
                }

                await testCasePreProcessBLL.CheckIsRepeated(fileUploadIdLong);

                var result = await testCasePreProcessBLL.MakeSureImportBatchTestCase(fileUploadIdLong, moduleToLibraryMap, projectIdLong, 0);
                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error(ex);
                return new TData<string> { Tag = 0, Message = $"导入测试用例失败：{ex.Message}" };
            }
        }

        private async Task<Dictionary<string, long>> BuildModuleToLibraryMapAsync(List<string> modules, string projectId, string libraryId)
        {
            var moduleToLibraryMap = new Dictionary<string, long>();

            if (!string.IsNullOrEmpty(libraryId) && long.TryParse(libraryId, out long libraryIdLong))
            {
                var libraryEntity = await libraryBLL.GetEntity(libraryIdLong);
                if (libraryEntity == null || libraryEntity.Data == null)
                {
                    return moduleToLibraryMap;
                }

                foreach (var module in modules)
                {
                    moduleToLibraryMap[module] = libraryIdLong;
                }
            }
            else
            {
                var libraryListParam = new LibraryListParam { ProjectId = projectId };
                var allLibraries = await libraryBLL.GetList(libraryListParam);
                var libraryMap = allLibraries.Data
                    .Where(l => modules.Contains(l.Name))
                    .ToDictionary(l => l.Name, l => l.Id.Value);

                foreach (var module in modules)
                {
                    if (libraryMap.TryGetValue(module, out long existingLibraryId))
                    {
                        moduleToLibraryMap[module] = existingLibraryId;
                    }
                    else
                    {
                        var libraryEntity = await libraryBLL.SaveForm(new LibraryEntity { ProjectId = projectId.ParseToLong(), Name = module, AccountId = 0 });
                        moduleToLibraryMap[module] = libraryEntity.Data.ParseToLong();
                    }
                }
            }

            return moduleToLibraryMap;
        }

        /// <summary>
        /// （Suit页面）删除test case
        /// </summary>
        /// <param name="TestCaseId"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteTestCase(string TestCaseId)
        {
            if (string.IsNullOrEmpty(TestCaseId))
            {
                return new TData { Tag = 0, Message = "TestCaseId cannot be empty" };
            }

            long testCaseIdLong = TestCaseId.ParseToLong();
            if (testCaseIdLong <= 0)
            {
                return new TData { Tag = 0, Message = "Invalid TestCaseId" };
            }

            var currentRunning = await testCaseCurrentRunningBLL.GetList(
                new TestCaseCurrentRunningListParam { TestCaseId = testCaseIdLong });
            if (currentRunning?.Data != null && currentRunning.Data.Count > 0)
            {
                return new TData { Tag = 0, Message = "Cannot delete a test case that is currently running" };
            }

            var suiteList = await suiteBLL.GetList(new SuiteListParam());
            if (suiteList?.Data != null)
            {
                foreach (var suite in suiteList.Data)
                {
                    if (string.IsNullOrEmpty(suite.TestCaseIds)) continue;

                    var idSet = suite.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries)
                        .Select(id => id.Trim())
                        .ToHashSet();

                    if (idSet.Contains(TestCaseId))
                    {
                        idSet.Remove(TestCaseId);
                        suite.TestCaseIds = string.Join(",", idSet);
                        await suiteBLL.SaveForm(suite);
                    }
                }
            }

            try
            {
                var variables = await testCaseVariableBLL.GetByTestCaseId(testCaseIdLong);
                if (variables?.Data != null)
                {
                    foreach (var v in variables.Data)
                    {
                        await testCaseVariableBLL.DeleteForm(v.Id.ParseToString());
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"Failed to cleanup variables for TestCaseId={TestCaseId}: {ex.Message}", ex);
            }

            try
            {
                await _batchLockProcessor.UnlockAllAsync(testCaseIdLong, string.Empty);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"Failed to cleanup lock records for TestCaseId={TestCaseId}: {ex.Message}", ex);
            }

            try
            {
                await testCaseCurrentRunningBLL.DeleteByTestCaseId(testCaseIdLong, string.Empty);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"Failed to cleanup current running for TestCaseId={TestCaseId}: {ex.Message}", ex);
            }

            var result = await testCaseBLL.DeleteForm(TestCaseId);
            return result;
        }

        /// <summary>
        /// （Library页面）获取testcase 列表
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<TestCaseModel>>> GetTestCasePageList(TestCaseListParam input)
        {
            if (!string.IsNullOrEmpty(input.SuiteId))
            {
                var suitEntity = await suiteBLL.GetEntity(input.SuiteId.ParseToLong());
                if (suitEntity.Data == null)
                {
                    return new TData<List<TestCaseModel>>() { Tag = 0, Message = "无效的套件ID" };
                }
                var suitTestCaseList = suitEntity.Data.TestCaseIds.Split(",", StringSplitOptions.RemoveEmptyEntries).ToList();
                if (input.TestCaseIds != null && input.TestCaseIds.Any())
                {
                    input.TestCaseIds.AddRange(suitTestCaseList);
                    input.TestCaseIds = input.TestCaseIds.Distinct().ToList();
                }
                else
                {
                    input.TestCaseIds = suitTestCaseList;
                }
            }

            CompareStatusEnum? mapType = ResolveMapType(input.MapType);
            var breakingChangeIds = await ResolveBreakingChangeIdsAsync(input.Version);
            var bkmapList = await ResolveBreakingChangeMappingsAsync(breakingChangeIds, mapType);
            input = ApplyBreakingChangeFilterToInput(input, bkmapList, input.Version);

            var testCaseTempList = await ResolveTempTestCasesAsync(breakingChangeIds, mapType);

            var result = await testCaseBLL.GetPageList(input, (Pagination)input);

            var bkMapByTestCaseId = BuildBkMapByTestCaseId(bkmapList);
            if (mapType.HasValue && mapType == CompareStatusEnum.Add && result?.Data != null)
            {
                result.Data = new List<TestCaseEntity>();
            }

            var bkMapByTestId = BuildBkMapByTestId(result.Data, bkmapList);

            var models = await BuildTestCaseModelsAsync(result, bkMapByTestCaseId, bkMapByTestId, testCaseTempList, breakingChangeIds, input);

            var validTestCaseIds = models.Where(m => m.LongId > 0).Select(m => m.LongId).ToList();
            long? envId = !string.IsNullOrEmpty(input.EnvironmentId) ? input.EnvironmentId.ParseToLong() : null;
            long? suiteId = !string.IsNullOrEmpty(input.SuiteId) ? input.SuiteId.ParseToLong() : null;
            var displayStatusDict = await testCaseRunHistoryEntityService.GetDisplayStatusBatch(validTestCaseIds, envId, suiteId);
            foreach (var model in models)
            {
                if (model.LongId > 0 && displayStatusDict.TryGetValue(model.LongId, out var displayStatus))
                {
                    model.RunHistoryId = displayStatus.Id ?? 0;
                    model.RunResult = (TestCaseRunResult)displayStatus.RunResult;
                    model.RunStatus = (TestCaseRunStatus)displayStatus.RunStatus;
                    model.IsMonitor = displayStatus.IsMonitor;
                    model.StartRunTime = displayStatus.StartRunTime;
                    model.EndRunTime = displayStatus.EndRunTime;
                    model.ScreenName = displayStatus.ScreenName.HasValue ? (ScreenNameEnum)displayStatus.ScreenName.Value : null;
                    model.PostResult = displayStatus.PostResult;
                }
            }

            if (string.IsNullOrEmpty(input.Version) && models.Count > 0)
            {
                models = DeduplicateByTestId(models);
            }

            if (!string.IsNullOrEmpty(input.testCaseId))
            {
                models = models.Where(e => e.TestId.Contains(input.testCaseId)).ToList();
            }
            return new TData<List<TestCaseModel>>
            {
                Tag = result.Tag,
                Message = result.Message,
                Data = models,
                Total = result.Total
            };
        }

        private CompareStatusEnum? ResolveMapType(string mapTypeStr)
        {
            if (!string.IsNullOrEmpty(mapTypeStr))
            {
                if (System.Enum.TryParse<CompareStatusEnum>(mapTypeStr, out var parsedMapType))
                {
                    return parsedMapType;
                }
            }
            return null;
        }

        private async Task<List<string>> ResolveBreakingChangeIdsAsync(string version)
        {
            if (!string.IsNullOrEmpty(version))
            {
                var breakingChangeListParam = new BreakingChangeListParam { ReleaseVersion = version };
                var breakingChangeList = await breakingChangeBLL.GetList(breakingChangeListParam);
                return breakingChangeList.Data
                    .Where(x => x is { Id: > 0 })
                    .Select(x => x.Id.ToString())
                    .ToList() ?? [];
            }
            else
            {
                var breakingChangeListParam = new BreakingChangeListParam();
                var breakingChangeList = await breakingChangeBLL.GetList(breakingChangeListParam);
                return breakingChangeList.Data
                    .Where(x => x is { Id: > 0, ReleaseVersion: not null })
                    .GroupBy(x => x.ReleaseVersion)
                    .Select(g => g.First().Id.ToString())
                    .ToList() ?? [];
            }
        }

        private async Task<TData<List<BreakingChangeAndTestCaseMappingEntity>>> ResolveBreakingChangeMappingsAsync(List<string> breakingChangeIds, CompareStatusEnum? mapType)
        {
            var bkmapList = await bkmapBLL.GetList(new BreakingChangeAndTestCaseMappingListParam());

            if (breakingChangeIds.Any() && bkmapList?.Data != null)
            {
                bkmapList.Data = bkmapList.Data.Where(x => breakingChangeIds.Contains(x.BreakingChangeID.ToString())).ToList();
            }

            if (mapType.HasValue && bkmapList?.Data != null)
            {
                if (mapType == CompareStatusEnum.Update || mapType == CompareStatusEnum.Delete)
                {
                    bkmapList.Data = bkmapList.Data.Where(x => x.Type == mapType.Value).ToList();
                }
                else if (mapType == CompareStatusEnum.Add)
                {
                    bkmapList.Data = new List<BreakingChangeAndTestCaseMappingEntity>();
                }
            }

            return bkmapList;
        }

        private TestCaseListParam ApplyBreakingChangeFilterToInput(TestCaseListParam input, TData<List<BreakingChangeAndTestCaseMappingEntity>> bkmapList, string version)
        {
            if (string.IsNullOrEmpty(version))
            {
                return input;
            }

            var associatedTestCaseIds = bkmapList?.Data
                .Where(x => x.TestCaseID > 0)
                .Select(x => x.TestCaseID.ToString())
                .ToList() ?? new List<string>();

            if (associatedTestCaseIds.Any())
            {
                if (input.TestCaseIds != null && input.TestCaseIds.Any())
                {
                    var existingIds = new HashSet<string>(input.TestCaseIds);
                    var filteredIds = associatedTestCaseIds.Where(id => existingIds.Contains(id)).ToList();
                    input.TestCaseIds = filteredIds;
                }
                else
                {
                    input.TestCaseIds = associatedTestCaseIds;
                }
            }

            return input;
        }

        private async Task<TData<List<TestCaseTempEntity>>> ResolveTempTestCasesAsync(List<string> breakingChangeIds, CompareStatusEnum? mapType)
        {
            var testCaseTempList = await testCaseTempBLL.GetList(new TestCaseTempListParam());
            if (breakingChangeIds.Any() && testCaseTempList?.Data != null)
            {
                var breakingChangeIdsLong = breakingChangeIds.Select(long.Parse).ToList();
                testCaseTempList.Data = testCaseTempList.Data.Where(x => breakingChangeIdsLong.Contains(x.BrckingChangeId)).ToList();
            }

            if (mapType.HasValue && testCaseTempList?.Data != null)
            {
                if (mapType != CompareStatusEnum.Add)
                {
                    testCaseTempList.Data = new List<TestCaseTempEntity>();
                }
            }

            return testCaseTempList;
        }

        private Dictionary<long, BreakingChangeAndTestCaseMappingEntity> BuildBkMapByTestCaseId(TData<List<BreakingChangeAndTestCaseMappingEntity>> bkmapList)
        {
            var bkMapByTestCaseId = new Dictionary<long, BreakingChangeAndTestCaseMappingEntity>();
            if (bkmapList?.Data != null)
            {
                foreach (var entity in bkmapList.Data.Where(e => e.TestCaseID > 0))
                {
                    if (!bkMapByTestCaseId.ContainsKey(entity.TestCaseID))
                    {
                        bkMapByTestCaseId[entity.TestCaseID] = entity;
                    }
                }
            }
            return bkMapByTestCaseId;
        }

        private Dictionary<string, BreakingChangeAndTestCaseMappingEntity> BuildBkMapByTestId(List<TestCaseEntity> resultData, TData<List<BreakingChangeAndTestCaseMappingEntity>> bkmapList)
        {
            var bkMapByTestId = new Dictionary<string, BreakingChangeAndTestCaseMappingEntity>();
            if (resultData != null && resultData.Any() && bkmapList?.Data != null)
            {
                foreach (var item in resultData)
                {
                    if (!string.IsNullOrEmpty(item.TestId))
                    {
                        var matchingMap = bkmapList.Data.FirstOrDefault(m => item.Id.HasValue && m.TestCaseID == item.Id.Value);
                        if (matchingMap != null)
                        {
                            if (!bkMapByTestId.ContainsKey(item.TestId))
                            {
                                bkMapByTestId[item.TestId] = matchingMap;
                            }
                        }
                    }
                }
            }
            return bkMapByTestId;
        }

        private async Task<List<TestCaseModel>> BuildTestCaseModelsAsync(
            TData<List<TestCaseEntity>> result,
            Dictionary<long, BreakingChangeAndTestCaseMappingEntity> bkMapByTestCaseId,
            Dictionary<string, BreakingChangeAndTestCaseMappingEntity> bkMapByTestId,
            TData<List<TestCaseTempEntity>> testCaseTempList,
            List<string> breakingChangeIds,
            TestCaseListParam input)
        {
            var formalTestCases = new List<TestCaseModel>();
            var tempTestCases = new List<TestCaseModel>();
            var suiteNamesByTestCaseId = new Dictionary<string, string>();

            if (result.Data != null && result.Data.Any())
            {
                var allTestCaseIds = result.Data.Select(item => item.Id.ToString()).ToList();
                var suiteResult = await suiteBLL.GetList(new SuiteListParam { TestCaseIds = string.Join(",", allTestCaseIds) });
                suiteNamesByTestCaseId = CreateSuiteNamesMapping(suiteResult?.Data ?? new List<SuiteEntity>());

                foreach (var item in result.Data)
                {
                    bkMapByTestCaseId.TryGetValue(item.Id.Value, out var bkMap);
                    suiteNamesByTestCaseId.TryGetValue(item.Id.ToString(), out var suiteNames);
                    var model = MapToTestCaseModel(item, suiteNames ?? string.Empty, bkMap);
                    formalTestCases.Add(model);
                }
            }

            if (testCaseTempList != null && testCaseTempList.Data != null && testCaseTempList.Data.Any())
            {
                var filteredTempList = !string.IsNullOrEmpty(input.Version)
                    ? testCaseTempList.Data.Where(x =>
                        !string.IsNullOrEmpty(x.ReleaseVersion) &&
                        x.ReleaseVersion.Contains(input.Version) &&
                        breakingChangeIds.Any() &&
                        breakingChangeIds.Contains(x.BrckingChangeId.ToString())
                      ).ToList()
                    : testCaseTempList.Data;

                foreach (var tempItem in filteredTempList)
                {
                    BreakingChangeAndTestCaseMappingEntity matchingBkMap = null;

                    if (!string.IsNullOrEmpty(tempItem.TestId) && bkMapByTestId.TryGetValue(tempItem.TestId, out matchingBkMap))
                    {
                    }
                    else if (breakingChangeIds.Any())
                    {
                        matchingBkMap = new BreakingChangeAndTestCaseMappingEntity
                        {
                            BreakingChangeID = tempItem.BrckingChangeId,
                            Type = CompareStatusEnum.Add
                        };
                    }

                    if (matchingBkMap != null)
                    {
                        string tempSuiteNames = string.Empty;
                        if (!string.IsNullOrEmpty(tempItem.TestId))
                        {
                            var formalTestCase = result.Data?.FirstOrDefault(f => f.TestId == tempItem.TestId);
                            if (formalTestCase != null && formalTestCase.Id.HasValue)
                            {
                                suiteNamesByTestCaseId.TryGetValue(formalTestCase.Id.Value.ToString(), out tempSuiteNames);
                            }
                        }
                        tempTestCases.Add(MapToTempTestCaseModel(tempItem, matchingBkMap, tempSuiteNames ?? string.Empty));
                    }
                }
            }

            var models = new List<TestCaseModel>();
            models.AddRange(tempTestCases);
            models.AddRange(formalTestCases);
            return models;
        }

        private List<TestCaseModel> DeduplicateByTestId(List<TestCaseModel> models)
        {
            var uniqueModels = new Dictionary<string, TestCaseModel>();
            foreach (var model in models)
            {
                var key = !string.IsNullOrEmpty(model.Id) ? model.TestId : (model.Id?.ToString() ?? Guid.NewGuid().ToString());
                if (!uniqueModels.ContainsKey(key))
                {
                    uniqueModels[key] = model;
                }
            }
            return uniqueModels.Values.ToList();
        }

        /// <summary>
        /// （Suit页面）获取testcase 列表,增加环境Id入参
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TestGroupTestCaseResult> GetSuiteTestCasePageList(TestCaseListParam input)
        {
            var result = await testCaseBLL.GetSuiteTestCasePageList(input, (Pagination)input);

            var testGroupTestCaseResult = new TestGroupTestCaseResult
            {
                Tag = result.Tag,
                Message = result.Message,
                Data = result.Data,
                Total = result.Total
            };

            if (result.Data != null && result.Data.Any())
            {
                testGroupTestCaseResult.SuccessCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.Success);
                testGroupTestCaseResult.FailureCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.Failure);
                testGroupTestCaseResult.NotRunCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.NotRun);
                // P5.3: 统计 Blocked 数量（上游失败级联或 Deferred 超时）
                testGroupTestCaseResult.BlockedCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.Blocked);
                // P5.3: 取最近一次 RunHistory 的 EndRunTime 作为 LastRunTime
                var lastRunTimes = result.Data
                    .Where(t => t.EndRunTime.HasValue)
                    .Select(t => t.EndRunTime.Value)
                    .ToList();
                if (lastRunTimes.Any())
                {
                    testGroupTestCaseResult.LastRunTime = lastRunTimes.Max();
                }
            }

            return testGroupTestCaseResult;
        }

        /// <summary>
        /// 获取套件测试用例列表（含标准化步骤）
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TestGroupTestCaseResult> GetSuiteTestCasePageListWithTestStep(TestCaseListParam input)
        {
            var result = await testCaseBLL.GetSuiteTestCasePageList(input, (Pagination)input);

            var testGroupTestCaseResult = new TestGroupTestCaseResult
            {
                Tag = result.Tag,
                Message = result.Message,
                Data = result.Data,
                Total = result.Total
            };

            if (result.Data != null && result.Data.Any())
            {
                testGroupTestCaseResult.SuccessCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.Success);
                testGroupTestCaseResult.FailureCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.Failure);
                testGroupTestCaseResult.NotRunCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.NotRun);
            }

            return testGroupTestCaseResult;
        }
        #region 获取测试用例
        /// <summary>
        /// 创建测试用例ID到套件名称的映射
        /// </summary>
        private Dictionary<string, string> CreateSuiteNamesMapping(List<SuiteEntity> suiteEntities)
        {
            // 初始化结果字典
            var result = new Dictionary<string, string>();

            // 处理null或空的suiteEntities参数
            if (suiteEntities == null || !suiteEntities.Any())
                return result;

            var mapping = new Dictionary<string, List<string>>();

            foreach (var suite in suiteEntities)
            {
                // 确保suite和TestCaseIds不为null
                if (suite != null && !string.IsNullOrEmpty(suite.TestCaseIds) && !string.IsNullOrEmpty(suite.Name))
                {
                    var testCaseIds = suite.TestCaseIds.Split(",", StringSplitOptions.RemoveEmptyEntries);
                    foreach (var testCaseId in testCaseIds)
                    {
                        // 确保testCaseId不为空
                        if (!string.IsNullOrEmpty(testCaseId))
                        {
                            if (!mapping.ContainsKey(testCaseId))
                                mapping[testCaseId] = new List<string>();

                            // 添加套件名称到列表中
                            mapping[testCaseId].Add(suite.Name);
                        }
                    }
                }
            }

            // 将套件名称列表转换为逗号分隔的字符串
            foreach (var kv in mapping)
            {
                // 确保套件名称列表不为空
                if (kv.Value != null && kv.Value.Any())
                {
                    // 使用string.Join确保所有套件名称都用逗号连接
                    result[kv.Key] = string.Join(",", kv.Value);
                }
            }
            return result;
        }

        /// <summary>
        /// 将TestCaseEntity映射到TestCaseModel
        /// </summary>
        private TestCaseModel MapToTestCaseModel(TestCaseEntity entity, string suiteNames, BreakingChangeAndTestCaseMappingEntity bkMap = null)
        {
            return new TestCaseModel
            {
                LongId = entity.Id ?? 0,
                Id = entity.Id.ToString(),
                TestCaseDetail = entity.TestCaseDetail,
                Module = entity.Module,
                Priority = entity.Priority,
                Status = entity.Status,
                ExpectedResult = entity.ExpectedResult,
                ActualResult = entity.ActualResult,
                RunResult = entity.RunResult,
                RunStatus = entity.RunStatus,
                RunGuid = entity.RunGuid,
                IsLockQuery = entity.IsLockQuery,
                MD5 = entity.MD5,
                IsMonitor = entity.IsMonitor,
                StartRunTime = entity.StartRunTime,
                EndRunTime = entity.EndRunTime,
                TestName = entity.TestName,
                TestId = entity.TestId,
                ProjectId = entity.ProjectId.ToString(),
                AccountId = entity.AccountId.ToString(),
                LibraryId = entity.LibraryId.ToString(),
                FileUploadId = entity.FileUploadId.ToString(),
                AssociateTestSuite = suiteNames,
                Tag = entity.Tag,
                TestStepComplete = GetTestSteps(entity.TestStepComplete),
                TestPhase = entity.TestPhase,
                BrckingChangeId = bkMap?.BreakingChangeID.ToString() ?? string.Empty,
                MapType = bkMap?.Type,//0：更新，1：增加，2：删除，4：无变动
                Effect = bkMap?.Effect.ToString() ?? string.Empty,
                Preconditions = entity.Preconditions,
                Role = entity.RoleId,
                CaseArchiveId = entity.CaseArchiveId.ToString(),
                CasetempId = entity.CasetempId.ToString(),
                OptimizeBatchLogId = entity.OptimizeBatchLogId.ToString(),
                UiDriftStatus = entity.UiDriftStatus,
                UiDriftDetail = entity.UiDriftDetail,
                DriftBaselineVersion = entity.DriftBaselineVersion,

            };
        }

        /// <summary>
        /// 将TestCaseTempEntity映射到TestCaseModel
        /// </summary>
        private TestCaseModel MapToTempTestCaseModel(
            TestCaseTempEntity entity,
            BreakingChangeAndTestCaseMappingEntity bkMap,
            string suiteNames = "")
        {
            return new TestCaseModel
            {
                Id = entity.Id.ToString(),
                TestCaseDetail = entity.TestCaseDetail,
                Module = entity.Module,
                Priority = entity.Priority,
                Status = entity.Status,
                ExpectedResult = entity.ExpectedResult,
                ActualResult = entity.ActualResult,
                RunResult = entity.RunResult,
                RunStatus = entity.RunStatus,
                RunGuid = entity.RunGuid,
                IsLockQuery = entity.IsLockQuery,
                MD5 = entity.MD5,
                IsMonitor = entity.IsMonitor,
                StartRunTime = entity.StartRunTime,
                EndRunTime = entity.EndRunTime,
                TestName = entity.TestName,
                TestId = entity.TestId,
                ProjectId = entity.ProjectId.ToString(),
                AccountId = entity.AccountId.ToString(),
                LibraryId = entity.LibraryId.ToString(),
                FileUploadId = entity.FileUploadId.ToString(),
                AssociateTestSuite = suiteNames,
                Tag = entity.Tag,
                BrckingChangeId = entity.BrckingChangeId.ToString(),
                MapType = CompareStatusEnum.Add // 临时测试用例的MapType字段值为新增(2)
            };
        }
        /// <summary>
        /// 更新BreakingChangeAndTestCaseMappingEntity表中对应数据的type值为4
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="breakingChangeId">测试用例ID</param>

        /// <returns></returns>
        private async Task UpdateBreakingChangeMappingType(long testCaseId, long breakingChangeId)
        {
            try
            {
                // 查询与该测试用例关联的所有映射记录
                var mappingListParam = new BreakingChangeAndTestCaseMappingListParam
                {
                    TestCaseID = testCaseId,
                    BreakingChangeID = breakingChangeId

                };
                var mappingList = await bkmapBLL.GetList(mappingListParam);

                if (mappingList.Data != null && mappingList.Data.Any())
                {
                    // 更新每条映射记录的type值为4（无变动）
                    foreach (var mapping in mappingList.Data)
                    {
                        mapping.Type = CompareStatusEnum.NoChange;
                        await bkmapBLL.SaveForm(mapping);
                    }
                }
            }
            catch (Exception ex)
            {
                // 记录错误日志，但不影响主流程
                LogHelper.Error($"更新BreakingChangeAndTestCaseMappingEntity表失败：{ex.Message}");
            }
        }

        #endregion

        /// <summary>
        /// 获取 TestCase 队列信息
        /// </summary>
        /// <param name="projectId">项目ID</param>
        /// <returns></returns>
        /// <summary>
        /// 获取TestCase详情
        /// </summary>
        /// <param name="testCaseId">TestCase ID</param>
        /// <returns>TestCase详情</returns>
        /// <remarks>
        /// 功能说明：根据TestCase ID获取测试用例的详细信息
        /// 前端使用场景：TestCaseDetail页面，进入TestCase编辑界面时调用
        /// 数据来源：
        /// - TestCaseEntity：获取TestCase基本信息
        /// - TestCaseVariableEntity：获取变量契约信息
        /// 输入：
        /// - testCaseId：TestCase的ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：TestCase实体对象，包含所有基本信息和变量契约
        /// 测试场景：
        /// 1. 正常场景：获取存在的TestCase详情
        /// 2. 不存在场景：获取不存在的TestCase详情
        /// 3. 变量契约场景：获取包含变量契约的TestCase详情
        /// 4. 无变量契约场景：获取不包含变量契约的TestCase详情
        /// Mock数据：
        /// 输入：
        /// { "testCaseId": 1 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "",
        ///   "Data": {
        ///     "Id": 1,
        ///     "Name": "测试用例1",
        ///     "Description": "测试用例描述",
        ///     "Parameters": "{\"key\": \"value\"}",
        ///     "VariableContracts": "[{\"contractType\": \"In\", \"userVarName\": \"inputVar\", \"mcpParamName\": \"param1\", \"originalValue\": \"defaultValue\"}]"
        ///   }
        /// }
        /// </remarks>
        //[HttpGet]
        //public async Task<IActionResult> GetTestCase(long testCaseId)
        //{
        //    TData<TestCaseEntity> obj = new TData<TestCaseEntity>();
        //    var testCase = await testCaseBLL.GetEntity(testCaseId);
        //    if (testCase.Data != null)
        //    {
        //        obj.Data = testCase.Data;
        //        obj.Tag = 1;
        //    }
        //    return Ok(obj);
        //}

        /// <summary>
        /// 获取TestCase变量
        /// </summary>
        /// <param name="testCaseId">TestCase ID</param>
        /// <returns>变量列表</returns>
        /// <remarks>
        /// 功能说明：获取指定TestCase的所有变量契约
        /// 前端使用场景：
        /// - TestCaseDetail页面，变量契约管理面板显示变量列表
        /// - 执行计划生成时，解析变量依赖关系
        /// 数据来源：
        /// - TestCaseVariableEntity：获取变量契约信息
        /// 输入：
        /// - testCaseId：TestCase的ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：变量契约列表，包含In和Out参数
        /// - Total：变量契约总数
        /// 测试场景：
        /// 1. 正常场景：获取存在的TestCase的变量契约
        /// 2. 不存在场景：获取不存在的TestCase的变量契约
        /// 3. 多变量场景：获取包含多个变量契约的TestCase
        /// 4. 无变量场景：获取不包含变量契约的TestCase
        /// Mock数据：
        /// 输入：
        /// { "testCaseId": 1 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "",
        ///   "Data": [
        ///     {
        ///       "Id": 1,
        ///       "TestCaseId": 1,
        ///       "ContractType": "In",
        ///       "UserVarName": "inputVar",
        ///       "McpParamName": "param1",
        ///       "OriginalValue": "defaultValue"
        ///     },
        ///     {
        ///       "Id": 2,
        ///       "TestCaseId": 1,
        ///       "ContractType": "Out",
        ///       "UserVarName": "outputVar",
        ///       "McpParamName": "result",
        ///       "OriginalValue": ""
        ///     }
        ///   ],
        ///   "Total": 2
        /// }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetTestCaseVariables(long testCaseId)
        {
            TData<List<TestCaseVariableEntity>> obj = new TData<List<TestCaseVariableEntity>>();
            var variables = await testCaseVariableBLL.GetByTestCaseId(testCaseId);
            obj.Data = variables.Data;
            obj.Total = variables.Total;
            obj.Tag = 1;
            return Ok(obj);
        }

        /// <summary>
        /// 更新TestCase参数
        /// </summary>
        /// <param name="testCaseId">TestCase ID</param>
        /// <param name="parameters">参数JSON</param>
        /// <returns>操作结果</returns>
        /// <remarks>
        /// 功能说明：更新TestCase的参数信息
        /// 前端使用场景：TestCase编辑界面，用户点击"保存参数"按钮时调用
        /// 数据来源：
        /// - TestCaseEntity：更新TestCase基本信息
        /// 输入：
        /// - testCaseId：TestCase的ID
        /// - parameters：参数JSON字符串，包含TestCase的各种参数
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 测试场景：
        /// 1. 正常场景：更新存在的TestCase的参数
        /// 2. 不存在场景：更新不存在的TestCase的参数
        /// 3. 空参数场景：更新TestCase的空参数
        /// 4. 复杂参数场景：更新TestCase的复杂参数
        /// Mock数据：
        /// 输入：
        /// { "testCaseId": 1, "parameters": "{\"key\": \"value\", \"anotherKey\": \"anotherValue\"}" }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "更新参数成功"
        /// }
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> UpdateTestCaseParameters(long testCaseId, string parameters)
        {
            TData obj = new TData();
            obj.Tag = 0;
            obj.Message = "This API is not yet implemented";
            return Ok(obj);
        }

        /// <summary>
        /// 保存变量契约
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID</param>
        /// <param name="variableContracts">变量契约JSON</param>
        /// <returns>保存结果</returns>
        /// <remarks>
        /// 功能说明：保存测试用例的变量契约
        /// 输入：
        /// - testCaseId：测试用例ID
        /// - suiteId：套件ID
        /// - variableContracts：变量契约JSON字符串
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 页面使用：TestCaseDetail页面调用，保存测试用例的变量契约
        /// Mock数据：
        /// 输入：
        /// { "testCaseId": 1, "suiteId": 1, "variableContracts": "{\"Variables\": [{\"ContractType\": \"Out\", \"UserVarName\": \"projectId\", \"McpParamName\": \"projectId\", \"OriginalValue\": \"12345\"}]}" }
        /// 输出：
        /// { "Tag": 1, "Message": "", "Data": null }
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> SaveVariableContracts(long testCaseId, long suiteId, string variableContracts)
        {
            if (string.IsNullOrEmpty(variableContracts) || suiteId <= 0 || testCaseId <= 0)
            {
                var directResult = await testCaseVariableBLL.SaveVariableContracts(testCaseId, suiteId, variableContracts);
                return Ok(directResult);
            }

            try
            {
                var enrichedContracts = await testCaseVariableBLL.EnrichVariableContractsAsync(testCaseId, variableContracts);
                var result = await testCaseVariableBLL.SaveVariableContracts(testCaseId, suiteId, enrichedContracts);
                return Ok(result);
            }
            catch (System.Exception ex)
            {
                LogHelper.Error($"SaveVariableContracts: EnrichVariableContractsAsync failed, falling back to direct save", ex);
                var directResult = await testCaseVariableBLL.SaveVariableContracts(testCaseId, suiteId, variableContracts);
                return Ok(directResult);
            }
        }

        /// <summary>
        /// 从标准步骤同步变量（后端解析内置变量，前端不解析）
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="suiteId">套件ID</param>
        /// <returns>同步结果</returns>
        /// <remarks>
        /// 功能说明：
        /// - 从 TestStepComplete 中提取用户变量（{New}）
        /// - 后端解析内置变量（{guid}, {datetime} 等）
        /// - 将解析后的值保存到 TestCaseVariableEntity 表
        /// - 前端无需解析，只需传递 testCaseId 和 suiteId
        /// 
        /// 输入参数：
        /// - testCaseId：测试用例ID（必填）
        /// - suiteId：套件ID（必填）
        /// 
        /// 输出格式：
        /// - Tag：1 表示成功，0 表示失败
        /// - Message：操作消息，如 "同步 3 个变量"
        /// - Data：null
        /// 
        /// Mock数据：
        /// 输入：POST /TestCase/SyncVariablesFromSteps?testCaseId=123&amp;suiteId=456
        /// 输出：{ "Tag": 1, "Message": "同步 3 个变量", "Data": null }
        /// 
        /// 页面使用：
        /// - TestCaseDetail 页面点击 Save 按钮时调用
        /// - 保存步骤后自动同步变量值
        /// 
        /// 变量解析示例：
        /// - 输入步骤 action: "Navigate to {New}{guid}"
        /// - 提取用户变量: New
        /// - 解析内置变量: {guid} → a1b2c3d4-e5f6-7890-abcd-ef1234567890
        /// - 最终 OriginalValue: "Navigate to {New}a1b2c3d4-e5f6-7890-abcd-ef1234567890"
        /// 
        /// 前端调用示例：
        /// POST api/TestCase/SyncVariablesFromSteps
        /// Body: { "testCaseId": 123, "suiteId": 456, "steps": [...], "variableContracts": "..." }
        /// </remarks>
        [HttpPost]
        public async Task<TData<object>> SyncVariablesFromSteps([FromBody] SyncVariablesFromStepsInput input)
        {
            TData<object> obj = new TData<object>();
            try
            {
                if (input == null || input.TestCaseId <= 0 || input.SuiteId <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = "testCaseId 和 suiteId 不能为空";
                    return obj;
                }

                List<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestCaseSteps> steps = input.Steps;

                if (steps == null || !steps.Any())
                {
                    steps = await testCaseVariableBLL.DecodeStepsFromDbAsync(input.TestCaseId);
                    if (steps == null || !steps.Any())
                    {
                        obj.Tag = 1;
                        obj.Message = "无有效步骤，跳过变量同步";
                        return obj;
                    }
                }

                if (input.Steps != null && input.Steps.Any() && !input.SkipCascadeUnlock)
                {
                    var changedStepNos = await DetectChangedStepNosAsync(input.TestCaseId, input.Steps);
                    if (changedStepNos.Any())
                    {
                        int minChangedStepNo = changedStepNos.Min();
                        var lockRecords = await _lockStatusProvider.GetLockedStepsAsync(input.TestCaseId, input.SuiteId);
                        var lockedStepNos = lockRecords.Data?.Where(l => l.IsStepLock).Select(l => l.StepNo).OrderBy(n => n).ToList() ?? new List<int>();
                        // P-Fix: Use >= (not >) so the changed step itself is also unlocked.
                        // User expectation: "from step N onwards all should be unlocked" includes N.
                        // This matches Q2 fix logic in CreateOrUpdateTestcase (L3661).
                        var stepsToUnlock = lockedStepNos.Where(s => s >= minChangedStepNo).ToList();
                        if (stepsToUnlock.Any())
                        {
                            await _stepLockProcessor.CascadeUnlockAsync(input.TestCaseId, minChangedStepNo);
                            LogHelper.Info($"测试用例 {input.TestCaseId} 步骤已变化（最小修改步骤号={minChangedStepNo}），渐进式解锁步骤 {minChangedStepNo} 及之后");
                        }
                        else
                        {
                            LogHelper.Info($"测试用例 {input.TestCaseId} 步骤已变化（最小修改步骤号={minChangedStepNo}），但之后无已锁定步骤，无需解锁");
                        }
                    }
                }

                var manager = new YiSha.Business.AIMCPPlaywright.TestCaseVariableManager();

                if (!string.IsNullOrEmpty(input.VariableContracts))
                {
                    var variableContractsObj = Newtonsoft.Json.JsonConvert.DeserializeObject<YiSha.Model.APIInput.TestCase.VariableContracts>(input.VariableContracts);
                    if (variableContractsObj?.Variables != null && variableContractsObj.Variables.Any())
                    {
                        var extractedVariables = manager.ExtractVariablesFromSteps(steps);
                        manager.UpdateVariableContracts(input.TestCaseId, variableContractsObj.Variables, extractedVariables, steps);

                        var updatedJson = Newtonsoft.Json.JsonConvert.SerializeObject(variableContractsObj);
                        await testCaseVariableBLL.SaveVariableContracts(input.TestCaseId, input.SuiteId, updatedJson);

                        /* P-Fix-SyncStepsBack: 保存变量后，同时把 input.Steps 写回 TestCaseDetail.TestStepComplete
                         * 和 RunHistory.TestStepComplete，否则前端刷新时从 TestStepComplete 获取的步骤没有
                         * parameter 字段，界面上变量消失。
                         * 原因：
                         *   1. SyncVariablesFromSteps 只保存变量到 TestCaseVariableEntity 表，不保存步骤。
                         *   2. 前端 getTestCaseRunResult → GetTestCaseRunResult L320 优先读 RunHistory 表的
                         *      TestStepComplete（testCaseEntity.Data.TestStepComplete），不是 TestCase 表。
                         *   3. 如果只更新 TestCase 表，RunHistory 表的 TestStepComplete 还是旧数据（不含
                         *      parameter），前端就会读到旧数据，界面变量消失。
                         * 修复：同时更新 TestCase 表和 RunHistory 表的 TestStepComplete。 */
                        if (input.Steps != null && input.Steps.Any())
                        {
                            try
                            {
                                var tcEntity = await testCaseBLL.GetEntity(input.TestCaseId);
                                if (tcEntity?.Data != null)
                                {
                                    /* P-Platform-Persist: 重包装 { steps = ... } 会丢 TSC 顶层键，
                                     * 编码时把 existing 的 "platform" 键带入新包装（注意须在覆盖
                                     * TestStepComplete 之前读取旧值） */
                                    var testStepEntity = new YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestStepEntity { steps = input.Steps };
                                    string encodedSteps = EncodeStepsPreservingPlatform(
                                        tcEntity.Data.TestStepComplete, testStepEntity);

                                    /* P-Fix-NoopSave: Run Standard calls SyncVariablesFromSteps in
                                     * parallel with CreateOrUpdateTestcase. Re-writing identical
                                     * steps would bump BaseModifyTime and defeat the noop gate. */
                                    if (TestStepSaveMergeHelper.AreSemanticallyEqual(
                                            tcEntity.Data.TestStepComplete, encodedSteps))
                                    {
                                        LogHelper.Info(
                                            $"[SyncVariablesFromSteps] No-op step writeback — TestCaseId={input.TestCaseId}, " +
                                            "TSC unchanged; skipping SaveForm (preserves BaseModifyTime)");
                                    }
                                    else
                                    {
                                        /* 1. 写回 TestCase 表的 TestStepComplete（供 Run From Start 解析） */
                                        tcEntity.Data.TestStepComplete = encodedSteps;
                                        await testCaseBLL.SaveForm(tcEntity.Data);
                                        LogHelper.Info($"[SyncVariablesFromSteps] Saved steps back to TestCase.TestStepComplete. TestCaseId={input.TestCaseId}, StepsCount={input.Steps.Count}");
                                    }

                                    // TSC now lives on TestCaseEntity (Phase A migration)

                                }
                            }
                            catch (Exception exSave)
                            {
                                LogHelper.Error($"[SyncVariablesFromSteps] Failed to save steps back. TestCaseId={input.TestCaseId}: {exSave.Message}", exSave);
                            }
                        }

                        obj.Tag = 1;
                        obj.Message = $"同步 {variableContractsObj.Variables.Count} 个变量";
                        return obj;
                    }
                }

                // Phase B: extract variables from action/expectation text, not TSC step.parameter
                bool stepsNeedSave = false;
                var autoContracts = manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, input.SuiteId);

                if (stepsNeedSave)
                {
                    try
                    {
                        var tcEntity = await testCaseBLL.GetEntity(input.TestCaseId);
                        if (tcEntity?.Data != null)
                        {
                            /* P-Platform-Persist: 重包装 { steps = ... } 会丢 TSC 顶层键，
                             * 编码时把 existing 的 "platform" 键带入新包装（注意须在覆盖
                             * TestStepComplete 之前读取旧值） */
                            var testStepEntity = new YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestStepEntity { steps = steps };
                            string encodedSteps = EncodeStepsPreservingPlatform(
                                tcEntity.Data.TestStepComplete, testStepEntity);
                            /* P-Fix-NoopSave: same guard as the primary writeback path. */
                            if (TestStepSaveMergeHelper.AreSemanticallyEqual(
                                    tcEntity.Data.TestStepComplete, encodedSteps))
                            {
                                LogHelper.Info(
                                    $"[SyncVariablesFromSteps] No-op restore writeback — TestCaseId={input.TestCaseId}, " +
                                    "TSC unchanged; skipping SaveForm");
                            }
                            else
                            {
                                tcEntity.Data.TestStepComplete = encodedSteps;
                                await testCaseBLL.SaveForm(tcEntity.Data);
                                LogHelper.Info($"[SyncVariablesFromSteps] Restored polluted step placeholders and saved back. TestCaseId={input.TestCaseId}");
                            }
                        }
                    }
                    catch (Exception exSave)
                    {
                        LogHelper.Error($"[SyncVariablesFromSteps] Failed to save restored steps. TestCaseId={input.TestCaseId}: {exSave.Message}", exSave);
                    }
                }

                if (autoContracts.Variables.Any())
                {
                    var extractedVariables = manager.ExtractVariablesFromSteps(steps);
                    manager.UpdateVariableContracts(input.TestCaseId, autoContracts.Variables, extractedVariables, steps);

                    var autoContractsJson = Newtonsoft.Json.JsonConvert.SerializeObject(autoContracts);
                    await testCaseVariableBLL.SaveVariableContracts(input.TestCaseId, input.SuiteId, autoContractsJson);
                }

                var emptyBraceWarnings = new List<DebugInfoEntry>();
                foreach (var step in steps)
                {
                    var actionWarnings = TestCaseService.DetectEmptyBraces(step.action ?? "");
                    var expectationWarnings = TestCaseService.DetectEmptyBraces(step.expectation ?? "");
                    var parameterWarnings = TestCaseService.DetectEmptyBraces(step.parameter ?? "");

                    foreach (var warning in actionWarnings.Concat(expectationWarnings).Concat(parameterWarnings))
                    {
                        emptyBraceWarnings.Add(DebugInfoCollector.Validation(
                            message: warning,
                            detail: $"Step {step.step_no} contains empty placeholder '{{}}'. This will not create a variable contract.",
                            testCaseId: input.TestCaseId,
                            stepNo: step.step_no,
                            suggestion: "Remove empty braces or add a variable name inside them."
                        ));
                    }
                }

                if (emptyBraceWarnings.Any())
                {
                    await debugInfoBLL.SaveDebugInfoAsync(input.SuiteId, emptyBraceWarnings);
                    LogHelper.Warn($"TestCase {input.TestCaseId}: {emptyBraceWarnings.Count} empty brace warning(s) detected during variable sync.");
                }

                obj.Tag = 1;
                obj.Message = $"同步 {autoContracts.Variables.Count} 个变量";
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = ex.Message;
                LogHelper.Error("SyncVariablesFromSteps failed", ex);
            }
            return obj;
        }

        private async Task<bool> DetectStepsChangedAsync(long testCaseId, List<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestCaseSteps> newSteps)
        {
            var testCaseEntity = await testCaseBLL.GetEntity(testCaseId);
            if (testCaseEntity.Data == null || string.IsNullOrEmpty(testCaseEntity.Data.TestStepComplete))
            {
                return true;
            }

            List<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestCaseSteps> existingSteps = null;
            try
            {
                string jsonContent = testCaseEntity.Data.TestStepComplete;
                if (SecurityHelper.IsBase64String(jsonContent))
                {
                    jsonContent = SecurityHelper.Base64Decoded(jsonContent);
                }
                var testStepEntity = Newtonsoft.Json.JsonConvert.DeserializeObject<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestStepEntity>(jsonContent);
                existingSteps = testStepEntity?.steps?.ToList();
            }
            catch
            {
                return true;
            }

            if (existingSteps == null || !existingSteps.Any())
            {
                return true;
            }

            if (existingSteps.Count != newSteps.Count)
            {
                return true;
            }

            for (int i = 0; i < existingSteps.Count; i++)
            {
                if (existingSteps[i].action != newSteps[i].action ||
                    existingSteps[i].expectation != newSteps[i].expectation ||
                    existingSteps[i].parameter != newSteps[i].parameter)
                {
                    return true;
                }
            }

            return false;
        }

        private async Task<List<int>> DetectChangedStepNosAsync(long testCaseId, List<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestCaseSteps> newSteps)
        {
            var changedStepNos = new List<int>();

            var testCaseEntity = await testCaseBLL.GetEntity(testCaseId);
            if (testCaseEntity.Data == null || string.IsNullOrEmpty(testCaseEntity.Data.TestStepComplete))
            {
                if (newSteps != null && newSteps.Any())
                {
                    for (int i = 0; i < newSteps.Count; i++)
                    {
                        changedStepNos.Add(i + 1);
                    }
                }
                return changedStepNos;
            }

            List<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestCaseSteps> existingSteps = null;
            try
            {
                string jsonContent = testCaseEntity.Data.TestStepComplete;
                if (SecurityHelper.IsBase64String(jsonContent))
                {
                    jsonContent = SecurityHelper.Base64Decoded(jsonContent);
                }
                var testStepEntity = Newtonsoft.Json.JsonConvert.DeserializeObject<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestStepEntity>(jsonContent);
                existingSteps = testStepEntity?.steps?.ToList();
            }
            catch
            {
                if (newSteps != null && newSteps.Any())
                {
                    for (int i = 0; i < newSteps.Count; i++)
                    {
                        changedStepNos.Add(i + 1);
                    }
                }
                return changedStepNos;
            }

            if (existingSteps == null || !existingSteps.Any())
            {
                if (newSteps != null && newSteps.Any())
                {
                    for (int i = 0; i < newSteps.Count; i++)
                    {
                        changedStepNos.Add(i + 1);
                    }
                }
                return changedStepNos;
            }

            int maxCount = Math.Max(existingSteps.Count, newSteps?.Count ?? 0);
            for (int i = 0; i < maxCount; i++)
            {
                if (i >= existingSteps.Count || i >= newSteps.Count)
                {
                    changedStepNos.Add(i + 1);
                    continue;
                }
                // P-Fix: Treat null and empty string as equal for parameter field.
                // Root cause: existing steps from DB may have parameter=null (old data without
                // parameter field), while new steps from frontend buildSaveStep always set
                // parameter="" (via `step.parameter || ''`). Without null-coalescing, null != ""
                // causes every step to be marked as changed, triggering full cascade unlock
                // and making Run Standard behave like Run From Start (no locked scripts).
                string existingParam = existingSteps[i].parameter ?? "";
                string newParam = newSteps[i].parameter ?? "";
                string existingAction = existingSteps[i].action ?? "";
                string newAction = newSteps[i].action ?? "";
                string existingExpectation = existingSteps[i].expectation ?? "";
                string newExpectation = newSteps[i].expectation ?? "";
                if (existingAction != newAction ||
                    existingExpectation != newExpectation ||
                    existingParam != newParam)
                {
                    LogHelper.Info($"DetectChangedStepNos: StepNo={i + 1} changed. " +
                        $"action_match={existingAction == newAction}, " +
                        $"expectation_match={existingExpectation == newExpectation}, " +
                        $"parameter_match={existingParam == newParam}, " +
                        $"old_action='{existingAction.Substring(0, Math.Min(80, existingAction.Length))}', " +
                        $"new_action='{newAction.Substring(0, Math.Min(80, newAction.Length))}'");
                    changedStepNos.Add(i + 1);
                }
            }

            return changedStepNos;
        }

        /// <summary>
        /// Decodes a base64-encoded JSON steps payload (as sent by frontend save flow)
        /// into a typed List of TestCaseSteps. Used by CreateOrUpdateTestcase to detect
        /// step modifications and trigger cascade unlock of Lock records.
        /// Returns null on decode failure (caller should treat as "no changes detectable").
        /// </summary>
        private static List<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestCaseSteps> DecodeStepsFromBase64(string encoded)
        {
            if (string.IsNullOrWhiteSpace(encoded))
                return null;
            try
            {
                string json = SecurityHelper.IsBase64String(encoded)
                    ? SecurityHelper.Base64Decoded(encoded)
                    : encoded;
                if (string.IsNullOrWhiteSpace(json))
                    return null;
                var root = Newtonsoft.Json.JsonConvert.DeserializeObject<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestStepEntity>(json);
                return root?.steps?.ToList();
            }
            catch
            {
                return null;
            }
        }

        private async Task FullUnlockTestCaseAsync(long testCaseId)
        {
            var result = await _batchLockProcessor.UnlockAllAsync(testCaseId, string.Empty);
            if (result.Tag == 0)
            {
                LogHelper.Error($"测试用例 {testCaseId} 全量解锁失败：{result.Message}");
            }
        }

        /// <summary>
        /// P-Platform-Persist: 将 TestStepEntity 包装序列化为 Base64 TSC，并把 existing TSC
        /// 的顶层 "platform" 键（若存在）带入新包装。重包装 { steps = ... } 会丢弃 TSC 顶层键，
        /// 不保留将导致 App 用例执行时被路由到 Playwright Web（仅保留 platform 键）。
        /// existing 为 null/空/非 JSON 时静默跳过，永不抛出。
        /// </summary>
        private static string EncodeStepsPreservingPlatform(string existingTsc, TestStepEntity wrapper)
        {
            var root = JObject.Parse(JsonConvert.SerializeObject(wrapper));
            TestPlatformHelper.PreservePlatformKey(existingTsc, root);
            return SecurityHelper.Base64Encoded(root.ToString(Formatting.None));
        }

        /// <summary>
        /// P-Platform-Persist: 将 "platform" 键写入 TSC JSON 顶层（保持原 Base64/明文载体形态）。
        /// platformKey 为 null（input.Platform=0，语义"不修改平台"）或 tsc 为 null/空/非 JSON
        /// 时安全跳过原样返回，不抛异常。
        /// </summary>
        private static string InjectPlatformKey(string tsc, string platformKey)
        {
            if (string.IsNullOrWhiteSpace(platformKey) || string.IsNullOrWhiteSpace(tsc))
                return tsc;
            try
            {
                bool isBase64 = SecurityHelper.IsBase64String(tsc);
                var json = isBase64 ? SecurityHelper.Base64Decoded(tsc) : tsc;
                var root = JObject.Parse(json);
                root["platform"] = platformKey;
                var updatedJson = root.ToString(Formatting.None);
                return isBase64 ? SecurityHelper.Base64Encoded(updatedJson) : updatedJson;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[InjectPlatformKey] failed to inject platform={platformKey} into TSC (non-fatal): {ex.Message}");
                return tsc;
            }
        }

        /// <summary>
        /// P-Platform-Persist: 新建用例时的 platform 锚点 TSC（{"steps":[],"platform":"&lt;key&gt;"}）。
        /// 创建分支尚无步骤 TSC，以最小载体先行锚定平台标记；后续步骤保存/同步经
        /// MergeWithExisting / PreservePlatformKey 保留传播。key 为 null 时返回 null（不锚定）。
        /// </summary>
        private static string BuildPlatformAnchorTsc(string platformKey)
        {
            if (string.IsNullOrWhiteSpace(platformKey))
                return null;
            return SecurityHelper.Base64Encoded(new JObject
            {
                ["steps"] = new JArray(),
                ["platform"] = platformKey
            }.ToString(Formatting.None));
        }


        /// <summary>
        /// 获取变量契约
        /// </summary>
        /// <param name="testCaseId">测试用例ID</param>
        /// <returns>变量契约</returns>
        /// <remarks>
        /// 功能说明：获取测试用例的变量契约
        /// 输入：
        /// - testCaseId：测试用例ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：变量契约JSON结构
        /// 页面使用：TestCaseDetail页面调用，获取测试用例的变量契约
        /// Mock数据：
        /// 输入：
        /// { "testCaseId": 1 }
        /// 输出：
        /// { 
        ///   "Tag": 1, 
        ///   "Message": "", 
        ///   "Data": {
        ///     "Variables": [
        ///       {
        ///         "ContractType": "Out", 
        ///         "UserVarName": "projectId", 
        ///         "McpParamName": "projectId", 
        ///         "OriginalValue": "12345"
        ///       }
        ///     ]
        ///   }
        /// }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetVariableContracts(long testCaseId)
        {
            var result = await testCaseVariableBLL.GetByTestCaseId(testCaseId);
            var variableContracts = new { Variables = result.Data.Select(v => new { 
                v.ContractType, 
                v.UserVarName, 
                v.McpParamName, 
                v.OriginalValue,
                v.ResolvedValue,
                v.LastRunBatchGuid,
                v.step_no,
                v.VariableState,
                v.Description,
                v.Sort
            }) };
            var response = new { Tag = 1, Message = "", Data = variableContracts };
            return Ok(response);
        }

        private static readonly ConcurrentDictionary<string, (Dictionary<string, string> Map, DateTime Expiry)> _suiteNameCache = new();
        private static readonly ConcurrentDictionary<string, Dictionary<long, string>> _envNameCache = new();
        private static readonly ConcurrentDictionary<string, (List<TestCaseModel> Data, DateTime Expiry)> _queueResultCache = new();
        private static readonly TimeSpan _queueCacheDuration = TimeSpan.FromSeconds(30);
        private static readonly TimeSpan _queueResultCacheDuration = TimeSpan.FromSeconds(3);

        [HttpGet]
        public async Task<TData<List<TestCaseModel>>> GetTestCaseQueueList(string projectId)
        {
            var cacheKey = projectId ?? "__all__";
            if (_queueResultCache.TryGetValue(cacheKey, out var cachedResult) && cachedResult.Expiry > DateTime.UtcNow)
            {
                return new TData<List<TestCaseModel>> { Tag = 1, Data = cachedResult.Data };
            }

            var models = new List<TestCaseModel>();

            var currentRunningResult = await testCaseCurrentRunningBLL.GetList(new TestCaseCurrentRunningListParam());
            var currentRunningSet = new HashSet<(long TestCaseId, long EnvironmentId)>();
            if (currentRunningResult?.Data != null)
            {
                foreach (var cr in currentRunningResult.Data)
                {
                    currentRunningSet.Add((cr.TestCaseId, cr.EnvironmentId));
                }
            }

            var queueItems = await testCaseRunHistoryEntityService.GetQueueDisplayItems(projectId.ParseToLong());

            /* P-Fix-QueueListSilentFinalize (2026-09-01, root cause of premature Finished rows):
             * This READ/display API used to "auto-correct" rows that were Running without a
             * CurrentRunning record by silently writing Finished+Failure+EndRunTime.
             *
             * DB evidence (runGuid=779a4477, 2026-09-01 00:25): the orchestrator marks the
             * RunHistory row Running BEFORE CurrentRunning is written (a 25s window while
             * harness standardize runs). A frontend poll of this API landed inside that
             * window and finalized the live run as Failure at 00:25:39 — 4s after start.
             * Every subsequent per-step heartbeat was then rejected by the Finished guard
             * ("late heartbeat rejected"), leaving LastStepTime=epoch-0 on the final row,
             * and the real completion at 00:27:26 overwrote EndRunTime afterwards.
             *
             * Root fix: a display API must never write terminal state. Zombie Running rows
             * (no CurrentRunning) already have dedicated owners:
             *   - PostTestCaseToAIAgentJob.ZombieCleanup (started+timeout, TypeA)
             *   - UpdateTestCaseRunResultToBatchDetailJob zombie path (CurrentRunning >5min,
             *     zero RunResult)
             *   - StartupConsistencyCheckService (restart orphans)
             * Display-only: stale Running rows are simply filtered out of the queue below. */

            var allQueueItems = queueItems;
            queueItems = queueItems
                .Where(h => h.RunStatus == (int)TestCaseRunStatus.NoStart
                    || h.RunStatus == (int)TestCaseRunStatus.Deferred
                    || (h.RunStatus == (int)TestCaseRunStatus.Running && currentRunningSet.Contains((h.TestCaseId, h.EnvironmentId))))
                .OrderByDescending(h => h.RunStatus)
                .ToList();

            LogHelper.Debug($"[QueueList] SQL returned {allQueueItems.Count} items, after filter {queueItems.Count} items. Statuses: {string.Join(", ", allQueueItems.Select(q => $"TC{q.TestCaseId}=S{q.RunStatus}"))}");

            var environmentMap = await GetCachedEnvironmentMap();

            var suiteTestCaseMap = await GetCachedSuiteTestCaseMap(projectId);

            foreach (var item in queueItems)
            {
                var tcIdStr = item.TestCaseId.ToString();
                var model = new TestCaseModel
                {
                    Id = tcIdStr,
                    EnvironmentId = item.EnvironmentId.ToString(),
                    EnvironmentName = environmentMap.TryGetValue(item.EnvironmentId, out string environmentName) ? environmentName : string.Empty,
                    TestCaseDetail = item.TestCaseDetail,
                    Module = item.Module,
                    Priority = item.Priority,
                    Status = item.Status,
                    ExpectedResult = item.ExpectedResult,
                    ActualResult = item.ActualResult,
                    RunResult = (TestCaseRunResult)item.RunResult,
                    RunStatus = (TestCaseRunStatus)item.RunStatus,
                    RunGuid = item.RunGuid,
                    IsLockQuery = item.IsLockQuery,
                    MD5 = item.MD5,
                    IsMonitor = item.IsMonitor,
                    StartRunTime = item.StartRunTime,
                    EndRunTime = item.EndRunTime,
                    PostResult = item.PostResult,
                    TestName = item.TestName,
                    TestId = item.TestId,
                    ProjectId = item.ProjectId.ToString(),
                    LibraryId = item.LibraryId.ToString(),
                    FileUploadId = item.FileUploadId.ToString(),
                    SuiteName = suiteTestCaseMap.TryGetValue(tcIdStr, out var sn) ? sn : string.Empty,
                    TestPhase = item.TestPhase,
                };
                models.Add(model);
            }

            _queueResultCache[cacheKey] = (models, DateTime.UtcNow.Add(_queueResultCacheDuration));

            return new TData<List<TestCaseModel>>
            {
                Tag = 1,
                Message = "Success",
                Data = models
            };
        }

        /// <summary>
        /// Task 11: Returns currently-running cases (RunStatus=2) across ALL
        /// suites for the SuiteIndex "Live Runs / 实时运行" card. SuiteName is
        /// resolved via GetCachedSuiteTestCaseMap (TestCaseId → SuiteName).
        /// Polled every 5s by the frontend.
        /// </summary>
        [HttpGet]
        public async Task<TData<List<LiveRunItem>>> GetLiveRuns()
        {
            var items = await testCaseRunHistoryEntityService.GetLiveRunsAsync();
            if (items.Count == 0)
            {
                return new TData<List<LiveRunItem>> { Tag = 1, Message = "Success", Data = items };
            }

            // Resolve SuiteName from the (TestCaseId → SuiteName) cache.
            // Pass null projectId to aggregate across all suites/projects.
            var suiteTestCaseMap = await GetCachedSuiteTestCaseMap(null);
            foreach (var item in items)
            {
                var tcIdStr = item.TestCaseId.ToString();
                item.SuiteName = suiteTestCaseMap.TryGetValue(tcIdStr, out var sn) ? sn : string.Empty;
            }

            return new TData<List<LiveRunItem>> { Tag = 1, Message = "Success", Data = items };
        }

        private async Task<Dictionary<long, string>> GetCachedEnvironmentMap()
        {
            if (_envNameCache.TryGetValue("all", out var cached) && cached != null)
            {
                return cached;
            }
            var environmentResult = await environmentBLL.GetList(new EnvironmentListParam());
            var map = environmentResult.Data.Where(e => e.Id.HasValue).ToDictionary(e => e.Id.Value, e => e.EnvironmentName);
            _envNameCache["all"] = map;
            return map;
        }

        private async Task<Dictionary<string, string>> GetCachedSuiteTestCaseMap(string projectId)
        {
            var cacheKey = projectId ?? "all";
            if (_suiteNameCache.TryGetValue(cacheKey, out var entry) && entry.Expiry > DateTime.UtcNow)
            {
                return entry.Map;
            }
            var suiteResult = await suiteBLL.GetList(new SuiteListParam { ProjectId = projectId });
            var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (var suite in suiteResult.Data)
            {
                if (string.IsNullOrEmpty(suite.TestCaseIds)) continue;
                foreach (var tcId in suite.TestCaseIds.Split(','))
                {
                    var trimmed = tcId.Trim();
                    if (!string.IsNullOrEmpty(trimmed) && !map.ContainsKey(trimmed))
                    {
                        map[trimmed] = suite.Name;
                    }
                }
            }
            _suiteNameCache[cacheKey] = (map, DateTime.UtcNow.Add(_queueCacheDuration));
            return map;
        }

        /// <summary>
        /// （Suit页面）创建Test case 批量标准化
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateStandardTestCaseBatch(CreateTestCaseRunBatchInput input)
        {
            var result = new TData<string> { Tag = 1 };

            List<TestCaseEntity> testCases = new List<TestCaseEntity>();
            if (input.TestCaseIds != null && input.TestCaseIds.Any())
            {
                var GetTestCaseList = await testCaseBLL.GetList(new TestCaseListParam { TestCaseIds = input.TestCaseIds.ToList() });
                testCases = GetTestCaseList.Data;
            }
            else
            {
                testCases = await FetchCasesBySuiteIdAsync(input.SuiteId);
            }
            if (testCases.Count <= 0)
            {
                return new TData<string> { Tag = 0, Message = "No test cases found to run" };
            }

            var workFlowEntityList = await aiWorkFlowBLL.GetList(new AIWorkFlowListParam() { ProjectId = input.ProjectId.ParseToLong(), WorkFlowEnum = WorkFlowEnum.StandardTestCase });
            var standardWorkFlowEntity = workFlowEntityList.Data.FirstOrDefault();
            var testAccountEntity = (await accountBLL.GetList(new AccountListParam())).Data.FirstOrDefault();
            if (standardWorkFlowEntity == null || testAccountEntity == null)
            {
                result.Tag = 0;
                result.Message = "Standardization workflow or test account not configured";
                return result;
            }

            DifyWorkFlowHelper difyWorkFlowHelper = new DifyWorkFlowHelper(standardWorkFlowEntity.BaseUrl, standardWorkFlowEntity.ApiKey);

            var semaphore = new SemaphoreSlim(3); // 最大并发数3
            var tasks = new List<Task>();
            var failedCases = new List<TestCaseEntity>();

            foreach (var item in testCases)
            {
                if (string.IsNullOrEmpty(item.TestStepComplete))
                {
                    await semaphore.WaitAsync();
                    tasks.Add(Task.Run(async () =>
                    {
                        try
                        {
                            Dictionary<string, string> inputDIC = new()
                            {
                                { "module", item.Module },
                                { "testCase", item.TestName },
                                { "testSteps", item.TestCaseDetail },
                                { "expectResult", item.ExpectedResult },
                                { "precondition", item.Preconditions },
                            };
                            var postResult = await difyWorkFlowHelper.CallWorkFlow(new DefyTestCaseWorkFlowRequest()
                            {
                                response_mode = "blocking",
                                user = testAccountEntity.AccountName,
                                inputs = inputDIC
                            });
                            if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                            {
                                JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                                JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                                var outputValue = outputToken?.ToString();
                                if (!string.IsNullOrEmpty(outputValue))
                                {
                                    item.TestStepComplete = outputValue;
                                }
                                await testCaseBLL.SaveForm(item);
                            }
                            else
                            {
                                failedCases.Add(item);
                            }
                        }
                        finally
                        {
                            semaphore.Release();
                        }
                    }));
                }
            }

            await Task.WhenAll(tasks);
            if (failedCases.Count > 0)
            {
                result.Message = $"批量标准化完成，失败的测试用例数：{failedCases.Count}，用例ID为：{string.Join(",", failedCases.Select(x => x.TestId))}";
            }
            else
            {
                result.Message = "Batch standardization completed";
            }

            return result;
        }

        /// <summary>
        /// （Suit页面）单独标准化某一条testcase
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateStandardTestCase(string TestCaseId)
        {
            var item = await testCaseBLL.GetEntity(TestCaseId.ParseToLong());
            if (string.IsNullOrEmpty(item.Data.TestStepComplete))
            {
                var workFlowEntityList = await aiWorkFlowBLL.GetList(new AIWorkFlowListParam() { ProjectId = item.Data.ProjectId, WorkFlowEnum = WorkFlowEnum.StandardTestCase });
                var standardWorkFlowEntity = workFlowEntityList.Data.FirstOrDefault();
                var testAccountEntity = (await accountBLL.GetList(new AccountListParam())).Data.FirstOrDefault();
                DifyWorkFlowHelper difyWorkFlowHelper = new DifyWorkFlowHelper(standardWorkFlowEntity.BaseUrl, standardWorkFlowEntity.ApiKey);
                Dictionary<string, string> inputDIC = new()
                {
                    { "module", item.Data.Module },
                    { "testCase", item.Data.TestName },
                    { "testSteps", item.Data.TestCaseDetail },
                    { "expectResult", item.Data.ExpectedResult },
                    { "precondition", item.Data.Preconditions },
                };
                var postResult = await difyWorkFlowHelper.CallWorkFlow(new DefyTestCaseWorkFlowRequest()
                {
                    response_mode = "blocking",
                    user = testAccountEntity.AccountName,
                    inputs = inputDIC
                });
                if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                {
                    JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                    // 使用SelectToken直接获取output值，简化了层级访问
                    JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                    if (outputToken != null && !string.IsNullOrEmpty(outputToken.ToString()))
                    {
                        item.Data.TestStepComplete = outputToken.ToString();
                    }
                    return await testCaseBLL.SaveForm(item.Data);
                }
                else
                {
                    return new TData<string> { Tag = 0, Message = postResult.ResponseStr };
                }
            }
            else
            {
                return new TData<string> { Tag = 0, Message = "测试案例已经做过标准化！" };
            }
        }

        /// <summary>
        /// （Suit页面）创建Test Case 运行批次
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<RunResultVO>> CreateTestCaseRunBatch(CreateTestCaseRunBatchInput input)
        {
            LogHelper.Info($"[BatchRun] 收到请求: SuiteId={input.SuiteId}, EnvironmentId={input.EnvironmentId}, " +
                $"Modules={input.Modules}, TestCaseIds={(input.TestCaseIds != null ? string.Join(",", input.TestCaseIds) : "null")}");

            var testCases = await FetchTestCasesForBatchAsync(input);
            if (testCases.Count <= 0)
            {
                LogHelper.Warn($"[BatchRun] 未找到可运行的测试用例: SuiteId={input.SuiteId}, Modules={input.Modules}");
                // Write DebugInfo for empty test cases
                try
                {
                    var debugBll = new DebugInfoBLL();
                    await debugBll.SaveDebugInfoAsync(input.SuiteId.ParseToLong(), new List<DebugInfoEntry>
                    {
                        DebugInfoCollector.Validation(
                            message: "BatchRun found no test cases to run",
                            detail: $"SuiteId={input.SuiteId}, Modules={input.Modules}, TestCaseIds={input.TestCaseIds?.Count ?? 0}",
                            suggestion: "Ensure test cases exist and are not filtered out by module selection")
                    });
                }
                catch (Exception) { }
                return new TData<RunResultVO> { Tag = 0, Message = "No test cases found to run" };
            }

            // Spec: case-generation-pipeline-end-to-end-audit Rule 5 — reject conditional-branch
            // descriptions in TestCaseDetail BEFORE creating the batch run. Popups/retries are
            // handled automatically by the executor's _dismiss_popups helper.
            foreach (var tc in testCases)
            {
                var validationError = ValidateTestCaseDetail(tc.TestCaseDetail);
                if (!string.IsNullOrEmpty(validationError))
                {
                    LogHelper.Warn($"[BatchRun] TestCaseId={tc.Id} TestCaseDetail rejected by structural validator: {validationError}");
                    // P-Fix-ValidatorQuoteFalsePositive: include the offending case name so the
                    // user knows WHICH case blocked the whole batch (batch-level reject design).
                    return new TData<RunResultVO>
                    {
                        Tag = 0,
                        Message = $"[{tc.TestName}] {validationError}"
                    };
                }
            }

            var envId = input.EnvironmentId.ParseToLong();
            var testCaseIds = testCases.Select(tc => tc.Id ?? 0).Where(id => id > 0).ToList();

            var firstProjectId = testCases.FirstOrDefault()?.ProjectId;
            LogHelper.Info($"[BatchRun] 找到 {testCases.Count} 个用例, ProjectId={firstProjectId}, EnvironmentId={envId}, " +
                $"TestCaseIds=[{string.Join(",", testCaseIds.Take(10))}{(testCaseIds.Count > 10 ? "..." : "")}]");

            if (await testCaseCurrentRunningBLL.IsAnyCurrentlyRunning(testCaseIds, envId))
            {
                // Write DebugInfo for already-running conflict
                try
                {
                    var debugBll = new DebugInfoBLL();
                    await debugBll.SaveDebugInfoAsync(input.SuiteId.ParseToLong(), new List<DebugInfoEntry>
                    {
                        DebugInfoCollector.Validation(
                            message: "BatchRun rejected: some test cases are already running",
                            detail: $"TestCaseIds=[{string.Join(",", testCaseIds.Take(5))}], EnvironmentId={envId}",
                            suggestion: "Wait for current runs to finish or cancel them before starting a new batch")
                    });
                }
                catch (Exception) { }
                return new TData<RunResultVO> { Tag = 0, Message = "Some test cases are already running" };
            }

            ScreenNameEnum screenName = ScreenNameEnum.Single;
            bool isModuleBased = false;
            long suiteIdLong = input.SuiteId.ParseToLong();
            if (!string.IsNullOrEmpty(input.Modules))
            {
                screenName = ScreenNameEnum.Batch;
                isModuleBased = true;
            }
            else if (input.TestCaseIds != null && input.TestCaseIds.Count > 1)
            {
                screenName = ScreenNameEnum.Batch;
            }
            else if (suiteIdLong > 0 && input.TestCaseIds == null && testCases.Count > 1)
            {
                // P-Fix-SuiteOnlyBatchFetch: suite-only launch resolved multiple
                // cases from SuiteEntity.TestCaseIds — mark RunHistory as Batch
                // (parity with the explicit TestCaseIds branch above).
                screenName = ScreenNameEnum.Batch;
            }
            if (testCases.Count <= 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "No test cases found to run" };
            }

            /* P-SuiteBindingOnBatchLaunch (2026-09-06): when the launcher does not
             * pass SuiteId (e.g. project-level batch via CreateTestCaseRunBatch
             * with SuiteId=null), RunHistory rows are REUSED by
             * (TestCaseId, EnvironmentId) and keep their historical SuiteId —
             * batch 9a6615ed kept SuiteId=0 on 219/229 rows, so the Suite page
             * (filters TestCaseRunHistoryEntity by SuiteId) showed only the 10
             * rows that historically carried a suite. Auto-resolve the project's
             * suite when the project has EXACTLY ONE non-deleted suite
             * (unambiguous membership: reconcile_suite_and_runhistory keeps
             * SuiteEntity.TestCaseIds = all project cases). Multi-suite projects
             * stay SuiteId=0 unless the caller passes SuiteId explicitly
             * (ambiguous — binding every row to one suite would misbind). */
            if (suiteIdLong <= 0 && !isModuleBased)
            {
                long projectIdForSuite = input.ProjectId.ParseToLong();
                if (projectIdForSuite <= 0)
                    projectIdForSuite = testCases[0].ProjectId;
                if (projectIdForSuite > 0)
                {
                    var projectSuites = (await suiteBLL.GetList(
                        new SuiteListParam { ProjectId = projectIdForSuite.ToString() }))
                        ?.Data ?? new List<SuiteEntity>();
                    var activeSuites = projectSuites
                        .Where(s => (s.BaseIsDelete ?? 0) == 0 && (s.Id ?? 0) > 0)
                        .ToList();
                    if (activeSuites.Count == 1)
                    {
                        suiteIdLong = activeSuites[0].Id.Value;
                        LogHelper.Info($"[BatchRun] SuiteId not provided — auto-resolved to the project's only suite {suiteIdLong} (P-SuiteBindingOnBatchLaunch, projectId={projectIdForSuite})");
                    }
                    else
                    {
                        LogHelper.Info($"[BatchRun] SuiteId not provided and project has {activeSuites.Count} suites — history rows stay SuiteId=0 (pass SuiteId explicitly to bind)");
                    }
                }
            }

            if (screenName == ScreenNameEnum.Batch)
            {
                if (envId <= 0)
                {
                    LogHelper.Warn($"[BatchRun] EnvironmentId is 0/empty for batch run, SuiteId={suiteIdLong}. Test cases will run without environment context.");
                }
                else
                {
                    LogHelper.Info($"[BatchRun] Batch EnvironmentId={envId}, SuiteId={suiteIdLong}, TestCaseCount={testCases.Count}");
                }
            }
            
            var duplicateCheck = await testCaseVariableBLL.ValidateSuiteOutVariableUniquenessAsync(suiteIdLong);
            if (duplicateCheck.Tag == 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = duplicateCheck.Message };
            }

            await SaveVariableContractsBatchAsync(input.VariableContracts, testCases, suiteIdLong);

            // P0-Fix-FrontendHealthGate: check frontend reachability BEFORE generating
            // runBatchGuid and queuing any case. Batch run evidence (batch 492d18f5):
            // 56/73 (76.7%) cases failed at Step1 login with ERR_CONNECTION_REFUSED
            // because frontend (localhost:5173) was unreachable. This gate prevents
            // wasting batch run resources when the frontend is down.
            // Spec: bug-e-and-selector-best-approach
            if (envId > 0)
            {
                var envEntity = await environmentBLL.GetEntity(envId);
                var frontendUrl = envEntity?.Data?.TargetServerURL;
                if (!string.IsNullOrWhiteSpace(frontendUrl))
                {
                    var frontendReady = await WaitForFrontendReadyAsync(frontendUrl);
                    if (!frontendReady)
                    {
                        LogHelper.Warn($"[BatchRun] Frontend unreachable at {frontendUrl}. Batch aborted.");
                        return new TData<RunResultVO>
                        {
                            Tag = 0,
                            Message = $"Frontend unreachable at {frontendUrl}. Please ensure the frontend service is running, then try again."
                        };
                    }
                }
                else
                {
                    LogHelper.Warn($"[BatchRun] TargetServerURL is empty for EnvironmentId={envId}. Skipping frontend health check.");
                }
            }

            string runBatchGuid = Guid.NewGuid().ToString();
            LogHelper.Info($"[BatchRun] BatchGuid={runBatchGuid}, 开始处理 {testCases.Count} 个用例");
            PreprocessInfo batchPreprocessInfo = null;

            var preprocessInfoTask = System.Threading.Tasks.Task.Run(async () =>
            {
                try
                {
                    return await BuildBatchPreprocessInfoAsync(testCases, suiteIdLong, runBatchGuid);
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[BatchRun] BuildBatchPreprocessInfo exception: {ex.Message}");
                    return null;
                }
            });

            _ = System.Threading.Tasks.Task.Run(async () =>
            {
                try
                {
                    /* P0: only bootstrap contracts when DB has none. Never rebuild from steps
                     * on every Batch Run — that overwrote OriginalValue (e.g. AutoJob-{random} → AutoJob). */
                    var parallelTasks = testCases
                        .Select(tc => tc.Id ?? 0)
                        .Where(tcId => tcId > 0)
                        .Select(async tcId =>
                        {
                            var existing = await testCaseVariableBLL.GetByTestCaseId(tcId, suiteIdLong);
                            if (existing?.Data != null && existing.Data.Count > 0)
                            {
                                LogHelper.Info(
                                    $"[BatchRun] Skip auto-generate: TestCaseId={tcId} already has {existing.Data.Count} contracts");
                                return;
                            }

                            var steps = await testCaseVariableBLL.DecodeStepsFromDbAsync(tcId);
                            if (steps != null && steps.Any())
                            {
                                await testCaseVariableBLL.SaveVariableContractsFromStepsAsync(
                                    tcId, suiteIdLong, steps, "", autoGenerate: true);
                            }
                        });

                    await Task.WhenAll(parallelTasks);
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[BatchRun] Auto-generate variable contracts failed: {ex.Message}");
                }

                try
                {
                    var batchResult = await _preprocessService.BatchPreprocessAsync(testCaseIds, suiteIdLong, runBatchGuid);
                    if (!batchResult.Values.All(r => r.Success))
                    {
                        var failedCount = batchResult.Values.Count(r => !r.Success);
                        LogHelper.Warn($"[BatchRun] BatchPreprocess partially failed: {failedCount}/{batchResult.Values.Count} cases");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[BatchRun] BatchPreprocess exception: {ex.Message}");
                }
            });

            var processedTestSteps = new ConcurrentDictionary<long, string>();

            // P-Fix-BatchStandardize (2026-07-26): Batch run must standardize each
            // case's TestStepComplete before enqueuing, otherwise the Orchestrator
            // fails with "Not standardized" because raw TestStepComplete lacks
            // intent_hint. Single case run (CreateStandardTestCase) already does
            // this at L3024-3063; batch run was missing this step entirely.
            // Evidence: runGuid=7c85921a/0a0eb0e2 → "Orchestrator: Not standardized"
            //
            // P-Fix-BatchParallelStandardize (2026-07-29): Parallelize with
            // SemaphoreSlim(5) — serial foreach took 4-7s per case (LLM call),
            // so 10 cases = 40-70s serial wait before any case could run.
            //
            // P-Fix-BatchRunFromStart (2026-07-31): Skip this pre-standardize when
            // IsRunFromStart=true. In "start" mode the Orchestrator calls
            // StandardizeViaOpenAiAsync which uses TestCaseDetail (raw NL) as input
            // (Mode 1: split+normalize+generate intent_hint). Pre-standardizing here
            // with StandardizeTestStepsForRunStandardAsync (Mode 2: only regenerate
            // intent_hint from existing JSON) is redundant — the Orchestrator
            // overwrites the result anyway. Worse, for newly imported cases
            // TestStepComplete is empty (MakeSureImportBatchTestCase does not
            // populate it), so Mode 2 returns "TestStepComplete is empty" and the
            // case runs with null TestStepCompleteEncoded → "Not standardized" error.
            // Skipping here lets the "start" mode Orchestrator generate steps from
            // TestCaseDetail (which IS populated by the import).
            // Evidence: runGuid=d83014a9 (9 cases all failed "Not standardized").
            if (!input.IsRunFromStart)
            {
                using var standardizeSemaphore = new SemaphoreSlim(5);
                var standardizeTasks = testCases.Select(async tc =>
                {
                    await standardizeSemaphore.WaitAsync();
                    try
                    {
                        var tcId = tc.Id ?? 0;
                        if (tcId <= 0 || tc.ProjectId <= 0) return;

                        // TestCaseEntity.TestStepComplete is already Base64-encoded JSON
                        var encodedInput = tc.TestStepComplete;
                        if (string.IsNullOrEmpty(encodedInput)) return;

                        using var standardizeEngine = new OrchestratorEngine(_configuration);
                        var standardizeResult = await standardizeEngine.StandardizeTestStepsForRunStandardAsync(
                            encodedInput, tc.ProjectId, testCaseId: tcId);

                        if (standardizeResult.Success && !string.IsNullOrEmpty(standardizeResult.StandardizedSteps))
                        {
                            processedTestSteps[tcId] = standardizeResult.StandardizedSteps;
                            LogHelper.Info($"[BatchRun] TestCaseId={tcId} standardized OK (length={standardizeResult.StandardizedSteps.Length})");
                        }
                        else
                        {
                            LogHelper.Warn($"[BatchRun] TestCaseId={tcId} standardize failed: {standardizeResult.ErrorMessage}");
                        }
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Warn($"[BatchRun] TestCaseId={tc.Id} standardize exception: {ex.Message}");
                    }
                    finally
                    {
                        standardizeSemaphore.Release();
                    }
                }).ToList();
                await Task.WhenAll(standardizeTasks);
            }
            else
            {
                LogHelper.Info($"[BatchRun] IsRunFromStart=true, skipping pre-standardize (Orchestrator 'start' mode will standardize from TestCaseDetail)");
            }

            await CreateOrUpdateRunHistoryBatchAsync(testCases, new Dictionary<long, string>(processedTestSteps), screenName, suiteIdLong, input.EnvironmentId.ParseToLong(), runBatchGuid, input.IsRunFromStart);

            if (!isModuleBased)
            {
                var suiteEntity = await suiteBLL.GetEntity(suiteIdLong);
                if (suiteEntity?.Data != null)
                {
                    suiteEntity.Data.BaseModifyTime = DateTime.Now;
                    await suiteBLL.SaveForm(suiteEntity.Data);
                }
            }

            if (preprocessInfoTask != null)
            {
                batchPreprocessInfo = await preprocessInfoTask;
            }

            /* P-Fix-SmoothBatchRun: 入队后立即触发 DirectRun 前 N 个独立 case（不等 AutoJob tick）
             *
             * 根因（batch run 调度卡死）：
             *   - 旧逻辑：CreateTestCaseRunBatch 入队后直接 return，所有 case 等 AutoJob 5s tick 调度
             *   - AutoJob tick 间隔 5s，并发判断有 DB 时序竞态 + 静态缓存滞后
             *   - 如果 AutoJob 卡死或并发判断错误（看到幽灵 5 条），77 个 NoStart case 永远不被调度
             *
             * 新逻辑：
             *   - 入队后立即对独立 case（非 Deferred）调 TryDirectRunOrchestratorAsync
             *   - 并发限制：activeRunningCount < maxConcurrent 才启动
             *   - 启动失败的 case 留 NoStart 给 AutoJob 兜底
             *
             * 收益：
             *   - Batch run 启动后立即有 N 个 case 在跑，不等 5s tick
             *   - 减轻 AutoJob 调度压力（只调剩余的 N 个）
             *   - 即使 AutoJob 卡死，前 N 个 case 已在跑，不会全部卡 NoStart
             *
             * 注意：TryDirectRunOrchestratorAsync 内部会再次检查并发（GetActiveRunningCountAsync），
             * 并发满时不会重复启动 case（保留 NoStart 状态等 AutoJob）。
             */
            try
            {
                var firstProjectIdValue = testCases.FirstOrDefault()?.ProjectId ?? 0L;
                if (firstProjectIdValue > 0)
                {
                    var maxConcurrent = await GetProjectMaxConcurrentAsync(firstProjectIdValue);
                    /* P-Fix-BatchBurst (2026-08-31): Launch at most maxConcurrent independent cases
                     * via DirectRun — NOT all of them.
                     *
                     * Root cause of the 2026-08-31 batch burst (batch 8d794698, 840 cases):
                     * the old code fired TryDirectRunOrchestratorAsync for ALL cases. Its internal
                     * concurrency check (GetActiveRunningCountAsync < maxConcurrent) reads the
                     * memory run-lock count, which is only acquired deep inside ExecuteCaseAsync —
                     * seconds AFTER the check. 840 fire-and-forget tasks all read Active=0 in the
                     * same instant and all passed → 52+ cases Running within 2 minutes (log evidence
                     * 13:37:21: scheduler believed Holding=2/2 while DB CurrentRunning=52), exhausting
                     * the machine → login/step timeouts → 182 failures.
                     *
                     * Fix: bound the immediate-launch count to the free slot count. The remaining
                     * NoStart cases are scheduled by the AutoJob tick (30s), which enforces the
                     * two-tier concurrency limit correctly. This keeps the "start immediately,
                     * don't wait for the first tick" benefit without the TOCTOU race. */
                    var activeCount = await GetActiveRunningCountAsync(firstProjectIdValue);
                    int freeSlots = Math.Max(0, maxConcurrent - activeCount);
                    var independentCases = testCases.Where(tc => tc.Id.HasValue).Take(freeSlots).ToList();
                    LogHelper.Info($"[BatchRun] Launching {independentCases.Count}/{testCases.Count(tc => tc.Id.HasValue)} independent cases via DirectRun (maxConcurrent={maxConcurrent}, active={activeCount}, freeSlots={freeSlots}; rest stay NoStart for AutoJob)");

                    foreach (var tc in independentCases)
                    {
                        var tcId = tc.Id ?? 0;
                        if (tcId <= 0) continue;

                        /* 查 RunHistory 取 RunHistoryId（刚入队的 NoStart case）
                         * 同 testCaseId 可能有多条 NoStart，取最新一条 */
                        var recentRunHistory = await testCaseRunHistoryBLL.GetList(new TestCaseRunHistoryParam
                        {
                            TestCaseIdList = new List<long> { tcId },
                            SuiteId = suiteIdLong
                        });
                        var latestNoStart = recentRunHistory?.Data?
                            .Where(r => r.RunStatus == TestCaseRunStatus.NoStart)
                            .OrderByDescending(r => r.Id)
                            .FirstOrDefault();
                        if (latestNoStart == null) continue;

                        var runMode = input.IsRunFromStart ? "start" : "standard";
                        /* TryDirectRunOrchestratorAsync 内部判断并发，并发满则跳过
                         * （case 留 NoStart 给 AutoJob 兜底）。fire-and-forget 启动 */
                        _ = Task.Run(async () =>
                        {
                            try
                            {
                                await TryDirectRunOrchestratorAsync(
                                    tcId,
                                    suiteIdLong,
                                    envId,
                                    firstProjectIdValue,
                                    latestNoStart.Id.ToString(),
                                    runMode);
                            }
                            catch (Exception directEx)
                            {
                                LogHelper.Warn($"[BatchRun] Immediate DirectRun failed for TestCaseId={tcId}: {directEx.Message} (case 留 NoStart 给 AutoJob 兜底)");
                            }
                        });
                    }
                }
            }
            catch (Exception directRunEx)
            {
                LogHelper.Warn($"[BatchRun] Immediate DirectRun 触发失败（不阻塞 batch run 返回，case 留 NoStart 给 AutoJob）: {directRunEx.Message}");
            }

            return new TData<RunResultVO> { Tag = 1, Data = new RunResultVO { RunBatchGuid = runBatchGuid, PreprocessInfo = batchPreprocessInfo } };
        }

        /// <summary>
        /// Theme 5: Enqueue all imported (NotRun) test cases for a project.
        ///
        /// Called by:
        ///   - Python pipeline Stage 12 (auto_execute) with explicit TestCaseIds
        ///     from case_import_report.json
        ///   - Harness Console "Execute all imported cases" CTA banner with
        ///     just ProjectId (enqueues ALL cases with RunResult=NotRun)
        ///
        /// Transitions cases from RunResult=NotRun → RunStatus=NoStart so
        /// AutoJob can pick them up for execution. Uses
        /// TestCaseEnqueueService.EnqueueTestCaseBatchAsync (same path as
        /// CreateTestCaseRunBatch) for dependency resolution + login mutex.
        /// </summary>
        /// <param name="input">ProjectId (required), EnvironmentId (required),
        /// SuiteId (optional), TestCaseIds (optional — when empty, enqueues
        /// ALL project cases)</param>
        /// <returns>BatchEnqueueResult with TotalEnqueued / TotalFailed</returns>
        [HttpPost]
        public async Task<TData<BatchEnqueueResult>> EnqueueAllForProject(EnqueueAllForProjectInput input)
        {
            LogHelper.Info(
                $"[EnqueueAllForProject] enter — projectId={input?.ProjectId ?? "(null)"}, "
                + $"environmentId={input?.EnvironmentId ?? "(null)"}, "
                + $"suiteId={input?.SuiteId ?? "(null)"}, "
                + $"testCaseIds={(input?.TestCaseIds != null ? input.TestCaseIds.Count : 0)}");

            if (string.IsNullOrEmpty(input?.ProjectId))
            {
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "ProjectId is required" };
            }

            long projectIdLong = input.ProjectId.ParseToLong();
            long envIdLong = input.EnvironmentId.ParseToLong();
            long suiteIdLong = input.SuiteId.ParseToLong();

            if (envIdLong <= 0)
            {
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "EnvironmentId is required and must be > 0" };
            }

            // Fetch test cases — either the specific IDs passed (from Python
            // auto_execute) or ALL cases for the project (from the CTA banner).
            List<TestCaseEntity> testCases;
            if (input.TestCaseIds != null && input.TestCaseIds.Count > 0)
            {
                var list = await testCaseBLL.GetList(new TestCaseListParam
                {
                    TestCaseIds = input.TestCaseIds.ToList()
                });
                testCases = list?.Data ?? new List<TestCaseEntity>();
            }
            else
            {
                var list = await testCaseBLL.GetList(new TestCaseListParam
                {
                    ProjectId = input.ProjectId
                });
                testCases = list?.Data ?? new List<TestCaseEntity>();
            }

            if (testCases.Count <= 0)
            {
                LogHelper.Warn($"[EnqueueAllForProject] no test cases found — projectId={input.ProjectId}");
                return new TData<BatchEnqueueResult>
                {
                    Tag = 0,
                    Message = "No test cases found for this project"
                };
            }

            LogHelper.Info(
                $"[EnqueueAllForProject] found {testCases.Count} cases — projectId={input.ProjectId}, "
                + $"envId={envIdLong}, suiteId={suiteIdLong}");

            // Build enqueue requests — AllowNoStartUpdate=true so cases that
            // are already NoStart can be re-enqueued (idempotent). CleanCurrentRunning
            // =true to clear stale running records. ForceExecution=false so
            // currently-running cases are NOT re-enqueued (safe).
            var requests = testCases
                .Where(tc => tc.Id.HasValue && tc.Id.Value > 0)
                .Select(tc => new EnqueueTestCaseRequest
                {
                    TestCaseId = tc.Id.Value,
                    EnvironmentId = envIdLong,
                    SuiteId = suiteIdLong,
                    ScreenName = ScreenNameEnum.Single,
                    AllowNoStartUpdate = true,
                    CleanCurrentRunning = true,
                    ResetRunTimes = true,
                })
                .ToList();

            if (requests.Count <= 0)
            {
                return new TData<BatchEnqueueResult>
                {
                    Tag = 0,
                    Message = "No valid test case IDs to enqueue"
                };
            }

            var batchResult = await _enqueueService.EnqueueTestCaseBatchAsync(requests, suiteIdLong);

            LogHelper.Info(
                $"[EnqueueAllForProject] exit — projectId={input.ProjectId}, "
                + $"enqueued={batchResult.TotalEnqueued}, failed={batchResult.TotalFailed}, "
                + $"batchRunId={batchResult.BatchRunId}");

            return new TData<BatchEnqueueResult>
            {
                Tag = batchResult.TotalFailed > 0 && batchResult.TotalEnqueued == 0 ? 0 : 1,
                Message = batchResult.TotalFailed > 0
                    ? $"Enqueued {batchResult.TotalEnqueued}, failed {batchResult.TotalFailed}"
                    : $"Enqueued {batchResult.TotalEnqueued} case(s) successfully",
                Data = batchResult
            };
        }

        /// <summary>
        /// Spec: case-generation-pipeline-end-to-end-audit Rule 5 — TestCaseDetail Structural Validator
        ///
        /// Rejects TestCaseDetail inputs containing conditional-branch descriptions.
        /// Forbidden keywords: "Retry...if" / "if...then" / "while...do" / "unless" / "depending on"
        ///                    / "如果...就" / "重试" / "当...时"
        /// NOT forbidden (legal in wait/verify operations): "when" / "until" / "wait" / "Wait until"
        /// </summary>
        /// <param name="detail">TestCaseDetail input string to validate</param>
        /// <returns>Error message string if validation fails, null if validation passes</returns>
        /* P-Fix-ValidatorQuoteFalsePositive (2026-08-31): made static (pure function,
         * no instance state) so unit tests can invoke it via reflection.
         *
         * Sanitization: quoted spans ('...', "...", “...”, ‘...’) are stripped BEFORE
         * conditional-branch keyword matching. Evidence: batch run rejected when a
         * TestCaseDetail step was "Verify error message '当 allmcptool=0 时，testcaseid
         * 不能为空' appears" — the 当...时 is part of the expected UI error TEXT (quoted
         * expected-result data), not a conditional instruction. Stripping quoted content
         * removes such false positives while still catching real conditional-branch
         * phrasing written as step instructions (outside quotes). */
        internal static string ValidateTestCaseDetail(string detail)
        {
            if (string.IsNullOrEmpty(detail))
            {
                return null;
            }

            var sanitized = Regex.Replace(
                detail,
                @"'[^']*'|""[^""]*""|“[^”]*”|‘[^’]*’",
                string.Empty);

            // Spec Rule 5: exhaustive list of conditional-branch keywords.
            // Sequence/time words (when/until/wait) are intentionally NOT matched.
            var conditionalBranchPatterns = new[]
            {
                new { Pattern = @"Retry\s+\w+\s+if", Keyword = "Retry...if", Options = RegexOptions.IgnoreCase },
                /* P-Fix-IfThenMultiWord: \w+ only matched single-word conditions
                 * ("if error then"), missing "if validation fails then click Cancel".
                 * Bounded non-greedy match allows multi-word conditions. */
                new { Pattern = @"if\s+(?!shown\b)[^.\r\n]{1,50}?\s+then", Keyword = "if...then", Options = RegexOptions.IgnoreCase },
                new { Pattern = @"while\s+\w+\s+do", Keyword = "while...do", Options = RegexOptions.IgnoreCase },
                new { Pattern = @"\bunless\b", Keyword = "unless", Options = RegexOptions.IgnoreCase },
                new { Pattern = @"depending on", Keyword = "depending on", Options = RegexOptions.IgnoreCase },
                new { Pattern = @"如果.{0,30}就", Keyword = "如果...就", Options = RegexOptions.None },
                new { Pattern = @"重试", Keyword = "重试", Options = RegexOptions.None },
                new { Pattern = @"当.{0,30}时", Keyword = "当...时", Options = RegexOptions.None }
            };

            foreach (var p in conditionalBranchPatterns)
            {
                if (Regex.IsMatch(sanitized, p.Pattern, p.Options))
                {
                    return "TestCaseDetail contains conditional-branch description (matched keyword: '" + p.Keyword + "'). " +
                           "Please split into atomic steps: 'Click Y button' + 'Verify Z' instead of 'Retry clicking Y if Z appears'. " +
                           "Popups and retries are handled automatically by the executor's _dismiss_popups helper.";
                }
            }

            return null;
        }

        /// <summary>
        /// P0-Fix-FrontendHealthGate: Check if the frontend (TargetServerURL) is
        /// reachable before starting a batch run. Retries up to 3 times with
        /// 30s interval if the first attempt fails.
        ///
        /// Batch run evidence (batch 492d18f5, 73 cases):
        ///   - 56/73 (76.7%) failed at Step1 login with ERR_CONNECTION_REFUSED
        ///   - Root cause: frontend (localhost:5173) was unreachable due to
        ///     three-service restart timing conflict
        ///
        /// This gate prevents wasting batch run resources when the frontend is
        /// down. The URL comes from TestEnvironmentEntity.TargetServerURL —
        /// the same URL used by PostTestCaseToAIAgentJob.PreExec_BuildPayload
        /// for MCP execution.
        ///
        /// Spec: bug-e-and-selector-best-approach
        /// </summary>
        /// <param name="frontendUrl">TargetServerURL from TestEnvironmentEntity</param>
        /// <param name="maxRetries">Max retry attempts (default 3)</param>
        /// <param name="retryIntervalMs">Retry interval in ms (default 30000)</param>
        /// <returns>True if frontend returned HTTP 200; False if all retries failed</returns>
        private async Task<bool> WaitForFrontendReadyAsync(
            string frontendUrl,
            int maxRetries = 3,
            int retryIntervalMs = 30000)
        {
            if (string.IsNullOrWhiteSpace(frontendUrl))
            {
                LogHelper.Warn("[BatchRun] WaitForFrontendReady: frontendUrl is empty, skipping check.");
                return true; // Don't block batch if URL is not configured
            }

            // Normalize URL — ensure it has a scheme
            string checkUrl = frontendUrl.TrimEnd('/');
            if (!checkUrl.StartsWith("http://") && !checkUrl.StartsWith("https://"))
            {
                checkUrl = "http://" + checkUrl;
            }

            using (var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(10) })
            {
                for (int attempt = 1; attempt <= maxRetries; attempt++)
                {
                    try
                    {
                        var response = await httpClient.GetAsync(checkUrl, HttpCompletionOption.ResponseHeadersRead);
                        if (response.IsSuccessStatusCode)
                        {
                            if (attempt > 1)
                            {
                                LogHelper.Info($"[BatchRun] Frontend recovered after {attempt - 1} retry (url={checkUrl})");
                            }
                            else
                            {
                                LogHelper.Info($"[BatchRun] Frontend health check passed (url={checkUrl}, retries=0)");
                            }
                            return true;
                        }
                        else
                        {
                            LogHelper.Warn($"[BatchRun] Frontend health check attempt {attempt}/{maxRetries}: HTTP {(int)response.StatusCode} (url={checkUrl})");
                        }
                    }
                    catch (Exception ex) when (ex is HttpRequestException || ex is TaskCanceledException)
                    {
                        LogHelper.Warn($"[BatchRun] Frontend health check attempt {attempt}/{maxRetries}: {ex.GetType().Name} — {ex.Message} (url={checkUrl})");
                    }

                    if (attempt < maxRetries)
                    {
                        LogHelper.Info($"[BatchRun] Waiting {retryIntervalMs / 1000}s before retry {attempt + 1}/{maxRetries}...");
                        await Task.Delay(retryIntervalMs);
                    }
                }
            }

            LogHelper.Error($"[BatchRun] Frontend unreachable after {maxRetries} attempts (url={checkUrl}). Batch will be aborted.");
            return false;
        }

        /// <summary>
        /// P-Fix-SuiteOnlyBatchFetch: resolve the suite→case mapping from
        /// SuiteEntity.TestCaseIds (canonical comma-separated list maintained by
        /// suite save + reconcile jobs). TestCaseService.ListFilter deliberately
        /// returns an EMPTY set when SuiteId is set but TestCaseIds is empty (safe
        /// default for page queries), so callers must never pass SuiteId alone
        /// into GetList — suite-only batch launches previously always hit
        /// "No test cases found to run".
        /// </summary>
        private async Task<List<TestCaseEntity>> FetchCasesBySuiteIdAsync(string suiteId)
        {
            var result = new List<TestCaseEntity>();
            var suiteIdLong = suiteId.ParseToLong();
            if (suiteIdLong <= 0)
            {
                return result;
            }
            var suite = (await suiteBLL.GetEntity(suiteIdLong))?.Data;
            if (suite == null || string.IsNullOrEmpty(suite.TestCaseIds))
            {
                return result;
            }
            var suiteCaseIds = suite.TestCaseIds
                .Split(',', StringSplitOptions.RemoveEmptyEntries)
                .Select(s => s.Trim())
                .Where(s => long.TryParse(s, out _))
                .ToList();
            if (!suiteCaseIds.Any())
            {
                return result;
            }
            var getTestCaseList = await testCaseBLL.GetList(new TestCaseListParam { TestCaseIds = suiteCaseIds });
            return getTestCaseList.Data ?? result;
        }

        private async Task<List<TestCaseEntity>> FetchTestCasesForBatchAsync(CreateTestCaseRunBatchInput input)
        {
            List<TestCaseEntity> testCases = new List<TestCaseEntity>();

            if (!string.IsNullOrEmpty(input.Modules))
            {
                var modules = input.Modules.Split(',', StringSplitOptions.RemoveEmptyEntries).ToList();
                if (modules.Any())
                {
                    var GetTestCaseList = await testCaseBLL.GetList(new TestCaseListParam());
                    if (GetTestCaseList != null && GetTestCaseList.Data != null && GetTestCaseList.Data.Any())
                    {
                        /* P7-Fix(v2): Web 界面 batch run 永远不过滤 IsLockQuery。
                         * 用户明确逻辑：
                         *   - Web 界面 batch run（本入口）：任何时候都不需要 IsLockQuery=true 过滤
                         *     · IsRunFromStart=true  → 入队所有 case，强制 RFS（重新标准化）
                         *     · IsRunFromStart=false → 入队所有 case，走 standard 路径
                         *   - CLI batch run（CliRunBLL）：保持只关 IsLockQuery=true 的过滤
                         * 之前无差别过滤 IsLockQuery，导致未锁定 case 永远无法从界面触发。 */
                        testCases = GetTestCaseList.Data
                            .Where(e => e != null && modules.Contains(e.Module ?? "未分类"))
                            .ToList();
                    }
                }
            }
            else if (input.TestCaseIds != null && input.TestCaseIds.Any())
            {
                var GetTestCaseList = await testCaseBLL.GetList(new TestCaseListParam { TestCaseIds = input.TestCaseIds.ToList() });
                testCases = GetTestCaseList.Data;
            }
            else
            {
                testCases = await FetchCasesBySuiteIdAsync(input.SuiteId);
            }

            return testCases;
        }

        private async Task SaveVariableContractsBatchAsync(string variableContracts, List<TestCaseEntity> testCases, long suiteId)
        {
            if (string.IsNullOrEmpty(variableContracts) || suiteId <= 0)
            {
                return;
            }

            try
            {
                var variableContractsObj = Newtonsoft.Json.JsonConvert.DeserializeObject<VariableContracts>(variableContracts);
                if (variableContractsObj != null && variableContractsObj.Variables != null)
                {
                    var variablesByTestCaseId = variableContractsObj.Variables.GroupBy(v => v.TestCaseId).ToDictionary(g => g.Key, g => g.ToList());
                    foreach (var item in testCases)
                    {
                        if (variablesByTestCaseId.TryGetValue(item.Id.ToString(), out var variables))
                        {
                            var testCaseVariables = new VariableContracts { Variables = variables };
                            var testCaseVariableContracts = Newtonsoft.Json.JsonConvert.SerializeObject(testCaseVariables);
                            await testCaseVariableBLL.SaveVariableContracts(item.Id.Value, suiteId, testCaseVariableContracts);
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error("批量保存变量契约失败", ex);
            }
        }

        private async Task CreateOrUpdateRunHistoryBatchAsync(List<TestCaseEntity> testCases, Dictionary<long, string> processedTestSteps, ScreenNameEnum screenName, long suiteId, long environmentId, string runBatchGuid, bool isRunFromStart = false)
        {
            var requests = testCases.Select(item => new EnqueueTestCaseRequest
            {
                TestCaseId = item.Id.Value,
                EnvironmentId = environmentId,
                SuiteId = suiteId,
                ScreenName = screenName,
                TestStepCompleteEncoded = processedTestSteps.ContainsKey(item.Id.Value) ? processedTestSteps[item.Id.Value] : null,
                AllowNoStartUpdate = true,
                ResetRunTimes = true,
                CleanCurrentRunning = true,
                RunBatchGuid = runBatchGuid,
                /* P6-Fix: 传递 IsRunFromStart 到 enqueue。
                 * 之前 batch run 不传 RFS 标志，导致所有 case 走标准/锁定脚本路径，
                 * 前端"勾选 RFS"无效。现在 isRunFromStart=true 时，AutoJob 会触发重新标准化。 */
                IsRunFromStart = isRunFromStart,
            }).ToList();

            var batchResult = await _enqueueService.EnqueueTestCaseBatchAsync(requests, suiteId);

            LogHelper.Info($"[BatchRun] 入队完成: BatchRunId={batchResult.BatchRunId}, " +
                $"Enqueued={batchResult.TotalEnqueued}, Failed={batchResult.TotalFailed}" +
                (batchResult.TotalFailed > 0
                    ? $". Failures: {string.Join("; ", batchResult.Results.Where(r => r.Tag == 0).Select(r => r.Message))}"
                    : ""));

            // Write DebugInfo for enqueue failures
            if (batchResult.TotalFailed > 0)
            {
                try
                {
                    var debugBll = new DebugInfoBLL();
                    var failedDetails = batchResult.Results
                        .Where(r => r.Tag == 0)
                        .Select(r => $"TestCaseId={r.TestCaseId}: {r.Message}")
                        .ToList();
                    await debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                    {
                        DebugInfoCollector.ExecutionFailed(
                            reason: $"BatchRun enqueue partially failed: {batchResult.TotalFailed}/{batchResult.TotalEnqueued + batchResult.TotalFailed} cases",
                            expectedValue: "All cases enqueued successfully",
                            actualValue: $"{batchResult.TotalFailed} cases failed: {string.Join("; ", failedDetails.Take(3))}",
                            suggestion: "Check if test cases are already running or have missing configuration")
                    }, runBatchGuid);
                }
                catch (Exception debugEx)
                {
                    LogHelper.Warn($"[BatchRun] DebugInfo write failed: {debugEx.Message}");
                }
            }

            /* 入队后逐个并发判断 + 直接调 Orchestrator（按 TestCaseId 去重，避免重复启动）
               只对 NoStart（独立）用例调用 DirectRun，跳过 Deferred（依赖）用例，
               Deferred 用例由 DownstreamTriggerService 在上游完成后释放为 NoStart 再执行 */
            /* P-Fix-SmoothBatchRun: 旧版 foreach 遍历所有 84 个 NoStart case 都试 DirectRun，
             * 导致 Active(MemoryLock) 超过 maxConcurrent。修复：foreach 中先并发检查，
             * 并发满则 break（剩余 case 留 NoStart 给 AutoJob tick 兜底）。*/
            var seenTestCaseIds = new HashSet<long>();
            var firstProjectIdForLoop = testCases.FirstOrDefault()?.ProjectId ?? 0L;
            var maxConcurrentForLoop = firstProjectIdForLoop > 0
                ? await GetProjectMaxConcurrentAsync(firstProjectIdForLoop)
                : 2;
            foreach (var enqueueResult in batchResult.Results.Where(r => r.Tag == 1 && !string.IsNullOrEmpty(r.RunHistoryId)))
            {
                /* P-Fix-SmoothBatchRun: 并发已满则 break，不再继续触发 DirectRun
                 * （剩余 case 留 NoStart 给 AutoJob tick 兜底）。*/
                var activeNow = await GetActiveRunningCountAsync(firstProjectIdForLoop);
                if (activeNow >= maxConcurrentForLoop)
                {
                    LogHelper.Info($"[BatchRun] 并发已满 Active={activeNow}/{maxConcurrentForLoop}, 停止触发 DirectRun (剩余 case 留 NoStart 给 AutoJob)");
                    break;
                }

                if (!seenTestCaseIds.Add(enqueueResult.TestCaseId))
                {
                    LogHelper.Warn($"[BatchRun] Duplicate TestCaseId={enqueueResult.TestCaseId} in results, skipping duplicate DirectRun");
                    continue;
                }

                // Skip Deferred cases — they must wait for upstream to complete before execution
                if (enqueueResult.RunHistoryEntity?.RunStatus == TestCaseRunStatus.Deferred)
                {
                    LogHelper.Info($"[BatchRun] TestCaseId={enqueueResult.TestCaseId} is Deferred, skipping DirectRun (waiting for upstream)");
                    continue;
                }

                var tc = testCases.FirstOrDefault(t => t.Id == enqueueResult.TestCaseId);
                if (tc == null) continue;

                /* Tier B: runMode 取自本 Suite RunHistory.IsLockQuery，不再读 Case.IsLockQuery */
                /* P-Fix-BatchRunFromStart (2026-07-31): runMode must be "start" when
                 * IsRunFromStart=true, otherwise the Orchestrator runs in "standard"
                 * mode and skips standardization (needsStandardization = runMode == "start").
                 * For newly imported cases (TestStepComplete empty, TestCaseDetail populated),
                 * "standard" mode fails with "testStepComplete is not standardized JSON"
                 * because there's no standardized JSON to parse.
                 * "start" mode calls StandardizeViaOpenAiAsync which uses TestCaseDetail
                 * (raw NL) as input → generates structured JSON from scratch.
                 * Evidence: runGuid=d83014a9 — 9 cases all failed "Not standardized"
                 * because runMode was hardcoded to "standard" regardless of IsRunFromStart. */
                var runMode = enqueueResult.RunHistoryEntity?.IsLockQuery == true ? "lock" : (isRunFromStart ? "start" : "standard");
                await TryDirectRunOrchestratorAsync(
                    enqueueResult.TestCaseId, suiteId, environmentId,
                    tc.ProjectId, enqueueResult.RunHistoryId, runMode);
            }
        }
        
        /// <summary>
        /// 处理测试用例变量替换
        /// 
        /// 【核心设计原则】
        /// Run From Start = 标准化 + Run From Standard
        /// 不管从哪里启动，Run From Start 都会先把 Case 标准化，然后执行 Run From Standard
        /// 
        /// 【执行模式判断逻辑】
        /// - IsLockQuery == true → Lock 模式（不进行变量替换，使用原始 TestStepComplete）
        ///   Lock 模式的脚本执行在 PostTestCaseToAIAgentJob 中处理
        ///   那里会从 LockTestCaseQueryEntity 获取 GenPhase_TestScript 并用全局变量替换
        /// - IsLockQuery == false → RunFromStandard 模式（使用 TestStepComplete）
        ///   （RunFromStart 的 Case 会先被标准化，标准化后 TestStepComplete 不为空）
        /// </summary>
        private async Task<string> ProcessTestCaseVariables(TestCaseEntity testCase, long suiteId, long environmentId, ExecutionPlanService executionPlanService)
        {
            try
            {
                YiSha.Service.AIMCPPlaywright.VariableReplacementHelper.TestCaseExecutionType executionType;
                string genPhaseScript = null;
                
                executionType = YiSha.Service.AIMCPPlaywright.VariableReplacementHelper.TestCaseExecutionType.TemplatePreserve;
                
                LogHelper.Info($"CaseId={testCase.Id}, ExecutionType={executionType}");

                var (processedContent, deterministicMapping) = await YiSha.Service.AIMCPPlaywright.VariableReplacementHelper.ProcessTestCaseVariables(
                    executionType,
                    testCase.Id.Value,
                    suiteId,
                    testCase.IsLockQuery,
                    testCase.TestStepComplete,
                    testCase.TestCaseDetail,
                    genPhaseScript,
                    _configuration);

                return processedContent;
            }
            catch (Exception ex)
            {
                LogHelper.Error("处理测试用例变量失败", ex);
                return Base64Encode(testCase.TestCaseDetail);
            }
        }
        
        /// <summary>
        /// Base64 解码
        /// </summary>
        /// <param name="base64String">Base64编码字符串</param>
        /// <returns>解码后的字符串</returns>
        private string Base64Decode(string base64String)
        {
            if (string.IsNullOrEmpty(base64String))
                return base64String;
            
            try
            {
                byte[] bytes = Convert.FromBase64String(base64String);
                return Encoding.UTF8.GetString(bytes);
            }
            catch
            {
                return base64String; // 如果不是 Base64，直接返回
            }
        }
        
        /// <summary>
        /// Base64 编码
        /// </summary>
        /// <param name="plainText">原始字符串</param>
        /// <returns>Base64编码后的字符串</returns>
        private string Base64Encode(string plainText)
        {
            if (string.IsNullOrEmpty(plainText))
                return plainText;
            
            byte[] bytes = Encoding.UTF8.GetBytes(plainText);
            return Convert.ToBase64String(bytes);
        }
        
        /// <summary>
        /// (TestCase页面)直接run testcase
        /// [Run from start]
        /// </summary>
        /// <param name="TestCaseId">测试用例ID</param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="variableContracts">变量契约JSON</param>
        /// <param name="suiteId">套件ID</param>
        /// <returns></returns>
        /// <remarks>
        /// 功能说明：运行测试用例，支持变量契约的保存
        /// 输入：
        /// - TestCaseId：测试用例ID
        /// - environmentId：环境ID
        /// - variableContracts：变量契约JSON字符串（可选）
        /// - suiteId：套件ID（可选）
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：运行历史ID
        /// 页面使用：TestCase页面调用，运行测试用例
        /// </remarks>
        [HttpPost]
        public async Task<TData<RunResultVO>> CreateTestCaseRun(string TestCaseId, string environmentId, string variableContracts = null, string suiteId = null)
        {
            var testCaseIdLong = TestCaseId.ParseToLong();
            var environmentIdLong = environmentId.ParseToLong();
            var suiteIdLong = suiteId.ParseToLong();

            /* Theme 3: Credential-validation guard — reject placeholder account
             * usernames BEFORE dispatching the MCP login, so no wasted browser
             * session is spawned for a misconfigured environment. */
            var credError = await ValidateEnvironmentCredentials(environmentIdLong);
            if (credError != null)
            {
                return new TData<RunResultVO> { Tag = 0, Message = credError };
            }

            if (await testCaseCurrentRunningBLL.IsCurrentlyRunning(testCaseIdLong, environmentIdLong))
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Test case is already running" };
            }

            var testCase = await testCaseBLL.GetEntity(testCaseIdLong);
            if (testCase?.Data == null)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Test case not found" };
            }

            /* Spec: deprecate-run-from-start-for-harness
             * Run From Start 不再重新标准化。标准化已迁移到 harness 阶段。
             * 若 TSC 为空（未标准化），阻止运行，引导用户先 Re-harness。
             * 保留已有的 TSC、变量契约、IntentHint，仅做清 lock + AI 路由执行。 */
            if (string.IsNullOrEmpty(testCase.Data.TestStepComplete))
            {
                LogHelper.Warn($"[RunFromStart] TestCaseId={TestCaseId} TSC is empty, blocking run");
                return new TData<RunResultVO>
                {
                    Tag = 0,
                    Message = "TSC 为空，请先 Re-harness 标准化 / TSC is empty, please Re-harness first"
                };
            }

            string runBatchGuid = null;
            PreprocessInfo preprocessInfo = null;

            var duplicateCheck = await testCaseVariableBLL.ValidateSuiteOutVariableUniquenessAsync(suiteIdLong);
            if (duplicateCheck.Tag == 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = duplicateCheck.Message };
            }

            runBatchGuid = Guid.NewGuid().ToString();

            /* Spec: 保留 autoGenerate=true 触发 smart-sync（slot-match 合并）。
             * 新增变量 → INSERT；已存在槽位（TestCaseId + ContractType + step_no）→ UPDATE；
             * 删除的步骤对应变量 → 软删除。用户编辑的 UserVarName 不会被覆盖。 */
            try
            {
                var steps = await testCaseVariableBLL.DecodeStepsFromDbAsync(testCaseIdLong);
                await testCaseVariableBLL.SaveVariableContractsFromStepsAsync(
                    testCaseIdLong, suiteIdLong, steps, variableContracts, autoGenerate: true);
                LogHelper.Info($"[RunFromStart] 变量合约 smart-sync 完成 for TestCaseId={TestCaseId}");
            }
            catch (Exception ex) when (ex.Message.Contains("duplicate Out"))
            {
                return new TData<RunResultVO> { Tag = 0, Message = ex.Message };
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RunFromStart] 变量合约保存失败 for TestCaseId={TestCaseId}: {ex.Message}");
            }

            try
            {
                    var preprocessResult = await _preprocessService.PreprocessAsync(testCaseIdLong, suiteIdLong, runBatchGuid);
                    if (!preprocessResult.Success)
                    {
                        LogHelper.Warn($"[RunFromStart] Preprocess failed for TestCaseId={TestCaseId}: {preprocessResult.ErrorMessage}");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[RunFromStart] Preprocess exception for TestCaseId={TestCaseId}: {ex.Message}");
                }
                try
                {
                    preprocessInfo = await BuildPreprocessInfoAsync(testCaseIdLong, suiteIdLong, runBatchGuid);
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[RunFromStart] BuildPreprocessInfo failed for TestCaseId={TestCaseId}: {ex.Message}");
                }

            /* Spec: 不再传递 TestStepCompleteEncoded — Run From Start 保留已有 TSC，
             * 不重新标准化。Orchestrator 会从 TestCaseEntity.TestStepComplete 读取。 */
            var result = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
            {
                TestCaseId = testCaseIdLong,
                EnvironmentId = environmentIdLong,
                SuiteId = suiteIdLong,
                ScreenName = ScreenNameEnum.Single,
                VariableContracts = variableContracts,
                AutoGenerateVariableContracts = false,
                TestStepCompleteEncoded = null,
                RunBatchGuid = runBatchGuid,
                IsRunFromStart = true,
                CleanCurrentRunning = true,
                CleanLockRecords = true,
            });

            /* 入队后并发判断 + 直接调 Orchestrator */
            var projectId = testCase.Data.ProjectId;
            await TryDirectRunOrchestratorAsync(testCaseIdLong, suiteIdLong, environmentIdLong, projectId, result.RunHistoryId, "start");

            return new TData<RunResultVO> { Tag = result.Tag, Message = result.Message, Data = new RunResultVO { RunHistoryId = result.RunHistoryId, RunGuid = result.RunHistoryEntity?.RunGuid, RunBatchGuid = runBatchGuid ?? result.RunHistoryEntity?.RunBatchGuid, PreprocessInfo = preprocessInfo } };
        }
        /// <summary>
        /// (Monitor页面)Monitor页面直接run testcase 
        /// [Run from start]
        /// </summary>
        /// <param name="TestCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="suiteId">套件ID（可选，用于变量替换）</param>
        /// <param name="IsMandatoryExecution">是否强制执行</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<RunResultVO>> CreateTestCaseMonitorRun(string TestCaseId, string environmentId, string suiteId = null, bool IsMandatoryExecution = false, bool enableRecording = false)
        {
            if (string.IsNullOrEmpty(TestCaseId) || TestCaseId.ParseToLong() <= 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Invalid TestCaseId" };
            }

            if (string.IsNullOrEmpty(environmentId) || environmentId.ParseToLong() <= 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Invalid EnvironmentId" };
            }

            var testCase = await testCaseBLL.GetEntity(TestCaseId.ParseToLong());
            if (testCase?.Data == null)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Test case not found" };
            }

            // WriteBack Completed 状态不再阻止 Run From Start
            // 用户要求：writeback=1 的也要能 run from start，重新探索站点结构
            // Spec update: Run From Start 不再重新标准化，仅清 lock + AI 路由执行。
            // 标准化请使用 Re-harness This Case。
            if (testCase.Data.IsWriteBackCompleted)
            {
                LogHelper.Info($"[RunFromStart] TestCaseId={TestCaseId} IsWriteBackCompleted=true, proceeding with lock cleanup");
            }

            /* Spec: deprecate-run-from-start-for-harness
             * Run From Start 不再重新标准化。若 TSC 为空（未标准化），阻止运行，
             * 引导用户先 Re-harness。保留已有的 TSC、变量契约、IntentHint。 */
            if (string.IsNullOrEmpty(testCase.Data.TestStepComplete))
            {
                LogHelper.Warn($"[RunFromStart] TestCaseId={TestCaseId} TSC is empty, blocking Monitor run");
                return new TData<RunResultVO>
                {
                    Tag = 0,
                    Message = "TSC 为空，请先 Re-harness 标准化 / TSC is empty, please Re-harness first"
                };
            }

            var suiteIdLong = suiteId.ParseToLong();

            /* 生成 RunBatchGuid，用于变量预处理和 Trace 追踪 */
            var runBatchGuid = Guid.NewGuid().ToString();

            var result = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
            {
                TestCaseId = TestCaseId.ParseToLong(),
                EnvironmentId = environmentId.ParseToLong(),
                SuiteId = suiteIdLong,
                ForceExecution = IsMandatoryExecution,
                Priority = 1000,
                IsRunFromStart = true,
                CleanCurrentRunning = true,
                CleanLockRecords = true,
                ResetRunTimes = true,
                TestStepCompleteEncoded = null,
                RunBatchGuid = runBatchGuid,
            });

            /* 入队后变量预处理：解析 Out 变量中的内置变量（{timestamp} 等），写入 ResolvedValue
             * 必须在 TryDirectRunOrchestratorAsync 之前，这样 GenPhase 能读到 ResolvedValue 做变量替换 */
            try
            {
                var preprocessResult = await _preprocessService.PreprocessAsync(TestCaseId.ParseToLong(), suiteIdLong, runBatchGuid);
                if (!preprocessResult.Success)
                {
                    LogHelper.Warn($"[RunFromStart] Preprocess failed for TestCaseId={TestCaseId}: {preprocessResult.ErrorMessage}");
                }
                else
                {
                    LogHelper.Info($"[RunFromStart] Preprocess completed for TestCaseId={TestCaseId}, resolved {preprocessResult.ResolvedValueMap?.Count ?? 0} variables");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RunFromStart] Preprocess exception for TestCaseId={TestCaseId}: {ex.Message}");
            }

            /* 入队后并发判断 + 直接调 Orchestrator */
            var projectId = testCase.Data.ProjectId;
            await TryDirectRunOrchestratorAsync(TestCaseId.ParseToLong(), suiteIdLong, environmentId.ParseToLong(), projectId, result.RunHistoryId, "start", enableRecording);

            return new TData<RunResultVO> { Tag = result.Tag, Message = result.Message, Data = new RunResultVO { RunHistoryId = result.RunHistoryId, RunGuid = result.RunHistoryEntity?.RunGuid, RunBatchGuid = runBatchGuid } };
        }
        /// <summary>
        /// 标准化运行测试用例
        /// [Run from Standardized Steps]
        /// </summary>
        /// <param name="input">运行参数</param>
        /// <returns></returns>
        /// <remarks>
        /// 功能说明：标准化运行测试用例，支持变量契约的保存
        /// 输入：
        /// - input：运行参数，包含测试用例ID、环境ID、标准化步骤、变量契约和套件ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：运行历史ID
        /// 页面使用：TestCaseDetail页面调用，标准化运行测试用例
        /// </remarks>
        [HttpPost]
        public async Task<TData<RunResultVO>> CreateTestCaseStandardRun(CreateTestCaseStandardRunInput input)
        {
            if (string.IsNullOrEmpty(input.Id) || input.Id.ParseToLong() <= 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Invalid TestCaseId" };
            }

            if (string.IsNullOrEmpty(input.EnvironmentId) || input.EnvironmentId.ParseToLong() <= 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Invalid EnvironmentId" };
            }

            var testCaseIdLong = input.Id.ParseToLong();
            var environmentIdLong = input.EnvironmentId.ParseToLong();

            /* Theme 3: Credential-validation guard — reject placeholder account
             * usernames BEFORE dispatching the MCP login, so no wasted browser
             * session is spawned for a misconfigured environment. Runs after the
             * EnvironmentId non-empty check above passes. */
            var credError = await ValidateEnvironmentCredentials(environmentIdLong);
            if (credError != null)
            {
                return new TData<RunResultVO> { Tag = 0, Message = credError };
            }

            if (await testCaseCurrentRunningBLL.IsCurrentlyRunning(testCaseIdLong, environmentIdLong))
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Test case is already running" };
            }

            var testCase = await testCaseBLL.GetEntity(testCaseIdLong);
            if (testCase?.Data == null)
            {
                return new TData<RunResultVO> { Tag = 0, Message = "Test case not found" };
            }

            /* P-Fix-PatternA: When input.TestStepComplete is null/empty (e.g., test script or API client
             * doesn't send it), load from DB (TestCaseEntity.TestStepComplete) to ensure standardization
             * and execution have steps to work with.
             * Without this fix, Run Standard mode skips standardization (hasSteps=false), and the
             * orchestrator may parse 0 steps from stale/empty RunHistory.TestStepComplete, leading to
             * "Unknown failure - no detailed error information available" (Pattern A, ~30 cases). */
            if (input.TestStepComplete == null || input.TestStepComplete.Count == 0)
            {
                try
                {
                    var dbSteps = await testCaseVariableBLL.DecodeStepsFromDbAsync(testCaseIdLong);
                    if (dbSteps != null && dbSteps.Count > 0)
                    {
                        input.TestStepComplete = dbSteps;
                        LogHelper.Info(
                            $"[RunFromStandard] TestCaseId={input.Id} loaded {dbSteps.Count} steps from DB " +
                            $"(input.TestStepComplete was null/empty)");
                    }
                    else
                    {
                        LogHelper.Warn(
                            $"[RunFromStandard] TestCaseId={input.Id} input.TestStepComplete is null AND DB has no steps " +
                            $"- standardization will be skipped, execution will likely fail with 'parsed 0 steps'");
                    }
                }
                catch (Exception exDb)
                {
                    LogHelper.Warn(
                        $"[RunFromStandard] TestCaseId={input.Id} failed to load steps from DB: {exDb.Message}");
                }
            }

            var suiteIdLong = input.SuiteId.ParseToLong();
            string runBatchGuid = null;
            PreprocessInfo preprocessInfo = null;

            var duplicateCheck = await testCaseVariableBLL.ValidateSuiteOutVariableUniquenessAsync(suiteIdLong);
            if (duplicateCheck.Tag == 0)
            {
                return new TData<RunResultVO> { Tag = 0, Message = duplicateCheck.Message };
            }

            runBatchGuid = Guid.NewGuid().ToString();

            try
            {
                await SaveCascadeVariableContractsAsync(testCaseIdLong, suiteIdLong, input.VariableContracts);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RunFromStandard] 级联变量合约保存失败 for TestCaseId={input.Id}: {ex.Message}");
            }

            try
            {
                var existingVarResult = await testCaseVariableBLL.GetList(new YiSha.Model.Param.AIMCPPlaywright.TestCaseVariableListParam { TestCaseId = testCaseIdLong });
                bool hasExistingVariables = existingVarResult?.Data != null && existingVarResult.Data.Any();
                if (!hasExistingVariables)
                {
                    await SaveVariableContractsForRunAsync(testCaseIdLong, suiteIdLong, input.VariableContracts, input.TestStepComplete);
                    LogHelper.Info($"[RunFromStandard] 变量合约保存完成 for TestCaseId={input.Id}");
                }
                else
                {
                    LogHelper.Info($"[RunFromStandard] TestCaseId={input.Id} 已有变量契约，跳过重复保存");
                }
            }
            catch (Exception ex) when (ex.Message.Contains("duplicate Out"))
            {
                return new TData<RunResultVO> { Tag = 0, Message = ex.Message };
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RunFromStandard] 变量合约保存失败 for TestCaseId={input.Id}: {ex.Message}");
            }

            try
            {
                var preprocessResult = await _preprocessService.PreprocessAsync(testCaseIdLong, suiteIdLong, runBatchGuid);
                if (!preprocessResult.Success)
                {
                    LogHelper.Warn($"[RunFromStandard] Preprocess failed for TestCaseId={input.Id}: {preprocessResult.ErrorMessage}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RunFromStandard] Preprocess exception for TestCaseId={input.Id}: {ex.Message}");
            }
            try
            {
                preprocessInfo = await BuildPreprocessInfoAsync(testCaseIdLong, suiteIdLong, runBatchGuid);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RunFromStandard] BuildPreprocessInfo failed for TestCaseId={input.Id}: {ex.Message}");
            }

            /* v6.0 P1: Run Standard 也触发 LLM 标准化 (Mode 2: 只重新生成 intent_hint)
             * 跟 Run From Start 行为一致 (都用 01-StandardizeTestSteps-System.txt prompt)
             * 区别: Run From Start 用 TestCaseDetail 作 input (Mode 1);
             *       Run Standard 用当前 TestStepComplete 作 input (Mode 2, 保留用户编辑)
             * 失败时 graceful degradation: 不设置 TestStepCompleteEncoded, 让 ResolveTestStepCompleteEncoded 自动从 TestStepComplete 转换 */
            string standardizedStepsForRunStandard = null;
            try
            {
                var projectIdForStandardize = testCase.Data.ProjectId;
                var hasSteps = input.TestStepComplete != null && input.TestStepComplete.Count > 0;
                if (projectIdForStandardize > 0 && hasSteps)
                {
                    /* List<TestCaseSteps> → JSON → Base64 (跟 ResolveTestStepCompleteEncoded 一致) */
                    var testStepEntity = new TestStepEntity { steps = input.TestStepComplete };
                    var rawJson = JsonConvert.SerializeObject(testStepEntity);
                    var encodedInput = SecurityHelper.Base64Encoded(rawJson);

                    using var standardizeEngine = new OrchestratorEngine(_configuration);
                    var standardizeResult = await standardizeEngine.StandardizeTestStepsForRunStandardAsync(
                        encodedInput, projectIdForStandardize, testCaseId: testCaseIdLong);

                    if (standardizeResult.Success && !string.IsNullOrEmpty(standardizeResult.StandardizedSteps))
                    {
                        standardizedStepsForRunStandard = standardizeResult.StandardizedSteps;
                        LogHelper.Info(
                            $"[RunFromStandard] TestCaseId={input.Id} 重新标准化完成 (intent_hint regenerated, " +
                            $"length={standardizeResult.StandardizedSteps.Length})");
                    }
                    else
                    {
                        LogHelper.Warn(
                            $"[RunFromStandard] TestCaseId={input.Id} 标准化失败，使用原 TestStepComplete: " +
                            $"{standardizeResult.ErrorMessage}");
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[RunFromStandard] TestCaseId={input.Id} 标准化异常，使用原 TestStepComplete", ex);
            }

            var enqueueRequest = new EnqueueTestCaseRequest
            {
                TestCaseId = testCaseIdLong,
                EnvironmentId = environmentIdLong,
                SuiteId = suiteIdLong,
                ScreenName = ScreenNameEnum.Single,
                Priority = 1000,
                CleanCurrentRunning = true,
                IsRunFromStart = false,  // Run Standard: 不触发 PostTestCaseToAIAgentJob 的 Dify 标准化 (已在上面完成)
                VariableContracts = input.VariableContracts,
                AutoGenerateVariableContracts = false,
                TestStepsForVariableContracts = input.TestStepComplete,
                TestStepComplete = input.TestStepComplete,
                ReferenceTestCaseIds = input.ReferenceTestCaseIds,
                StaleThresholdMinutes = 5,
                AllowNoStartUpdate = true,
            };
            if (!string.IsNullOrEmpty(standardizedStepsForRunStandard))
            {
                /* 治本方案：Run Standard 标准化后，把变量契约（parameter, contractType）合并回标准化后的 steps
                 * 原因：LLM 标准化只关注 intent_hint，会丢失 parameter, contractType 字段，
                 *   导致后续 SaveVariableContractsFromStepsAsync 提取不到变量契约，
                 *   进而覆盖或删除 TestCaseVariable 表的已有 OriginalValue（变量"消失"现象）。
                 * 修复：按 step_no 匹配原始 input.TestStepComplete，补全 parameter, contractType。
                 * 用 JObject 处理，保留 intent_hint 等其他字段不丢失。
                 * 额外：合并后的 steps 必须同步到 TestStepsForVariableContracts，并开启 AutoGenerate，
                 *   否则入队仍用无 parameter 的 input.TestStepComplete，写入 0 条契约并 orphan-delete 删库。 */
                try
                {
                    var standardizedJson = SecurityHelper.Base64Decoded(standardizedStepsForRunStandard);
                    var standardizedObj = Newtonsoft.Json.Linq.JObject.Parse(standardizedJson);
                    var standardizedSteps = standardizedObj["steps"] as Newtonsoft.Json.Linq.JArray;

                    if (standardizedSteps != null && standardizedSteps.Count > 0
                        && input.TestStepComplete != null && input.TestStepComplete.Any())
                    {
                        var originalByStepNo = input.TestStepComplete
                            .Where(s => s.step_no > 0)
                            .ToDictionary(s => s.step_no, s => s);

                        int mergedCount = 0;
                        foreach (var stdStep in standardizedSteps)
                        {
                            int stdStepNo = (int)(stdStep["step_no"] ?? 0);
                            if (stdStepNo > 0 && originalByStepNo.TryGetValue(stdStepNo, out var origStep))
                            {
                                bool changed = false;
                                var paramToken = stdStep["parameter"];
                                if ((paramToken == null || string.IsNullOrEmpty(paramToken.ToString())) && !string.IsNullOrEmpty(origStep.parameter))
                                {
                                    stdStep["parameter"] = origStep.parameter;
                                    changed = true;
                                }
                                var contractToken = stdStep["contractType"];
                                if (contractToken == null && origStep.contractType.HasValue)
                                {
                                    stdStep["contractType"] = (int)origStep.contractType.Value;
                                    changed = true;
                                }
                                if (changed) mergedCount++;
                            }
                        }

                        if (mergedCount > 0)
                        {
                            standardizedStepsForRunStandard = SecurityHelper.Base64Encoded(standardizedObj.ToString(Newtonsoft.Json.Formatting.None));
                            LogHelper.Info($"[RunFromStandard] TestCaseId={input.Id} 合并变量契约到标准化 steps: {mergedCount} 个步骤补全了 parameter/contractType");
                        }
                    }

                    /* 将合并后的 steps 同步给变量契约保存路径，避免用空 parameter 列表覆盖删库 */
                    var mergedStepEntity = JsonConvert.DeserializeObject<TestStepEntity>(
                        SecurityHelper.Base64Decoded(standardizedStepsForRunStandard));
                    if (mergedStepEntity?.steps != null && mergedStepEntity.steps.Count > 0)
                    {
                        enqueueRequest.TestStepsForVariableContracts = mergedStepEntity.steps;
                        int withParam = mergedStepEntity.steps.Count(s => !string.IsNullOrEmpty(s.parameter));
                        if (withParam > 0)
                        {
                            enqueueRequest.AutoGenerateVariableContracts = true;
                            LogHelper.Info(
                                $"[RunFromStandard] TestCaseId={input.Id} synced merged steps to TestStepsForVariableContracts " +
                                $"(steps={mergedStepEntity.steps.Count}, withParameter={withParam}, AutoGenerate=true)");
                        }
                    }
                }
                catch (Exception exMerge)
                {
                    LogHelper.Warn($"[RunFromStandard] TestCaseId={input.Id} 合并变量契约异常: {exMerge.Message}");
                }

                enqueueRequest.TestStepCompleteEncoded = standardizedStepsForRunStandard;
            }
            else if (input.TestStepComplete != null
                     && input.TestStepComplete.Any(s => !string.IsNullOrEmpty(s.parameter)))
            {
                /* 未重新标准化时，仍允许从 steps.parameter 自动生成契约，避免 VariableContracts 为空时跳过保存 */
                enqueueRequest.AutoGenerateVariableContracts = true;
            }
            var result = await _enqueueService.EnqueueTestCaseAsync(enqueueRequest);

            /* 入队后并发判断 + 直接调 Orchestrator（公共方法统一处理）
             * Tier B: runMode 取自本 Suite RunHistory.IsLockQuery，不再读 Case.IsLockQuery
             * runMode 语义:
             *   lock     = IsLockQuery=true, 全部步骤锁定, 强制走 LockRoute
             *   standard = IsLockQuery=false, Orchestrator 自动判断 AIRoute/AIWithLockedRoute
             *              (AutoStepLock=true + 有 IsStepLock 步骤 → AIWithLockedRoute)
             *              (AutoStepLock=false 或无锁定步骤 → AIRoute)
             */
            var runMode = result.RunHistoryEntity?.IsLockQuery == true ? "lock" : "standard";
            var projectId = testCase.Data.ProjectId;
            await TryDirectRunOrchestratorAsync(testCaseIdLong, suiteIdLong, environmentIdLong, projectId, result.RunHistoryId, runMode, input.EnableRecording);

            return new TData<RunResultVO> { Tag = result.Tag, Message = result.Message, Data = new RunResultVO { RunHistoryId = result.RunHistoryId, RunGuid = result.RunHistoryEntity?.RunGuid, RunBatchGuid = runBatchGuid ?? result.RunHistoryEntity?.RunBatchGuid, PreprocessInfo = preprocessInfo } };
        }

        /// <summary>
        /// Theme 3 — Credential-validation guard.
        ///
        /// Returns null if the environment's bound account has real (non-placeholder)
        /// credentials, or an error message string if the account's username is a
        /// placeholder (e.g. "INVALID!@#$", "test_user", empty). Call this BEFORE
        /// dispatching the MCP login so no wasted browser session is spawned.
        ///
        /// Root cause: 3 case runs failed with "MCP login failed: Check credentials
        /// (user=INVALID!@#$)" because the AgentAccountSecret record bound to the
        /// environment had a placeholder AccountName. The execution entry validated
        /// EnvironmentId non-empty but never validated the bound account's username.
        ///
        /// Note: the account actually used by the MCP login is AgentAccountSecretEntity
        /// (table AgentAccountSecret), selected by EnvironmentId — see OrchestratorEngine
        /// where `name = agentSecret.AccountName`. AccountEntity has NO EnvironmentId and
        /// is only used for Dify workflow user tagging, so it is NOT the record to validate.
        ///
        /// The guard MUST NOT throw — it returns null (valid) or a string (error).
        /// Any account-loading exception is caught and returned as a generic
        /// "Failed to validate environment credentials" error (fail-safe, not fail-open).
        /// </summary>
        /// <param name="environmentId">Environment id parsed from the run request.</param>
        /// <returns>null if credentials look real; otherwise an error message.</returns>
        private async Task<string> ValidateEnvironmentCredentials(long environmentId)
        {
            if (environmentId <= 0)
            {
                // EnvironmentId non-empty validation is handled by the caller; with no
                // environment there is no bound account to inspect. Return null and let
                // the existing downstream "Invalid EnvironmentId"/"not configured" checks run.
                return null;
            }

            try
            {
                // Load the environment record, then its bound account.
                var environmentResult = await environmentBLL.GetEntity(environmentId);
                if (environmentResult?.Data == null)
                {
                    // Environment record not found — let the orchestrator's existing
                    // "Environment record not found" check surface the clear message.
                    return null;
                }

                var accountListResult = await agentAccountSecretBLL.GetList(
                    new AgentAccountSecretListParam { EnvironmentId = environmentId });
                var accounts = accountListResult?.Data;

                if (accounts == null || accounts.Count == 0)
                {
                    // No account bound to environment — let the orchestrator's existing
                    // "AgentAccountSecret not configured" check surface the clear message.
                    return null;
                }

                // Pick the account the orchestrator would use: prefer IsDefault, else the
                // first one (mirrors AgentAccountSecretService fallback selection).
                var account = accounts.FirstOrDefault(a => a.IsDefault == true) ?? accounts[0];

                var username = account.AccountName;
                if (IsPlaceholderUsername(username))
                {
                    return $"Environment account has placeholder credentials (Username='{username}') — bind a real account before running";
                }

                return null;
            }
            catch (Exception ex)
            {
                // Fail-safe: any load/validation exception returns an error so the run is
                // blocked rather than proceeding with potentially-bad credentials.
                return $"Failed to validate environment credentials: {ex.Message}";
            }
        }

        /// <summary>
        /// Theme 3 — Pure placeholder-username check (case-insensitive).
        ///
        /// Made public/static so unit tests can exercise every placeholder pattern
        /// deterministically without touching the database. Returns true if
        /// <paramref name="username" /> looks like a placeholder that must be rejected
        /// before the MCP login tool is dispatched.
        /// </summary>
        public static bool IsPlaceholderUsername(string username)
        {
            if (string.IsNullOrWhiteSpace(username))
            {
                return true;
            }

            var lower = username.ToLowerInvariant();

            if (lower.Contains("invalid")) return true;
            if (lower.Contains("placeholder")) return true;
            if (lower.Contains("test_user")) return true;
            if (lower.Contains("dummy")) return true;
            if (lower.Contains("changeme")) return true;
            if (lower == "todo") return true;
            if (lower.Contains("!@#$")) return true;
            if (lower.StartsWith("your_")) return true;
            if (lower.EndsWith("_here")) return true;
            if (lower.EndsWith("@example.com")) return true;

            return false;
        }

        private async Task SaveVariableContractsForRunAsync(long testCaseId, long suiteId, string variableContracts, List<YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult.TestCaseSteps> testStepComplete)
        {
            await testCaseVariableBLL.SaveVariableContractsFromStepsAsync(testCaseId, suiteId, testStepComplete, variableContracts, autoGenerate: true);
        }

        private async Task SaveCascadeVariableContractsAsync(long testCaseId, long suiteId, string variableContracts)
        {
            if (suiteId <= 0 || string.IsNullOrEmpty(variableContracts))
            {
                return;
            }

            var inVarNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                var contracts = Newtonsoft.Json.JsonConvert.DeserializeObject<VariableContracts>(variableContracts);
                if (contracts?.Variables != null)
                {
                    foreach (var v in contracts.Variables)
                    {
                        if (string.Equals(v.ContractType, "In", StringComparison.OrdinalIgnoreCase)
                            && !string.IsNullOrEmpty(v.UserVarName))
                        {
                            inVarNames.Add(v.UserVarName);
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[SaveCascadeVariableContracts] Failed to parse VariableContracts for TestCaseId={testCaseId}: {ex.Message}");
                return;
            }

            if (!inVarNames.Any())
            {
                LogHelper.Info($"[SaveCascadeVariableContracts] No In variables found for TestCaseId={testCaseId}, skip cascade.");
                return;
            }

            LogHelper.Info($"[SaveCascadeVariableContracts] TestCaseId={testCaseId} has {inVarNames.Count} In variables: [{string.Join(", ", inVarNames)}]");

            var suiteEntity = await suiteBLL.GetEntity(suiteId);
            if (suiteEntity?.Data == null || string.IsNullOrEmpty(suiteEntity.Data.TestCaseIds))
            {
                LogHelper.Warn($"[SaveCascadeVariableContracts] Suite {suiteId} has no TestCaseIds.");
                return;
            }

            var allCaseIds = suiteEntity.Data.TestCaseIds
                .Split(',', StringSplitOptions.RemoveEmptyEntries)
                .Select(s => long.TryParse(s.Trim(), out var id) ? id : 0)
                .Where(id => id > 0 && id != testCaseId)
                .Distinct()
                .ToList();

            if (!allCaseIds.Any())
            {
                LogHelper.Info($"[SaveCascadeVariableContracts] No other cases in Suite {suiteId}.");
                return;
            }

            var manager = new TestCaseVariableManager();
            var savedCount = 0;

            foreach (var providerCaseId in allCaseIds)
            {
                try
                {
                    var steps = await testCaseVariableBLL.DecodeStepsFromDbAsync(providerCaseId);
                    if (steps == null || !steps.Any())
                    {
                        continue;
                    }

                    bool stepsNeedSave = false;
                    var autoContracts = manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId);
                    if (autoContracts?.Variables == null || !autoContracts.Variables.Any())
                    {
                        continue;
                    }

                    var providerOutVars = autoContracts.Variables
                        .Where(v => string.Equals(v.ContractType, "Out", StringComparison.OrdinalIgnoreCase)
                                 && !string.IsNullOrEmpty(v.UserVarName))
                        .Select(v => v.UserVarName)
                        .ToHashSet(StringComparer.OrdinalIgnoreCase);

                    var matchedVars = inVarNames.Intersect(providerOutVars, StringComparer.OrdinalIgnoreCase).ToList();
                    if (!matchedVars.Any())
                    {
                        continue;
                    }

                    LogHelper.Info($"[SaveCascadeVariableContracts] Case {providerCaseId} provides Out variables: [{string.Join(", ", matchedVars)}], saving its variable contracts.");

                    var contractsJson = Newtonsoft.Json.JsonConvert.SerializeObject(autoContracts);
                    await testCaseVariableBLL.SaveVariableContractsFromStepsAsync(
                        providerCaseId, suiteId, steps, contractsJson, autoGenerate: true);
                    savedCount++;
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[SaveCascadeVariableContracts] Failed to save variable contracts for provider Case {providerCaseId}: {ex.Message}");
                }
            }

            LogHelper.Info($"[SaveCascadeVariableContracts] Cascade complete: saved {savedCount} provider case(s) for TestCaseId={testCaseId}.");
        }

        private async Task<PreprocessInfo> BuildPreprocessInfoAsync(long testCaseId, long suiteId, string runBatchGuid)
        {
            var varResult = await testCaseVariableBLL.GetByTestCaseId(testCaseId, suiteId);
            var variables = varResult?.Data;
            if (variables == null || !variables.Any())
            {
                return new PreprocessInfo { HasVariables = false };
            }

            var outVars = variables
                .Where(v => v.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(v.UserVarName))
                .OrderBy(v => v.step_no ?? 0)
                .Select((v, i) => new PreprocessVariableItem
                {
                    UserVarName = v.UserVarName,
                    OriginalValue = v.OriginalValue,
                    ResolvedValue = !string.IsNullOrEmpty(v.ResolvedValue) && !string.IsNullOrEmpty(v.LastRunBatchGuid) ? v.ResolvedValue : null,
                    Order = i + 1
                }).ToList();

            var inVars = variables
                .Where(v => v.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(v.UserVarName))
                .OrderBy(v => v.step_no ?? 0)
                .Select((v, i) => new PreprocessVariableItem
                {
                    UserVarName = v.UserVarName,
                    OriginalValue = v.OriginalValue,
                    ResolvedValue = !string.IsNullOrEmpty(v.ResolvedValue) && !string.IsNullOrEmpty(v.LastRunBatchGuid) ? v.ResolvedValue : null,
                    Order = i + 1
                }).ToList();

            return new PreprocessInfo
            {
                HasVariables = outVars.Count > 0 || inVars.Count > 0,
                OutVariables = outVars,
                InVariables = inVars
            };
        }

        private async Task<PreprocessInfo> BuildBatchPreprocessInfoAsync(List<TestCaseEntity> testCases, long suiteId, string runBatchGuid)
        {
            var allOutVars = new List<PreprocessVariableItem>();
            var allInVars = new List<PreprocessVariableItem>();
            var cascadeCases = new List<PreprocessCascadeItem>();
            int outOrder = 0;
            int inOrder = 0;

            var allSuiteVars = await testCaseVariableBLL.GetBySuiteId(suiteId);
            var varsByCase = (allSuiteVars ?? new List<TestCaseVariableEntity>())
                .GroupBy(v => v.TestCaseId)
                .ToDictionary(g => g.Key, g => g.ToList());

            foreach (var tc in testCases)
            {
                var tcId = tc.Id ?? 0;
                if (tcId <= 0) continue;

                if (!varsByCase.TryGetValue(tcId, out var variables) || !variables.Any()) continue;

                var caseOutVars = variables
                    .Where(v => v.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(v.UserVarName))
                    .ToList();

                if (caseOutVars.Any())
                {
                    cascadeCases.Add(new PreprocessCascadeItem
                    {
                        TestCaseId = tcId,
                        TestCaseName = tc.TestName ?? "",
                        ProvidedVariables = caseOutVars.Select(v => v.UserVarName).ToList()
                    });
                }

                foreach (var v in caseOutVars.OrderBy(v => v.step_no ?? 0))
                {
                    outOrder++;
                    allOutVars.Add(new PreprocessVariableItem
                    {
                        UserVarName = v.UserVarName,
                        OriginalValue = v.OriginalValue,
                        ResolvedValue = !string.IsNullOrEmpty(v.ResolvedValue) && !string.IsNullOrEmpty(v.LastRunBatchGuid) ? v.ResolvedValue : null,
                        Order = outOrder
                    });
                }

                foreach (var v in variables.Where(v => v.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(v.UserVarName)).OrderBy(v => v.step_no ?? 0))
                {
                    inOrder++;
                    allInVars.Add(new PreprocessVariableItem
                    {
                        UserVarName = v.UserVarName,
                        OriginalValue = v.OriginalValue,
                        ResolvedValue = !string.IsNullOrEmpty(v.ResolvedValue) && !string.IsNullOrEmpty(v.LastRunBatchGuid) ? v.ResolvedValue : null,
                        Order = inOrder
                    });
                }
            }

            return new PreprocessInfo
            {
                HasVariables = allOutVars.Count > 0 || allInVars.Count > 0,
                OutVariables = allOutVars,
                InVariables = allInVars,
                CascadeCases = cascadeCases
            };
        }

        /* P0-G5 (Spec: MCPPlaywright-RunGuid-Stability-Spec.md): 已删除 dead private methods
         * CreateNewRunHistoryAsync 和 UpdateExistingRunHistoryAsync（L3065-L3134）。
         * 原因：无调用者，CreateTestCaseStandardRun 已改用 _enqueueService.EnqueueTestCaseAsync。
         * 同名方法在 TestCaseEnqueueService.cs 中是活代码，不受影响。 */
        /// <summary>
        /// 将testcase 标记为监视模式，只对本次运行起作用，运行完后状态会重置
        /// </summary>
        /// <param name="TestCaseIds"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> MarkAsMonitorRun(List<string> TestCaseIds)
        {
            List<string> ClearList = new List<string>();
            foreach (var testCaseId in TestCaseIds)
            {

                var checkResult = testCaseId.ParseToLong();
                if (checkResult > 0)
                {
                    ClearList.Add(testCaseId);
                }
            }
            if (ClearList.Any())
            {
                await testCaseBLL.MarkAsMonitor(string.Join(",", ClearList));
                return new TData { Tag = 1 };
            }
            else
            {
                return new TData { Tag = 0, Message = "测试案例Id无效！" };
            }
        }
        /// <summary>
        /// 获取锁定脚本
        /// </summary>
        /// <param name="testCaseId"></param>
        /// <param name="suiteId">Suite ID（Tier B 建议必填）</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<LockTestCaseQueryEntity>>> GetLockTestCaseScript(string testCaseId, string suiteId = null)
        {
            var suiteIdLong = suiteId.ParseToLong();
            var testCaseList = await _lockStatusProvider.GetLockedStepsAsync(testCaseId.ParseToLong(), suiteIdLong);
            // 过滤掉 IsStepLock = true 的记录，只返回真正的锁定脚本
            //var nonStepLockRecords = testCaseList.Data.Where(l => !l.IsStepLock).ToList();

            return testCaseList;
        }

        /// <summary>
        /// （Suit页面）锁定testcase 的脚本
        /// </summary>
        /// <param name="testCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="suiteId">Suite ID（强制必填，隔离锁范围）</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> LockTestCaseQuery(string testCaseId, string environmentId, string suiteId)
        {
            var suiteIdLong = suiteId.ParseToLong();
            if (suiteIdLong <= 0)
            {
                return new TData { Tag = 0, Message = "suiteId is required" };
            }

            // P0-Perf: 轻量投影取最新 RunHistory，避免 GetList SELECT *（ActualResult/TestStepComplete）
            // Tier A: (TestCaseId + EnvironmentId + SuiteId) 三元组门禁
            var historyResult = await testCaseRunHistoryBLL.GetLatestForLockGateAsync(
                testCaseId.ParseToLong(), environmentId.ParseToLong(), suiteIdLong);
            var testCaseRunHistoryEntity = historyResult?.Data;
            if (testCaseRunHistoryEntity == null)
            {
                return new TData { Tag = 0, Message = "No run history found for this test case in the current suite" };
            }
            //如果运行结果为失败，则不能锁定脚本
            if (testCaseRunHistoryEntity.RunResult != TestCaseRunResult.Success)
            {
                return new TData { Tag = 0, Message = "只有运行成功的测试用例才能锁定" };
            }
            if (testCaseRunHistoryEntity.IsLockQuery)
            {
                return new TData { Tag = 0, Message = "测试用例已经锁定" };
            }

            //lock test case query
            var lockResult = await testCaseRunResultBLL.LockTestCaseQuery(testCaseRunHistoryEntity.RunGuid, suiteIdLong);

            if (lockResult.Tag == 1)
            {
                return new TData() { Tag = 1 };
            }
            else
            {
                return new TData() { Tag = 0, Message = lockResult.Message };
            }
        }
        /// <summary>
        /// （Suit页面）解锁testcase 的脚本
        /// </summary>
        /// <param name="testCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="suiteId">Suite ID（强制必填，仅清当前 Suite 的锁）</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> UnlockTestCaseQuery(string testCaseId, string environmentId, string suiteId)
        {
            var suiteIdLong = suiteId.ParseToLong();
            if (suiteIdLong <= 0)
            {
                return new TData { Tag = 0, Message = "suiteId is required" };
            }

            var unlockResult = await _batchLockProcessor.UnlockAllAsync(
                testCaseId.ParseToLong(), environmentId ?? string.Empty, suiteIdLong);
            if (unlockResult.Tag != 1)
            {
                return new TData() { Tag = 0, Message = unlockResult.Message ?? "Failed to unlock" };
            }
            return new TData() { Tag = 1 };
        }
        /// <summary>
        /// （Suit页面）下载test case 的可执行脚本
        /// </summary>
        /// <param name="testCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<string>> DownLoadTestCaseQuery(string testCaseId, string environmentId)
        {
            var testCaseEntity = await testCaseRunHistoryBLL.GetEntity(testCaseId.ParseToLong(), environmentId.ParseToLong());
            List<BaseTestCaseRunResultEntity> caseQueryList = [];
            var testCaseQueryList = await testCaseRunResultBLL.GetList(new TestCaseRunResultListParam { RunGuid = testCaseEntity.Data.RunGuid, EnvironmentId = environmentId.ParseToLong() });
            caseQueryList = testCaseQueryList.Data.Select(x => (BaseTestCaseRunResultEntity)x).OrderBy(x => x.BaseCreateTime).ToList();
            StringBuilder pythonScript = new StringBuilder();
            string indent = "    ";
            foreach (var query in caseQueryList)
            {
                if (query.TestSteps.ToLower().StartsWith("end")
                    || query.TestSteps.ToLower().StartsWith("start")
                    || query.TestSteps.ToLower().StartsWith("workflow"))
                { continue; }
                var currentScript = SecurityHelper.Base64Decoded(query.TestScript);
                // Python代码缩进格式化
                var formatCurrentScript = currentScript.Replace("import json", "").Replace("import re", "").Replace("import uuid", "").Replace("import asyncio", "").Replace("async def __exec__():", "").Replace("return json.dumps({\"status\": \"passed\"})", "");
                using (StringReader reader = new StringReader(formatCurrentScript))
                {
                    string line;
                    while ((line = reader.ReadLine()) != null)
                    {
                        pythonScript.AppendLine(indent + line);
                    }
                }
            }

            //创建脚本文件夹
            string queryDir = "Resource" + Path.DirectorySeparatorChar + "TestCaseQuery" + Path.DirectorySeparatorChar + DateTime.Now.ToString("yyyy-MM-dd").Replace('-', Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar + DateTime.Now.ToString("HHmmssffff") + Path.DirectorySeparatorChar;
            string absoluteQueryDir = Path.Combine(GlobalContext.HostingEnvironment.ContentRootPath, queryDir);
            if (!Directory.Exists(absoluteQueryDir))
            {
                Directory.CreateDirectory(absoluteQueryDir);
            }
            //将脚本文件夹复制到目标文件夹
            string queryTemplatePath = Path.Combine(GlobalContext.HostingEnvironment.ContentRootPath, "StaticFile", "RunScriptForLocal");
            if (!Directory.Exists(queryTemplatePath))
            {
                return new TData<string> { Tag = 0, Message = "Script template directory not found" };
            }
            foreach (string dirPath in Directory.GetDirectories(queryTemplatePath, "*", SearchOption.AllDirectories))
            {
                string destDirPath = dirPath.Replace(queryTemplatePath, absoluteQueryDir);
                if (!Directory.Exists(destDirPath))
                {
                    Directory.CreateDirectory(destDirPath);
                }
            }
            foreach (string filePath in Directory.GetFiles(queryTemplatePath, "*", SearchOption.AllDirectories))
            {
                string destFilePath = filePath.Replace(queryTemplatePath, absoluteQueryDir);
                System.IO.File.Copy(filePath, destFilePath, true);
            }
            //将脚本写入 RunPlaywright.py 文件
            string runPlaywrightFileName = "RunPlaywright.py";
            //替换Run.bat 文件中的参数
            var runBatScriptPath = absoluteQueryDir + "Run.bat";
            int retryCount = 0;
            while (!FileHelper.FileExist(runBatScriptPath))
            {
                retryCount++;
                Thread.Sleep(1000);
                if (retryCount > 3)
                {
                    return new TData<string> { Tag = 0, Message = "初始化代码失败！" };
                }
            }
            //替换测试脚本模板中的参数
            var runPlayWrightFilePath = absoluteQueryDir + Path.DirectorySeparatorChar + runPlaywrightFileName;
            var runPlayWrightFileContent = FileHelper.ReadFile(runPlayWrightFilePath);

            runPlayWrightFileContent = PythonScriptFormat(runPlayWrightFileContent, queryValue: pythonScript.ToString());
            FileHelper.WriteFile(runPlayWrightFilePath, runPlayWrightFileContent);
            //创建压缩包
            var queryZipFile = absoluteQueryDir.TrimEnd(Path.DirectorySeparatorChar) + "QueryScrip.zip";
            ZipFile.CreateFromDirectory(queryDir, queryZipFile);
            var zipFilePath = queryZipFile.Replace(GlobalContext.HostingEnvironment.ContentRootPath, "");
            return new TData<string> { Tag = 1, Data = zipFilePath };
        }
        private string PythonScriptFormat(string scriptTemplate, string queryValue = null)
        {
            string queryKey = "#query#";
            if (scriptTemplate.Contains(queryKey))
            {
                scriptTemplate = scriptTemplate.Replace(queryKey, queryValue);
            }
            return scriptTemplate;
        }
        /// <summary>
        /// Return the RAW harness-standardized steps JSON (decoded
        /// TestCase.TestStepComplete) for the given case.
        ///
        /// Fix A (IntentHint-modal chain, 2026-09-21): after a successful
        /// re-harness the StepEditor must reload its steps from
        /// TestCase.TestStepComplete (the canonical standardized steps the
        /// harness wrote), NOT from the last-run result (RunHistory) — the
        /// harness does not produce a run result, so the editor previously
        /// kept stale pre-harness steps and Run Standard showed the false
        /// "IntentHint 缺失" modal.
        /// GetTestcase flattens TestStepComplete into a display summary
        /// string ("1.action 2.action ..."), which is unsuitable for the
        /// editor; this endpoint returns the decoded raw JSON instead.
        /// </summary>
        [HttpGet]
        public async Task<TData<string>> GetTestCaseStepsJson(string TestCaseId)
        {
            var result = new TData<string> { Tag = 0 };
            var caseId = TestCaseId.ParseToLong(0);
            if (string.IsNullOrEmpty(TestCaseId) || caseId <= 0)
            {
                result.Message = "TestCaseId is required";
                return result;
            }
            var entity = await testCaseBLL.GetEntity(caseId);
            if (entity?.Data == null)
            {
                result.Message = "Test case does not exist";
                return result;
            }
            var raw = entity.Data.TestStepComplete;
            if (string.IsNullOrEmpty(raw))
            {
                result.Message = "TestStepComplete is empty";
                return result;
            }
            // TestStepComplete may be stored base64-encoded or as plain JSON
            // depending on the write path — decode when needed (same rule as
            // GetTestSteps above).
            result.Data = SecurityHelper.IsBase64String(raw)
                ? SecurityHelper.Base64Decoded(raw)
                : raw;
            result.Tag = 1;
            return result;
        }
        /// <summary>
        /// 根据Id获取testcase详情
        /// </summary>
        /// <param name="TestCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<TestCaseModel>> GetTestcase(string TestCaseId, string environmentId, string suiteId = "0")
        {
            var result = await testCaseBLL.GetEntity(TestCaseId.ParseToLong());
            if (result == null || result.Data == null)
            {
                return new TData<TestCaseModel>
                {
                    Tag = 0,
                    Message = "Test case does not exist"
                };
            }
            // 查询关联的测试套件
            var suiteResult = await suiteBLL.GetList(new SuiteListParam { TestCaseIds = result.Data.Id.ToString() });
            // 拼接套件名称
            string suiteNames = string.Empty;
            if (suiteResult != null && suiteResult.Data != null && suiteResult.Data.Any())
            {
                suiteNames = string.Join(",", suiteResult.Data.Select(s => s.Name));
            }

            // 映射实体到视图模型
            var model = new TestCaseModel
            {
                Id = result.Data.Id.ToString(),
                TestCaseDetail = result.Data.TestCaseDetail,
                Module = result.Data.Module,
                Priority = result.Data.Priority,
                Status = result.Data.Status,
                ExpectedResult = result.Data.ExpectedResult,
                ActualResult = result.Data.ActualResult,
                MD5 = result.Data.MD5,
                TestName = result.Data.TestName,
                TestId = result.Data.TestId,
                ProjectId = result.Data.ProjectId.ToString(),
                //AccountId = result.Data.AccountId.ToString(),
                LibraryId = result.Data.LibraryId.ToString(),
                FileUploadId = result.Data.FileUploadId.ToString(),
                AssociateTestSuite = suiteNames,
                Tag = result.Data.Tag,
                TestPhase = result.Data.TestPhase,
                Preconditions = result.Data.Preconditions,
                Role = result.Data.RoleId,
                CaseArchiveId = result.Data.CaseArchiveId.ToString(),
                NewCreate = result.Data.NewCreate,
                IsAutomation = result.Data.IsAutomation,
                AutoStepLock = result.Data.AutoStepLock,
                // spec: app-ux-journey-design §4.4/P1-1 — 服务端解析路由平台透出（TSC platform 键 > app:// 兜底 > 0），前端不碰 Base64
                PlatformInt = TestPlatformHelper.ResolveFromEntity(result.Data),
            };
            var testCaseHistory = await testCaseRunHistoryBLL.GetEntity(TestCaseId.ParseToLong(), environmentId.ParseToLong(), suiteId.ParseToLong());
            if (testCaseHistory != null && testCaseHistory.Data != null)
            {
                model.RunResult = testCaseHistory.Data.RunResult;
                model.RunStatus = testCaseHistory.Data.RunStatus;
                model.RunGuid = testCaseHistory.Data.RunGuid;
                model.IsLockQuery = testCaseHistory.Data.IsLockQuery;
                model.IsMonitor = testCaseHistory.Data.IsMonitor;
                model.StartRunTime = testCaseHistory.Data.StartRunTime;
                model.EndRunTime = testCaseHistory.Data.EndRunTime;
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                model.TestStepComplete = GetTestSteps(testCaseHistory.Data.TestStepComplete);
#pragma warning restore CS0618
                model.ScreenName = testCaseHistory.Data.ScreenName;

                if (string.IsNullOrEmpty(model.TestStepComplete) && !string.IsNullOrEmpty(result.Data.TestStepComplete))
                {
                    model.TestStepComplete = GetTestSteps(result.Data.TestStepComplete);
                }
            }
            else
            {
                model.RunStatus = TestCaseRunStatus.NoRun;
                model.RunResult = TestCaseRunResult.NotRun;
                if (!string.IsNullOrEmpty(result.Data.TestStepComplete))
                {
                    model.TestStepComplete = GetTestSteps(result.Data.TestStepComplete);
                }
            }

            // P1-Precheck advisory flag + repair-queue evidence (spec:
            // repair-cases-only-pipeline-drop-gates, subtask 5.3 — human
            // consumer). The flag fields ride the existing detail response so
            // the verification-results card can show read-only flag/evidence
            // rows. Evidence is matched from notes/{project}/harness/
            // repair_queue.json by case identity; non-blocking on any failure.
            model.PrecheckResult = string.IsNullOrEmpty(result.Data.PrecheckResult)
                ? "not_run"
                : result.Data.PrecheckResult;
            model.PrecheckFailedStep = result.Data.PrecheckFailedStep;
            model.PrecheckFailedReason = result.Data.PrecheckFailedReason;
            if (result.Data.ProjectId > 0
                && !string.IsNullOrEmpty(result.Data.TestName))
            {
                model.PrecheckRepairEntries = RepairQueueEvidenceService.GetEntriesForCase(
                    result.Data.ProjectId, result.Data.TestName);
            }

            // 返回视图模型
            return new TData<TestCaseModel>
            {
                Tag = 1,
                Data = model
            };
        }
        /// <summary>
        /// 修改保存test case详情
        /// </summary>
        /// <param name="entity"></param>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdateTestcase(TestCaseCreateOrUpdateInput entity)
        {
            if (!string.IsNullOrEmpty(entity.Id))
            {
                var exist = await testCaseBLL.GetEntity(entity.Id.ParseToLong());
                if (exist != null && exist.Data != null)
                {
                    /* P-Fix-NoopSave: snapshot before mutation. Run Standard always
                     * re-saves the editor snapshot; if scalars + TSC are unchanged,
                     * skip SaveForm so BaseModifyTime / IntentHintObtainedAt stay
                     * aligned and the orchestrator does not trigger a harness re-std. */
                    string originalTsc = exist.Data.TestStepComplete;
                    string snapTestName = exist.Data.TestName;
                    string snapModule = exist.Data.Module;
                    int snapPriority = exist.Data.Priority;
                    string snapStatus = exist.Data.Status;
                    string snapExpectedResult = exist.Data.ExpectedResult;
                    string snapTestCaseDetail = exist.Data.TestCaseDetail;
                    string snapTag = exist.Data.Tag;
                    string snapTestPhase = exist.Data.TestPhase;
                    string snapPreconditions = exist.Data.Preconditions;
                    string snapRoleId = exist.Data.RoleId;
                    int snapIsAutomation = exist.Data.IsAutomation;
                    string snapRequestresolution = exist.Data.Requestresolution;
                    int snapNewCreate = exist.Data.NewCreate;

                    /* P-Fix-TripleQuery: Update RunHistory by (TestCaseId, EnvironmentId, SuiteId)
                     * triple query — NOT by TestCaseId alone.
                     * Root cause: GetTestcase reads RunHistory by triple identity, but the old
                     * CreateOrUpdateTestcase used GetLatestByTestCaseId (ignores EnvironmentId
                     * and SuiteId). When a case has multiple RunHistory records across different
                     * suite/environment combinations, the Save updated only the latest one,
                     * but refreshPage loaded the triple-specific one → deleted steps reappeared
                     * because the triple-specific RunHistory still had the old steps.
                     * Fix: parse EnvironmentId and SuiteId from the input, use triple query to
                     * locate the exact RunHistory record to update. */
                    long histEnvId = 0;
                    long histSuiteId = 0;
                    if (!string.IsNullOrEmpty(entity.EnvironmentId))
                    {
                        long.TryParse(entity.EnvironmentId, out histEnvId);
                    }
                    if (!string.IsNullOrEmpty(entity.SuiteId))
                    {
                        long.TryParse(entity.SuiteId, out histSuiteId);
                    }
                    var historyResult = await testCaseRunHistoryBLL.GetEntity(
                        exist.Data.Id.Value, histEnvId, histSuiteId);
                    /* Tier B: 是否允许改 TestStepComplete 看本 Suite RunHistory.IsLockQuery，不看 Case */
                    bool isLockedForSuite = historyResult?.Data?.IsLockQuery == true;

                    string proposedTsc = originalTsc;
                    if (!isLockedForSuite)
                    {
                        if (!string.IsNullOrEmpty(entity.Steps))
                        {
                            proposedTsc = TestStepSaveMergeHelper.MergeWithExisting(
                                originalTsc, entity.Steps);
                        }
                        /* P-Platform-Persist: input.Platform > 0 → 注入/覆盖 platform 键；
                         * == 0 → 不注入（语义"不修改平台"，由 MergeWithExisting 的 preserve
                         * 逻辑保住旧值）。仅在本分支（TSC 允许修改）内注入，锁住时不触碰 TSC。 */
                        proposedTsc = InjectPlatformKey(
                            proposedTsc,
                            TestPlatformHelper.MapInputPlatformToKey(entity.Platform));
                    }

                    bool tscChanged = !TestStepSaveMergeHelper.AreSemanticallyEqual(originalTsc, proposedTsc);
                    bool scalarsUnchanged =
                        TestStepSaveMergeHelper.TextFieldEquals(snapTestName, entity.TestName)
                        && TestStepSaveMergeHelper.TextFieldEquals(snapModule, entity.Module)
                        && snapPriority == entity.Priority
                        && TestStepSaveMergeHelper.TextFieldEquals(snapStatus, entity.Status)
                        && TestStepSaveMergeHelper.TextFieldEquals(snapExpectedResult, entity.ExpectedResult)
                        && TestStepSaveMergeHelper.TextFieldEquals(snapTestCaseDetail, entity.TestCaseDetail)
                        && TestStepSaveMergeHelper.TextFieldEquals(snapTag, entity.Tag)
                        && TestStepSaveMergeHelper.TextFieldEquals(snapTestPhase, entity.TestPhase)
                        && TestStepSaveMergeHelper.TextFieldEquals(snapPreconditions, entity.Preconditions ?? string.Empty)
                        && TestStepSaveMergeHelper.TextFieldEquals(snapRoleId, entity.Role ?? string.Empty)
                        && snapIsAutomation == entity.IsAutomation
                        && TestStepSaveMergeHelper.TextFieldEquals(snapRequestresolution, entity.Requestresolution)
                        && snapNewCreate == entity.NewCreate;

                    if (!tscChanged && scalarsUnchanged)
                    {
                        LogHelper.Info(
                            $"[CreateOrUpdateTestcase] No-op save — TestCaseId={exist.Data.Id}, " +
                            "scalars+TSC unchanged; skipping SaveForm (preserves BaseModifyTime)");
                        return new TData<string>
                        {
                            Tag = 1,
                            Data = exist.Data.Id.ParseToString()
                        };
                    }

                    exist.Data.TestName = entity.TestName;
                    exist.Data.Module = entity.Module;
                    exist.Data.Priority = entity.Priority;
                    exist.Data.Status = entity.Status;
                    exist.Data.ExpectedResult = entity.ExpectedResult;
                    exist.Data.TestCaseDetail = entity.TestCaseDetail;
                    exist.Data.Tag = entity.Tag;
                    exist.Data.TestPhase = entity.TestPhase;
                    exist.Data.Preconditions = entity.Preconditions ?? string.Empty;
                    exist.Data.RoleId = entity.Role ?? string.Empty;
                    exist.Data.IsAutomation = entity.IsAutomation;
                    exist.Data.Requestresolution = entity.Requestresolution;
                    exist.Data.NewCreate = entity.NewCreate;
                    if (!isLockedForSuite)
                    {
                        exist.Data.TestStepComplete = proposedTsc;
                    }
                    if (historyResult?.Data != null)
                    {
                        var item = historyResult.Data;
                        item.TestName = entity.TestName;
                        item.Module = entity.Module;
                        item.Priority = entity.Priority;
                        item.RoleId = entity.Role ?? string.Empty;
                        item.Preconditions = entity.Preconditions;
                        item.ExpectedResult = entity.ExpectedResult;
                        item.TestCaseDetail = entity.TestCaseDetail;
                        item.AgentAccountId = 0;
                        // TSC now lives on TestCaseEntity (Phase A migration) — do not write to RunHistory
                        await testCaseRunHistoryBLL.SaveForm(item);
                    }
                    /* Spec: genphase-testscript-lifecycle-closure/spec.md
                     * Direct edit of TestStepComplete (when not locked and Steps provided) →
                     * invalidate cached GenPhase_TestScript on RunResult records for this
                     * TestCaseId so next run regenerates via full generation path.
                     * Pass suiteId (if provided in input) for scope filter; environmentId=0
                     * to clear all environments because TestCaseEntity.TestStepComplete is
                     * the master template shared across all environments.
                     * P-Fix-NoopSave: only when TSC actually changed — re-saving identical
                     * steps must not clear GenPhase caches or cascade-unlock locks. */
                    if (!isLockedForSuite && !string.IsNullOrEmpty(entity.Steps) && exist.Data.Id != null && tscChanged)
                    {
                        long scopeSuiteId = 0;
                        if (!string.IsNullOrEmpty(entity.SuiteId))
                        {
                            long.TryParse(entity.SuiteId, out scopeSuiteId);
                        }
                        await testCaseRunResultBLL.ClearGenPhaseTestScriptByTestCaseIdAsync(
                            exist.Data.Id.Value, scopeSuiteId, 0);

                        // Q2 Fix: When steps are modified via direct edit (Save button),
                        // cascade-unlock Lock records from the first modified step onwards
                        // (INCLUDING the changed step itself, per user expectation
                        // "from step N onwards all should be unlocked").
                        // This complements SyncVariablesFromSteps which may be called with
                        // skipCascadeUnlock=true when both calls run in parallel from the
                        // frontend save flow (see useRunMonitor.saveTestCaseSteps).
                        try
                        {
                            var newSteps = DecodeStepsFromBase64(entity.Steps);
                            if (newSteps != null && newSteps.Any())
                            {
                                var changedStepNos = await DetectChangedStepNosAsync(exist.Data.Id.Value, newSteps);
                                if (changedStepNos.Any())
                                {
                                    int minChangedStepNo = changedStepNos.Min();
                                    var lockRecords = await _lockStatusProvider.GetLockedStepsAsync(exist.Data.Id.Value, histSuiteId);
                                    var lockedStepNos = lockRecords.Data
                                        ?.Where(l => l.IsStepLock)
                                        .Select(l => l.StepNo)
                                        .OrderBy(n => n)
                                        .ToList() ?? new List<int>();
                                    // Unlock from minChangedStepNo (inclusive) onwards — includes the
                                    // changed step itself so UI shows it as unlocked and LLM re-routes.
                                    var stepsToUnlock = lockedStepNos.Where(s => s >= minChangedStepNo).ToList();
                                    if (stepsToUnlock.Any())
                                    {
                                        await _stepLockProcessor.CascadeUnlockAsync(exist.Data.Id.Value, minChangedStepNo);
                                        LogHelper.Info($"[LockAutoUnlock] TestCaseId={exist.Data.Id.Value}, unlocked from step {minChangedStepNo} onwards due to step modification. ChangedSteps=[{string.Join(",", changedStepNos)}], UnlockedSteps=[{string.Join(",", stepsToUnlock)}]");
                                    }
                                }
                            }
                        }
                        catch (Exception ex)
                        {
                            LogHelper.Error($"[LockAutoUnlock] Failed to auto-unlock Lock records for TestCaseId={exist.Data.Id.Value}: {ex.Message}", ex);
                        }
                    }
                    return await testCaseBLL.SaveForm(exist.Data);
                }
                else
                {
                    return new TData<string> { Tag = 0, Message = "Id 无效" };
                }
            }
            var result = await testCaseBLL.SaveForm(new TestCaseEntity
            {
                TestName = entity.TestName,
                TestId = entity.TestId,
                Module = entity.Module,
                Priority = entity.Priority,
                Status = entity.Status,
                ExpectedResult = entity.ExpectedResult,
                TestCaseDetail = entity.TestCaseDetail,
                Tag = entity.Tag,
                TestPhase = entity.TestPhase,
                Preconditions = entity.Preconditions,
                RoleId = entity.Role ?? string.Empty,
                IsAutomation = entity.IsAutomation,
                Requestresolution = entity.Requestresolution,
                NewCreate = entity.NewCreate,
                ProjectId = entity.ProjectId.ParseToLong(),
                /* P-Platform-Persist: 创建分支尚无 TSC，前端传 Platform>0 时以最小载体
                 * {"steps":[],"platform":"app|ios"} 锚定平台标记；Platform=0 不锚定，
                 * 与既有行为一致（新建时 TestStepComplete 为 null）。 */
                TestStepComplete = BuildPlatformAnchorTsc(
                    TestPlatformHelper.MapInputPlatformToKey(entity.Platform)),
            });

            // 如果是新增的case且有SuiteId，则将case追加到对应的SuiteEntity中TestCaseIds里
            if (result.Tag == 1 && !string.IsNullOrEmpty(entity.SuiteId))
            {
                var suiteBLL = new SuiteBLL();
                var suite = await suiteBLL.GetEntity(entity.SuiteId.ParseToLong());
                if (suite != null && suite.Data != null)
                {
                    // 获取现有的TestCaseIds
                    var existingTestCaseIds = suite.Data.TestCaseIds ?? string.Empty;
                    var testCaseIdList = existingTestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries).ToList();

                    // 检查新创建的case ID是否已经在列表中
                    if (!testCaseIdList.Contains(result.Data))
                    {
                        // 添加新的case ID
                        testCaseIdList.Add(result.Data);
                        // 更新TestCaseIds字段
                        suite.Data.TestCaseIds = string.Join(',', testCaseIdList);
                        // 保存更新后的SuiteEntity
                        await suiteBLL.SaveForm(suite.Data);
                    }
                }
            }

            return result;
        }
        /// <summary>
        /// 强制取消运行的testcase
        /// </summary>
        /// <param name="testCaseId">testCaseId</param>
        /// <param name="environmentId">环境ID</param>
        [HttpPost]
        public async Task<TData> CancelRunTestcase([FromBody] List<CancelRunTestcaseInput> inputs)
        {
            // 输入验证
            if (inputs == null || inputs.Count == 0)
            {
                return new TData { Tag = 0, Message = "参数不能为空" };
            }

            foreach (var input in inputs)
            {
                if (input == null || string.IsNullOrWhiteSpace(input.TestCaseId) || string.IsNullOrWhiteSpace(input.EnvironmentId))
                {
                    continue;
                }

                /* P-Fix-TripleQuery: query RunHistory by (TestCaseId, EnvironmentId, SuiteId)
                 * triple — NOT by TestCaseId + EnvironmentId alone. The old binary query
                 * could pick up a RunHistory from a different suite when the same case
                 * runs across multiple suites. */
                long cancelSuiteId = 0;
                if (!string.IsNullOrEmpty(input.SuiteId))
                {
                    long.TryParse(input.SuiteId, out cancelSuiteId);
                }
                var testCaseEntity = await testCaseRunHistoryBLL.GetEntity(
                    input.TestCaseId.ParseToLong(), input.EnvironmentId.ParseToLong(), cancelSuiteId);
                if (testCaseEntity?.Data != null)
                {
                    /* 先取消后台 Orchestrator 任务，再改 DB 状态
                     * 否则后台任务继续跑、占用 HttpClient 线程等待 MCP 超时（180s × 3 = 9 分钟），
                     * 多次 Force Stop 后线程耗尽导致后端崩溃 */
                    var runGuidToCancel = testCaseEntity.Data.RunGuid;
                    if (!string.IsNullOrEmpty(runGuidToCancel))
                    {
                        RunCancellationRegistry.Cancel(runGuidToCancel);
                    }

                    // B5 fix 联动：如果正在 Recording，先清理录制状态再取消，避免 Orchestrator 阻塞等待信号
                    // （Recording 状态下 Orchestrator 在 RecordingWaiter.WaitAsync 阻塞，需唤醒后才能退出）
                    if (testCaseEntity.Data.RunStatus == TestCaseRunStatus.Recording
                        && !string.IsNullOrEmpty(runGuidToCancel))
                    {
                        try
                        {
                            // 1. 清理 RecordingCoordinator 的 per-runGuid 状态（内部含 ClearPauseRequest + Cancel）
                            _recordingCoordinator?.Clear(runGuidToCancel);
                            // 2. 唤醒阻塞在 WaitAsync 的 Orchestrator（result=false → 走 fail 逻辑退出）
                            _recordingWaiter?.Cancel(runGuidToCancel);
                            LogHelper.Info($"[CancelRunTestcase] Recording state cleaned up for runGuid={runGuidToCancel}");
                        }
                        catch (Exception ex)
                        {
                            LogHelper.Error($"[CancelRunTestcase] Failed to clean up Recording state for runGuid={runGuidToCancel}: {ex.Message}");
                        }
                    }
                    // Task 5 SubTask 5.3 (verified): Recording cleanup is complete — Clear() clears
                    // _pauseRequested and cancels WaitAsync; RunCancellationRegistry.Cancel cancels the
                    // background token. Post-recording intent-edit phase (Task 5) has RunStatus=Finished
                    // (Orchestrator broke out of the step loop), so no Recording cleanup is needed there.

                    testCaseEntity.Data.RunStatus = TestCaseRunStatus.Finished;
                    testCaseEntity.Data.RunResult = TestCaseRunResult.Cancelled;
                    testCaseEntity.Data.EndRunTime = DateTime.Now;

                    /* P-Fix-TripleQuery: Do NOT re-query RunResult by TestCaseId alone.
                     * testCaseEntity.Data was already fetched by (TestCaseId, EnvironmentId)
                     * at L3804, and its RunGuid was already used for cancellation at L3810.
                     * The old code re-queried latest RunResult by TestCaseId, which could
                     * pick up a RunGuid from a different suite/environment run and write it
                     * back to this RunHistory → cross-suite RunGuid pollution.
                     * Fix: keep the RunGuid already on the RunHistory (set at run start). */

                    await testCaseRunHistoryBLL.SaveForm(testCaseEntity.Data);
                }

                await testCaseCurrentRunningBLL.DeleteByTestCaseId(input.TestCaseId.ParseToLong(), input.EnvironmentId);
            }
            return new TData { Tag = 1, Message = "测试用例取消运行成功" };

        }

        // 新增输入模型
        public class CancelRunTestcaseInput
        {
            public string TestCaseId { get; set; }
            public string EnvironmentId { get; set; }
            /// <summary>
            /// P-Fix-TripleQuery: SuiteId for (TestCaseId, EnvironmentId, SuiteId) triple
            /// query to locate the exact RunHistory record to cancel.
            /// </summary>
            public string SuiteId { get; set; }
        }

        /// <summary>
        /// （首页）通过文件PRD上传TestCase
        /// </summary>
        /// <param name="file"></param>
        /// <param name="testPhase">多选逗号分隔，例如：TestPhase=Unit Testing,System Testing</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<object>>> UploadTestCaseByPRD(IFormFile file, [FromQuery] string testPhase, [FromQuery] string projectId)
        {
            TData<List<object>> result = new();
            //检查文件类型
            TData<string> UploadFileobj = await FileHelper.UploadFile(30, file);
            if (UploadFileobj.Tag == 1)
            {
                //处理PRD文件并执行AI

                MultiThreadRunner<UploadTestCasePRDParam> multiThreadRunner = new MultiThreadRunner<UploadTestCasePRDParam>(5, UploadTestCaseByPRD, new List<UploadTestCasePRDParam> {
                new UploadTestCasePRDParam{
                UploadFileobj=UploadFileobj,
                testPhase = testPhase,
                Key=UploadFileobj.Data,
                ProjectId=projectId
                }
                });
                await multiThreadRunner.ExecuteAsync();
                result = (TData<List<object>>)multiThreadRunner.Results.First().Value;
                //result = await testCaseBLL.UploadTestCaseByPRD(UploadFileobj, testPhase);
            }
            else
            {
                result.Tag = 0;
                result.Message = UploadFileobj.Message;
            }
            return result;
        }
        private async Task<object> UploadTestCaseByPRD(UploadTestCasePRDParam param)
        {
            var result = await testCaseBLL.UploadTestCaseByPRD(param.UploadFileobj, param.testPhase, param.ProjectId);
            return result;
        }
        /// <summary>
        /// 
        /// </summary>
        public class UploadTestCasePRDParam : MultiTheadBaseKey
        {
            /// <summary>
            /// 
            /// </summary>
            public TData<string> UploadFileobj { get; set; }
            /// <summary>
            /// 
            /// </summary>
            public string testPhase { get; set; }
            /// <summary>
            /// 项目ID
            /// </summary>
            public string ProjectId { get; set; }

        }
        /// <summary>
        /// （首页）通过PRD上传TestCase保存到数据库
        /// </summary>
        /// <param name="testCasePreProcesses"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<TestCaseEntity>>> MakeSureImportTestCases(List<TestCaseEntity> testCasePreProcesses)
        {
            //Leo: pending 去重逻辑还没写，需要完善
            TData<List<TestCaseEntity>> result = new TData<List<TestCaseEntity>>();
            if (testCasePreProcesses != null && testCasePreProcesses.Any())
            {
                foreach (var d in testCasePreProcesses)
                {
                    if (string.IsNullOrEmpty(d.TestCaseDetail))
                    {
                        continue;
                    }
                    d.MD5 = SecurityHelper.MD5Encrypt(d.TestCaseDetail);
                    var SaveTestCasePreObj = await testCaseBLL.SaveForm(d);
                }

                result.Data = testCasePreProcesses;
                result.Tag = 1;
            }
            else
            {
                result.Tag = 0;
                result.Message = "未读到任何数据！";
            }
            return result;
        }
        /// <summary>
        /// 根据breaking change id 获取关联的testcase和breaking详情
        /// </summary>
        /// <param name="breakingChangeId"></param>
        /// <param name="type"></param>
        /// <param name="testcaseid"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<object>> GetTestCaseByBreakingChangeId(string breakingChangeId, int type = 0, string testcaseid = "")
        {
            TData<object> result = new TData<object>();

            // 当type=1时，根据testcaseid到临时表查询数据
            if (type == 1)
            {
                if (string.IsNullOrEmpty(breakingChangeId))
                {
                    result.Tag = 0;
                    result.Message = "当type=1时，breakingChangeId不能为空";
                    return result;
                }

                // 从临时表获取测试用例数据
                var testCaseTempList = await testCaseTempBLL.GetList(new TestCaseTempListParam());
                var tempTestCases = new List<TestCaseTempEntity>();

                if (testCaseTempList?.Data != null)
                {
                    // 根据breakingChangeId过滤临时表数据
                    tempTestCases = testCaseTempList.Data.Where(t => t.BrckingChangeId.ToString() == breakingChangeId && t.Id.ToString() == testcaseid).ToList();
                }

                // 获取BreakingChange详情（如果提供了breakingChangeId）
                var breakingChangeData = new object();
                if (!string.IsNullOrEmpty(breakingChangeId))
                {
                    var breakingChangeResult = await breakingChangeBLL.GetEntity(breakingChangeId.ParseToLong());
                    if (breakingChangeResult?.Data != null)
                    {
                        breakingChangeData = breakingChangeResult.Data;
                    }
                }

                // 构建返回结果
                var resultData = new
                {
                    BreakingChange = breakingChangeData,
                    TestCaseList = tempTestCases.ToArray()
                };

                result.Data = resultData;
                result.Tag = 1;
                result.Message = tempTestCases.Any() ? "查询成功" : "未找到对应的临时测试用例";

                return result;
            }
            // 当type=0或2时，使用原有逻辑
            else
            {
                if (string.IsNullOrEmpty(breakingChangeId))
                {
                    result.Tag = 0;
                    result.Message = "请选择要查看的BreakingChange";
                    return result;
                }

                // 获取BreakingChange详情
                var breakingChangeResult = await breakingChangeBLL.GetEntity(breakingChangeId.ParseToLong());
                if (breakingChangeResult?.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到对应的BreakingChange信息！";
                    return result;
                }
                // 根据breaking change id 获取关联的测试用例映射
                var testCaseMappingList = await bkmapBLL.GetList(new BreakingChangeAndTestCaseMappingListParam { BreakingChangeID = breakingChangeId.ParseToLong(), TestCaseID = testcaseid.ParseToLong() });

                // 从TestCaseEntity表获取测试用例数据
                var testCaseList = await testCaseBLL.GetList(new TestCaseListParam());
                List<TestCaseEntity> relatedTestCases = new List<TestCaseEntity>();
                if (testCaseMappingList?.Data != null && testCaseMappingList.Data.Any())
                {
                    // 获取所有关联的测试用例ID
                    var testCaseIds = testCaseMappingList.Data.Select(m => m.TestCaseID).ToList();

                    // 从TestCaseTempEntity中过滤出关联的测试用例
                    if (testCaseList?.Data != null)
                    {
                        relatedTestCases = testCaseList.Data.Where(t => t.Id.HasValue && testCaseIds.Contains(t.Id.Value)).ToList();
                    }
                }
                // 根据breakingChangeId获取对应的Effect值
                var effectValue = string.Empty;
                if (testCaseMappingList?.Data != null && testCaseMappingList.Data.Any())
                {
                    // 直接获取第一个关联记录的Effect值（或者根据业务逻辑调整）
                    var firstEffect = testCaseMappingList.Data.FirstOrDefault(m => !string.IsNullOrEmpty(m.Effect));
                    effectValue = firstEffect?.Effect ?? string.Empty;
                }

                // 将Effect字段添加到BreakingChange对象中
                var breakingChangeWithEffect = new
                {
                    breakingChangeResult.Data,
                    Effect = effectValue  // 把Effect字段添加到BreakingChange对象内部
                };

                var resultData = new
                {
                    BreakingChange = breakingChangeWithEffect,  // 使用包含Effect字段的BreakingChange对象
                    TestCaseList = relatedTestCases.ToArray()
                };
                result.Data = resultData;
                result.Tag = 1;
                result.Message = relatedTestCases.Any() ? "查询成功" : "BreakingChange已找到，但未关联测试用例";
                return result;
            }
        }
        /// <summary>
        /// <summary>
        /// 保存草稿(library和suite页面通用) - 根据Type值决定保存目标表
        /// Type=0: 保存到TestCaseEntity表
        /// Type=1: 保存到TestCaseTempEntity表
        /// </summary>
        [HttpPost]
        public async Task<TData<string>> SaveDraft([FromBody] List<TestCaseCreateOrUpdateInput> inputs)
        {
            var result = new TData<string> { Tag = 1, Message = "Batch draft save successful" };
            var savedIds = new List<string>();
            var savedIdLongs = new List<long>();
            var saveToTempTable = false;

            try
            {
                if (inputs == null || inputs.Count == 0)
                {
                    result.Tag = 0;
                    result.Message = "Input parameter cannot be empty";
                    return result;
                }

                saveToTempTable = inputs.First().Type == "1";

                foreach (var input in inputs)
                {
                    if ((input.Type == "1") != saveToTempTable)
                    {
                        await CompensateSavedDrafts(savedIdLongs, saveToTempTable);
                        result.Tag = 0;
                        result.Message = $"ID: {input.Id ?? "New"} - Type value inconsistent. All previously saved items rolled back.";
                        return result;
                    }

                    if (saveToTempTable)
                    {
                        var testCaseTempEntity = new TestCaseTempEntity
                        {
                            TestId = input.TestId,
                            TestName = input.TestName,
                            TestCaseDetail = input.TestCaseDetail,
                            Module = input.Module,
                            Priority = input.Priority,
                            Status = input.Status,
                            ExpectedResult = input.ExpectedResult,
                            ActualResult = input.ActualResult,
                            Tag = input.Tag,
                            TestPhase = input.TestPhase
                        };

                        if (!string.IsNullOrEmpty(input.Id))
                        {
                            testCaseTempEntity.Id = input.Id.ParseToLong();
                            var existingTemp = await testCaseTempBLL.GetEntity(testCaseTempEntity.Id.Value);
                            if (existingTemp.Data != null)
                            {
                                testCaseTempEntity.ProjectId = existingTemp.Data.ProjectId;
                                testCaseTempEntity.AccountId = existingTemp.Data.AccountId;
                                testCaseTempEntity.LibraryId = existingTemp.Data.LibraryId;
                                testCaseTempEntity.FileUploadId = existingTemp.Data.FileUploadId;
                                testCaseTempEntity.PostResult = existingTemp.Data.PostResult;
                                testCaseTempEntity.RunResult = existingTemp.Data.RunResult;
                                testCaseTempEntity.RunStatus = existingTemp.Data.RunStatus;
                                testCaseTempEntity.RunGuid = existingTemp.Data.RunGuid;
                                testCaseTempEntity.IsLockQuery = existingTemp.Data.IsLockQuery;
                                testCaseTempEntity.MD5 = existingTemp.Data.MD5;
                                testCaseTempEntity.IsMonitor = existingTemp.Data.IsMonitor;
                                testCaseTempEntity.StartRunTime = existingTemp.Data.StartRunTime;
                                testCaseTempEntity.EndRunTime = existingTemp.Data.EndRunTime;
                            }
                        }

                        await testCaseTempBLL.SaveForm(testCaseTempEntity);
                        savedIds.Add(testCaseTempEntity.Id.ToString());
                        savedIdLongs.Add(testCaseTempEntity.Id.Value);
                    }
                    else
                    {
                        var testCaseEntity = new TestCaseEntity
                        {
                            TestId = input.TestId,
                            TestName = input.TestName,
                            TestCaseDetail = input.TestCaseDetail,
                            Module = input.Module,
                            Priority = input.Priority,
                            Status = input.Status,
                            ExpectedResult = input.ExpectedResult,
                            ActualResult = input.ActualResult,
                            Tag = input.Tag,
                            TestPhase = input.TestPhase
                        };

                        if (!string.IsNullOrEmpty(input.Id))
                        {
                            testCaseEntity.Id = input.Id.ParseToLong();
                            var existingCase = await testCaseBLL.GetEntity(testCaseEntity.Id.Value);
                            if (existingCase.Data != null)
                            {
                                testCaseEntity.ProjectId = existingCase.Data.ProjectId;
                                testCaseEntity.LibraryId = existingCase.Data.LibraryId;
                                testCaseEntity.FileUploadId = existingCase.Data.FileUploadId;
                                testCaseEntity.MD5 = existingCase.Data.MD5;
                                testCaseEntity.AccountId = existingCase.Data.AccountId;
                                testCaseEntity.TestStepComplete = existingCase.Data.TestStepComplete;
                                testCaseEntity.AutoStepLock = existingCase.Data.AutoStepLock;
                                testCaseEntity.IsLockQuery = existingCase.Data.IsLockQuery;
                                testCaseEntity.IsMonitor = existingCase.Data.IsMonitor;
                                testCaseEntity.StartRunTime = existingCase.Data.StartRunTime;
                                testCaseEntity.EndRunTime = existingCase.Data.EndRunTime;
                                testCaseEntity.OptimizeBatchLogId = existingCase.Data.OptimizeBatchLogId;
                                testCaseEntity.CaseArchiveId = existingCase.Data.CaseArchiveId;
                                testCaseEntity.CasetempId = existingCase.Data.CasetempId;
                            }
                        }

                        await testCaseBLL.SaveForm(new List<TestCaseEntity> { testCaseEntity });
                        savedIds.Add(testCaseEntity.Id.ToString());
                        savedIdLongs.Add(testCaseEntity.Id.Value);
                    }
                }

                var tableTypeDesc = saveToTempTable ? "Temporary Table" : "Official Table";
                result.Message = $"Batch draft save completed({tableTypeDesc}): {savedIds.Count} succeeded";
                result.Data = string.Join(",", savedIds.Take(10));
                if (savedIds.Count > 10)
                {
                    result.Data += $"...等{savedIds.Count - 10}个ID";
                }
            }
            catch (Exception ex)
            {
                await CompensateSavedDrafts(savedIdLongs, saveToTempTable);
                result.Tag = 0;
                result.Message = "批量保存草稿失败，已回滚所有已保存记录：" + ex.Message;
            }
            return result;
        }

        private async Task CompensateSavedDrafts(List<long> savedIdLongs, bool isTempTable)
        {
            foreach (var id in savedIdLongs)
            {
                try
                {
                    if (isTempTable)
                        await testCaseTempBLL.DeleteForm(id.ToString());
                    else
                        await testCaseBLL.DeleteForm(id.ToString());
                }
                catch
                {
                }
            }
        }

        /// <summary>
        /// Apply(library和suite页面通用)
        /// </summary>
        [HttpPost]
        public async Task<TData<string>> Apply([FromBody] List<TestCaseCreateOrUpdateInput> inputs)
        {
            var result = new TData<string> { Tag = 1, Message = "Batch operation successful" };
            var successCount = 0;
            var failureCount = 0;
            var errorMessages = new List<string>();

            try
            {
                if (inputs == null || inputs.Count == 0)
                {
                    result.Tag = 0;
                    result.Message = "Input parameter cannot be empty";
                    return result;
                }

                // 遍历处理每个输入
                foreach (var input in inputs)
                {
                    try
                    {
                        // 根据操作类型处理数据
                        switch (input.Type)
                        {
                            case "1": // 新增属性
                                // 1. 从临时表获取数据
                                var tempCaseResult = await testCaseTempBLL.GetEntity(input.Id.ParseToLong());
                                if (tempCaseResult.Data != null)
                                {
                                    var testCaseEntity = new TestCaseEntity
                                    {
                                        ProjectId = tempCaseResult.Data.ProjectId,
                                        LibraryId = input.LibraryId.ParseToLong(),
                                        FileUploadId = tempCaseResult.Data.FileUploadId,
                                        TestId = input.TestId,
                                        TestName = input.TestName,
                                        TestCaseDetail = input.TestCaseDetail,
                                        Module = input.Module,
                                        Priority = input.Priority,
                                        Status = input.Status,
                                        ExpectedResult = input.ExpectedResult,
                                        ActualResult = input.ActualResult,
                                        MD5 = tempCaseResult.Data.MD5,
                                        Tag = input.Tag,
                                        TestPhase = input.TestPhase
                                    };
                                    var saveResult = await testCaseBLL.SaveForm(new List<TestCaseEntity> { testCaseEntity });
                                    if (saveResult.Tag == 1)
                                    {
                                        try
                                        {
                                            await testCaseTempBLL.DeleteForm(input.Id);
                                            successCount++;
                                        }
                                        catch
                                        {
                                            await testCaseBLL.DeleteForm(testCaseEntity.Id.ToString());
                                            failureCount++;
                                            errorMessages.Add($"ID: {input.Id} - Failed to delete temp record after save, formal record rolled back");
                                        }
                                    }
                                    else
                                    {
                                        failureCount++;
                                        errorMessages.Add($"ID: {input.Id} - Failed to save test case: {saveResult.Message}");
                                    }
                                }
                                else
                                {
                                    failureCount++;
                                    errorMessages.Add($"ID: {input.Id} - 临时测试用例不存在");
                                }
                                break;

                            case "0": // 修改更新
                                // 检查testCase表中是否存在该记录
                                var existingCaseResult = await testCaseBLL.GetEntity(input.Id.ParseToLong());
                                if (existingCaseResult.Data != null)
                                {
                                    // 更新testCase表中的数据
                                    var updateEntity = existingCaseResult.Data;
                                    updateEntity.TestId = input.TestId;
                                    updateEntity.TestName = input.TestName;
                                    updateEntity.TestCaseDetail = input.TestCaseDetail;
                                    updateEntity.Module = input.Module;
                                    updateEntity.Priority = input.Priority;
                                    updateEntity.Status = input.Status;
                                    updateEntity.ExpectedResult = input.ExpectedResult;
                                    updateEntity.ActualResult = input.ActualResult;
                                    updateEntity.Tag = input.Tag;
                                    updateEntity.TestPhase = input.TestPhase;
                                    var saveResult = await testCaseBLL.SaveForm(new List<TestCaseEntity> { updateEntity });
                                    if (saveResult.Tag == 1)
                                    {
                                        successCount++;
                                    }
                                    else
                                    {
                                        failureCount++;
                                        errorMessages.Add($"ID: {input.Id} - Failed to update test case: {saveResult.Message}");
                                    }

                                    // 更新BreakingChangeAndTestCaseMappingEntity表中对应数据的type值为4
                                    await UpdateBreakingChangeMappingType(input.Id.ParseToLong(), input.breakingId.ParseToLong());
                                }
                                else
                                {
                                    failureCount++;
                                    errorMessages.Add($"ID: {input.Id} - 测试用例不存在");
                                }
                                break;

                            case "2": // 删除（逻辑删除）
                                // 执行逻辑删除
                                await testCaseBLL.DeleteForm(input.Id);
                                successCount++;

                                // 更新BreakingChangeAndTestCaseMappingEntity表中对应数据的type值为4
                                await UpdateBreakingChangeMappingType(input.Id.ParseToLong(), input.breakingId.ParseToLong());
                                break;

                            default:
                                failureCount++;
                                errorMessages.Add($"ID: {input.Id} - 无效的操作类型: {input.Type}");
                                break;
                        }
                    }
                    catch (Exception itemEx)
                    {
                        failureCount++;
                        errorMessages.Add($"ID: {input.Id} - 处理失败: {itemEx.Message}");
                    }
                }

                // 构建返回消息
                result.Message = $"批量操作完成: 成功 {successCount} 条, 失败 {failureCount} 条";
                if (failureCount > 0)
                {
                    // 如果有失败的记录，设置Tag为0表示整体操作不完全成功
                    result.Tag = 0;
                    result.Message += $"。错误详情: {string.Join("; ", errorMessages.Take(5))}";
                    if (errorMessages.Count > 5)
                    {
                        result.Message += $"...等{errorMessages.Count - 5}个错误";
                    }
                }
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "批量操作失败：" + ex.Message;
            }
            return result;
        }
        /// <summary>
        /// suite页面删除按钮
        /// </summary>
        /// <param name="param"></param>
        /// <returns></returns>
        /// <summary>
        /// 删除测试用例
        /// 1. 根据逗号截取ids
        /// 2. 在suite表中查找TestCaseIds列包含该Id且suite表主键id等于suiteId的记录
        /// 3. 从TestCaseIds中移除指定的ids，但保留其他内容
        /// 4. 返回操作结果
        /// </summary>
        [HttpPost]
        public async Task<TData> DelSuite(string ids, string suiteId)
        {
            if (string.IsNullOrEmpty(ids) || string.IsNullOrEmpty(suiteId) || !long.TryParse(suiteId, out long parsedSuiteId))
            {
                return new TData { Tag = 0, Message = "Invalid parameters" };
            }

            var suiteResult = await suiteBLL.GetEntity(parsedSuiteId);
            if (suiteResult == null || suiteResult.Data == null || suiteResult.Tag != 1)
            {
                return new TData { Tag = 0, Message = "Test suite not found" };
            }

            var suite = suiteResult.Data;

            var idsToRemoveSet = ids.Split(',', StringSplitOptions.RemoveEmptyEntries)
                .Select(id => id.Trim())
                .Where(id => !string.IsNullOrEmpty(id))
                .ToHashSet();

            if (idsToRemoveSet.Count == 0)
            {
                return new TData { Tag = 0, Message = "Invalid ID list" };
            }

            if (string.IsNullOrEmpty(suite.TestCaseIds))
            {
                return new TData { Tag = 1, Message = "Operation successful" };
            }

            var currentTestCaseIdSet = suite.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries)
                .Select(id => id.Trim())
                .ToHashSet();

            var updatedTestCaseIdSet = new HashSet<string>(currentTestCaseIdSet);
            updatedTestCaseIdSet.ExceptWith(idsToRemoveSet);

            suite.TestCaseIds = string.Join(",", updatedTestCaseIdSet);

            foreach (var removedId in idsToRemoveSet.Where(id => !updatedTestCaseIdSet.Contains(id)))
            {
                try
                {
                    var variables = await testCaseVariableBLL.GetList(new TestCaseVariableListParam());
                    if (variables.Data != null)
                    {
                        var toDelete = variables.Data.Where(v => v.TestCaseId == removedId.ParseToLong() && v.SuiteId == parsedSuiteId).ToList();
                        foreach (var v in toDelete)
                        {
                            await testCaseVariableBLL.DeleteForm(v.Id.ParseToString());
                        }
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"Failed to cleanup variables for TestCaseId={removedId}, SuiteId={parsedSuiteId}: {ex.Message}", ex);
                }
            }

            await suiteBLL.SaveForm(suite);
            return new TData { Tag = 1, Message = "Operation successful" };
        }
        /// <summary>
        /// （首页）SiteAware运行功能
        /// </summary>
        /// <param name="siteAwareParam">入参</param>
        /// <returns></returns>
        /// <summary>
        /// </summary>
        [HttpPost]
        public async Task<TData> SiteAwareRun([FromBody] SiteAwareParam siteAwareParam)
        {
            //不等待了，直接返回结果
            siteAwareBLL.SiteAwareAiFlowAsync(siteAwareParam);
            return new TData { Tag = 1, Message = "Operation successful" };
        }
        /// <summary>
        /// （首页）获取SiteAware更新信息
        /// </summary>
        /// <param name="projectId">入参</param>
        /// <returns></returns>
        /// <summary>
        /// </summary>
        [HttpGet]
        public async Task<TData<List<SiteAwareUpdateOutput>>> GetSiteAwareUpdateOutput([FromQuery] string projectId)
        {
            //直接返回结果
            List<SiteAwareUpdateOutput> siteAwareUpdateOutputs = await siteAwareBLL.GetSiteAwareUpdateOutput(projectId);
            return new TData<List<SiteAwareUpdateOutput>> { Tag = 1, Message = "Operation successful", Data = siteAwareUpdateOutputs };
        }
        /// <summary>
        /// （首页）SiteAware知识库运行功能
        /// </summary>
        /// <param name="siteAwareParam">入参</param>
        /// <returns></returns>
        /// <summary>
        /// </summary>
        [HttpPost]
        public async Task<TData> KnowledgeBaseAiFlowVector([FromBody] SiteAwareParam siteAwareParam, string roleId)
        {
            //不等待了，直接返回结果
            await siteAwareBLL.KnowledgeBaseAiFlowVector(siteAwareParam, roleId);
            return new TData { Tag = 1, Message = "Operation successful" };
        }
        /// <summary>
        /// （首页）获取SiteAware历史记录 分页
        /// </summary>
        /// <param name="grabHistoryListParam">入参</param>
        /// <returns></returns>
        /// <summary>
        /// </summary>
        [HttpGet]
        public async Task<TData<List<GrabHistoryPageListOutPut>>> GetGrabHistoryPageList([FromQuery] GrabHistoryListParam grabHistoryListParam)
        {
            List<GrabHistoryPageListOutPut> models = new List<GrabHistoryPageListOutPut>();
            //获取总条数
            int total = await siteAwareBLL.GetGrabHistoryPageListTotal(grabHistoryListParam);
            if (total > 0)
            {
                //获取爬虫历史记录
                models = await siteAwareBLL.GetGrabHistoryPageList(grabHistoryListParam);
            }

            return new TData<List<GrabHistoryPageListOutPut>>
            {
                Data = models,
                Total = total
            };
        }

        /// <summary>
        /// 删除case数据
        /// </summary>
        /// <param name="id">记录ID</param>
        /// <param name="type">删除类型：1=删除CaseArchiveEntity表数据，2=删除TestCasePreProcessEntity表数据</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteCaseData(long id, int type)
        {
            TData result = new TData();
            try
            {
                // 参数验证
                if (id <= 0)
                {
                    result.Tag = 0;
                    result.Message = "ID不能为空";
                    return result;
                }

                switch (type)
                {
                    case 1:
                        // 删除CaseArchiveEntity表中的数据
                        var caseArchiveBLL = new CaseArchiveBLL();
                        await caseArchiveBLL.DeleteForm(id.ToString());
                        result.Tag = 1;
                        result.Message = "删除CaseArchiveEntity数据成功";
                        break;
                    case 2:
                        // 删除TestCasePreProcessEntity中的数据
                        var testCasePreProcessBLL = new TestCasePreProcessBLL();
                        await testCasePreProcessBLL.DeleteForm(id.ToString());
                        result.Tag = 1;
                        result.Message = "删除TestCasePreProcessEntity数据成功";
                        break;
                    default:
                        result.Tag = 0;
                        result.Message = "无效的类型值";
                        break;
                }
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "删除失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        [HttpPost]
        public async Task<TData> SetAutoStepLock([FromBody] SetAutoStepLockInput input)
        {
            if (input == null || input.TestCaseId <= 0)
            {
                return new TData { Tag = 0, Message = "testCaseId 参数无效" };
            }

            var testCaseEntity = await testCaseBLL.GetEntity(input.TestCaseId);
            if (testCaseEntity.Data == null)
            {
                return new TData { Tag = 0, Message = "测试用例不存在" };
            }

            testCaseEntity.Data.AutoStepLock = input.AutoStepLock;
            var saveResult = await testCaseBLL.SaveForm(testCaseEntity.Data);
            if (saveResult.Tag == 1)
            {
                return new TData { Tag = 1, Message = input.AutoStepLock ? "已开启自动锁定" : "已关闭自动锁定" };
            }
            return new TData { Tag = 0, Message = saveResult.Message ?? "Failed to update auto step lock" };
        }

        [HttpPost]
        public async Task<TData<CascadeUnlockResult>> UnlockStep([FromBody] UnlockStepInput input)
        {
            if (input == null || input.TestCaseId <= 0 || input.StepNo <= 0)
            {
                return new TData<CascadeUnlockResult> { Tag = 0, Message = "参数无效" };
            }

            var cascadeResult = await _stepLockProcessor.CascadeUnlockAsync(input.TestCaseId, input.StepNo);
            return cascadeResult;
        }

        [HttpGet]
        public async Task<TData<StepLockStatusResult>> GetStepLockStatus(string testCaseId, string suiteId)
        {
            if (string.IsNullOrEmpty(testCaseId) || !long.TryParse(testCaseId, out long tcId))
            {
                return new TData<StepLockStatusResult> { Tag = 0, Message = "testCaseId 参数无效" };
            }

            var suiteIdLong = suiteId.ParseToLong();
            if (suiteIdLong <= 0)
            {
                return new TData<StepLockStatusResult> { Tag = 0, Message = "suiteId is required" };
            }

            return await _lockStatusProvider.GetStepLockStatusAsync(tcId, suiteIdLong);
        }

        #region Write-Back Standard Steps

        /// <summary>
        /// Get write-back preview data for user review
        /// </summary>
        [HttpGet]
        public async Task<TData<WriteBackPreviewModel>> GetWriteBackPreview(string testCaseId, string suiteId)
        {
            if (string.IsNullOrEmpty(testCaseId) || !long.TryParse(testCaseId, out long tcId))
            {
                return new TData<WriteBackPreviewModel> { Tag = 0, Message = "testCaseId is invalid" };
            }

            long sId = 0;
            if (!string.IsNullOrEmpty(suiteId))
            {
                long.TryParse(suiteId, out sId);
            }

            var writeBackService = new WriteBackService();
            return await writeBackService.GetWriteBackPreviewAsync(tcId, sId);
        }

        /// <summary>
        /// Execute write-back: replace original steps with standard steps
        /// </summary>
        [HttpPost]
        public async Task<TData<string>> WriteBackStandardSteps([FromBody] WriteBackStandardStepsInput input)
        {
            if (input == null || string.IsNullOrEmpty(input.TestCaseId) || !long.TryParse(input.TestCaseId, out long tcId))
            {
                return new TData<string> { Tag = 0, Message = "Invalid input parameters" };
            }

            long sId = 0;
            if (!string.IsNullOrEmpty(input.SuiteId))
            {
                long.TryParse(input.SuiteId, out sId);
            }

            var writeBackBLL = new WriteBackBLL();
            return await writeBackBLL.WriteBackStandardStepsAsync(
                tcId,
                sId,
                input.TargetSteps,
                input.TargetTestCaseDetail,
                input.TargetExpectedResult);
        }

        /// <summary>
        /// Undo WriteBack Completed status
        /// </summary>
        [HttpPost]
        public async Task<TData<bool>> UndoWriteBackCompleted([FromBody] WriteBackInput input)
        {
            if (input == null || input.TestCaseId <= 0)
            {
                return new TData<bool> { Tag = 0, Message = "Invalid input parameters" };
            }

            var writeBackService = new WriteBackService();
            return await writeBackService.UndoWriteBackCompletedAsync(input.TestCaseId);
        }

        /// <summary>
        /// Get WriteBack status for a test case
        /// </summary>
        [HttpGet]
        public async Task<TData<WriteBackStatusModel>> GetWriteBackStatus(long testCaseId)
        {
            if (testCaseId <= 0)
            {
                return new TData<WriteBackStatusModel> { Tag = 0, Message = "testCaseId is invalid" };
            }

            var writeBackService = new WriteBackService();
            return await writeBackService.GetWriteBackStatusAsync(testCaseId);
        }

        #endregion

        #region 直接调用 Orchestrator 执行

        private const int DEFAULT_MAX_CONCURRENT = 3;

        /// <summary>
        /// 获取项目最大并发数（对应 BatchRunContainers，默认 3）
        /// </summary>
        private async Task<int> GetProjectMaxConcurrentAsync(long projectId)
        {
            if (projectId <= 0) return DEFAULT_MAX_CONCURRENT;
            try
            {
                var projectBLL = new ProjectBLL();
                var project = await projectBLL.GetEntity(projectId);
                if (project?.Data == null) return DEFAULT_MAX_CONCURRENT;
                return project.Data.BatchRunContainers > 0
                    ? project.Data.BatchRunContainers
                    : DEFAULT_MAX_CONCURRENT;
            }
            catch
            {
                return DEFAULT_MAX_CONCURRENT;
            }
        }

        /// <summary>
        /// P-Fix-SmoothBatchRun: 获取项目当前活跃运行数（权威源 = 内存锁）
        ///
        /// 旧逻辑：DB 双查（CurrentRunning + RunHistory.Running）取较大值，存在时序竞态
        ///   - Controller 标记 Running 是同步的，但 CurrentRunning 在 Task.Run 内异步写入
        ///   - 如果 DirectRun Task 卡死，RunHistory.Running 不被清理，DB 永远显示有 Running
        ///   - 用户事后查 DB 看到 0 条，但 Controller 调度时看到 5 条
        ///
        /// 新逻辑：用 CaseReentryLockRegistry._activeRunLocks 作为权威源
        ///   - 内存锁由 CaseExecutionOrchestrator 同步 acquire/release
        ///   - 10 分钟过期保证：进程崩溃后 10 分钟锁自动释放
        ///   - 无 DB 时序竞态
        ///
        /// DB 查询仅用于诊断日志（不影响 Active 计数）。
        /// </summary>
        private async Task<int> GetActiveRunningCountAsync(long projectId)
        {
            if (projectId <= 0) return 0;

            /* P-Fix-SmoothBatchRun: 权威源 — 内存锁 */
            var memoryLockCount = CaseReentryLockRegistry.GetActiveRunCount(projectId);

            /* DB 查询（仅诊断日志，不计入 Active）：
             * - 如果 DB 显示 > 内存锁，说明有 background Task 卡死但 RunHistory.Running 没清理
             * - 这种情况由 AutoJob 的 CleanGhostRunningAsync / CleanupZombieCasesAsync 处理
             */
            var currentRunningCount = 0;
            var runningList = await testCaseCurrentRunningBLL.GetList(
                new TestCaseCurrentRunningListParam { ProjectId = projectId });
            if (runningList?.Data != null)
            {
                currentRunningCount = runningList.Data.Count(r =>
                    !r.BaseCreateTime.HasValue ||
                    r.BaseCreateTime.Value.AddMinutes(30) >= DateTime.Now);
            }

            var runHistoryRunningCount = 0;
            var runHistoryList = await testCaseRunHistoryBLL.GetList(
                new TestCaseRunHistoryParam
                {
                    ProjectId = projectId.ToString(),
                    RunStatus = new List<TestCaseRunStatus> { TestCaseRunStatus.Running }
                });
            if (runHistoryList?.Data != null)
            {
                runHistoryRunningCount = runHistoryList.Data.Count(r =>
                    r.StartRunTime.HasValue &&
                    r.StartRunTime.Value.AddMinutes(30) >= DateTime.Now);
            }

            LogHelper.Info($"[ConcurrentCheck] ProjectId={projectId}, Active(MemoryLock)={memoryLockCount}, " +
                $"DB诊断: CurrentRunning={currentRunningCount}, RunHistoryRunning={runHistoryRunningCount}");

            return memoryLockCount;
        }

        /// <summary>
        /// 入队后并发判断 + 直接调 Orchestrator 的公共逻辑
        /// 供 CreateTestCaseRun / CreateTestCaseMonitorRun / CreateTestCaseStandardRun 共用
        /// </summary>
        private async Task TryDirectRunOrchestratorAsync(long testCaseId, long suiteId, long environmentId, long projectId, string runHistoryId, string runMode, bool enableRecording = false)
        {
            /* P-Fix-LockForward: 决策即占位 (reservation-at-decision).
             *
             * Root cause of concurrency overshoot (measured 6 concurrent with
             * maxConcurrent=3): the run lock used to be acquired deep inside
             * ExecuteCaseAsync — SECONDS after this decision point. In that window
             * both DirectRun and AutoJob judged the same "empty slot" from
             * GetActiveRunCount and stacked their launches (TOCTOU race).
             *
             * Fix: acquire the per-case run lock HERE, synchronously, BEFORE the
             * concurrency check. The reservation is immediately visible to
             * GetActiveRunCount for every other dispatcher in this process, closing
             * the race. The lock is:
             *   - adopted idempotently by ExecuteCaseAsync (_runLockPreAcquired)
             *   - released by the background task's finally once launched
             *   - released by THIS method's finally on every early-exit path */
            if (!CaseReentryLockRegistry.TryAcquireRunLock(testCaseId, environmentId, suiteId, projectId))
            {
                LogHelper.Info($"[DirectRun] TestCaseId={testCaseId} run lock not acquired (another path is dispatching or running this case), skipping DirectRun");
                return;
            }

            bool dispatchLaunched = false;
            try
            {
                dispatchLaunched = await TryDirectRunOrchestratorCoreAsync(testCaseId, suiteId, environmentId, projectId, runHistoryId, runMode, enableRecording);
            }
            finally
            {
                if (!dispatchLaunched)
                {
                    /* Early exit (concurrency full / PreFlight failed / duplicate /
                     * Deferred / Finished / exception): give the reservation back. */
                    CaseReentryLockRegistry.ReleaseRunLock(testCaseId, environmentId, suiteId);
                }
            }
        }

        /// <summary>
        /// P-Fix-LockForward: core decision logic, runs AFTER the per-case run lock
        /// has been pre-acquired by TryDirectRunOrchestratorAsync. Returns true if
        /// the background task was launched (its finally owns the lock release);
        /// false on every early-exit path (the caller's finally releases the lock).
        /// </summary>
        private async Task<bool> TryDirectRunOrchestratorCoreAsync(long testCaseId, long suiteId, long environmentId, long projectId, string runHistoryId, string runMode, bool enableRecording = false)
        {
            var maxConcurrent = await GetProjectMaxConcurrentAsync(projectId);
            /* P-Fix-LockForward: the count now includes THIS dispatch's own
             * reservation (acquired by the caller), so the empty-slot judgment is
             * race-free — proceed only while the count INCLUDING ourselves does
             * not exceed the cap. */
            var activeRunningCount = await GetActiveRunningCountAsync(projectId);
            bool canDirectRun = activeRunningCount <= maxConcurrent;

            LogHelper.Info($"[DirectRun] TestCaseId={testCaseId}, 并发判断: Active={activeRunningCount}/{maxConcurrent}, " +
                $"DirectRun={canDirectRun}, RunMode={runMode}");

            if (!canDirectRun)
            {
                LogHelper.Info($"[DirectRun] 并发已满，TestCaseId={testCaseId} RunHistoryId={runHistoryId} 等待 AutoJob 调度");
                return false;
            }

            /* F1 unified dispatch gate: DirectRun must pass the SAME infrastructure
             * PreFlight (DB/MCP/LLM probes) as the AutoJob path. Previously only
             * AutoJob performed these checks, so cases dispatched via the single-case
             * API bypassed them entirely. On failure, leave the case for AutoJob to
             * defer/retry on its next tick — same behavior as the concurrency-full path. */
            var preFlight = await YiSha.Business.AIMCPPlaywright.PreFlightGate.CheckAsync(_configuration);
            if (!preFlight.AllOk)
            {
                LogHelper.Info($"[DirectRun] PreFlight gate failed, TestCaseId={testCaseId} 等待 AutoJob 调度重试. Reason: {preFlight.FailureReason}");
                return false;
            }

            /* Check if this TestCaseId is already running (AutoJob may have picked it up) */
            var existingRunning = await testCaseCurrentRunningBLL.GetList(new TestCaseCurrentRunningListParam());
            if (existingRunning.Data?.Any(r => r.TestCaseId == testCaseId) == true)
            {
                LogHelper.Info($"[DirectRun] TestCaseId={testCaseId} is already in CurrentRunning (AutoJob started it), skipping duplicate DirectRun");
                return false;
            }

            /* 有空闲槽位：检查是否为Deferred状态（依赖未满足），如果是则跳过直接运行 */
            var runHistoryIdLong = runHistoryId.ParseToLong();
            /* P-Fix-DirectRunCTS: register CTS so Stop button works for DirectRun path.
             * Previously CTS was only registered in PostTestCaseToAIAgentJob (AutoJob path),
             * leaving DirectRun cases unstoppable. We capture RunGuid here (after reading
             * RunHistory from DB) and register CTS before launching the background task. */
            string runGuidForCancel = null;
            if (runHistoryIdLong > 0)
            {
                var runHistory = await testCaseRunHistoryBLL.GetEntity(runHistoryIdLong);
                if (runHistory?.Data != null)
                {
                    if (runHistory.Data.RunStatus == TestCaseRunStatus.Deferred)
                    {
                        LogHelper.Info($"[DirectRun] TestCaseId={testCaseId} is Deferred (waiting for upstream), skipping direct run. Will be triggered by DownstreamTrigger when upstream completes.");
                        return false;
                    }

                    if (runHistory.Data.RunStatus == TestCaseRunStatus.Finished)
                    {
                        LogHelper.Info($"[DirectRun] TestCaseId={testCaseId} is already Finished (RunResult={runHistory.Data.RunResult}), skipping direct run.");
                        return false;
                    }

                    runHistory.Data.RunStatus = TestCaseRunStatus.Running;
                    runHistory.Data.StartRunTime = DateTime.Now; // P0: Fix DirectRun StartRunTime (was epoch zero)
                    LogHelper.Info($"[DirectRun-P0] TestCaseId={testCaseId} RunHistoryId={runHistoryId} setting StartRunTime={runHistory.Data.StartRunTime:yyyy-MM-dd HH:mm:ss} (was epoch zero bug)");
                    await testCaseRunHistoryBLL.SaveForm(runHistory.Data);

                    await testCaseCurrentRunningBLL.SaveForm(new TestCaseCurrentRunningEntity
                    {
                        TestCaseId = testCaseId,
                        EnvironmentId = environmentId,
                        RunGuid = runHistory.Data.RunGuid,
                        ProjectId = projectId,
                        SuiteId = suiteId
                    });

                    runGuidForCancel = runHistory.Data.RunGuid;
                    LogHelper.Info($"[DirectRun] RunHistoryId={runHistoryId} 标记为 Running + CurrentRunning 已写入，启动 Orchestrator (RunGuid={runGuidForCancel}, StartRunTime={runHistory.Data.StartRunTime:HH:mm:ss})");
                }
            }

            /* P-Fix-DirectRunCTS: register CancellationToken so Force Stop can cancel
             * the background Orchestrator task. Mirrors PostTestCaseToAIAgentJob L698-699. */
            var directRunCancelToken = RunCancellationRegistry.Register(runGuidForCancel);
            _ = Task.Run(async () =>
            {
                try
                {
                    /* P-Fix-LockForward: runLockPreAcquired=true — the lock was
                     * acquired at the decision point by TryDirectRunOrchestratorAsync;
                     * ExecuteCaseAsync adopts it instead of re-acquiring. */
                    var orchestratorResult = await ExecuteOrchestratorAsync(testCaseId, suiteId, environmentId, runMode, runHistoryIdLong, enableRecording, directRunCancelToken, runLockPreAcquired: true);
                    LogHelper.Info($"[DirectRun] Orchestrator 执行完成: TestCaseId={testCaseId}, Success={orchestratorResult.Success}");

                    // Trigger failure analysis for failed cases
                    if (!orchestratorResult.Success)
                    {
                        /* ExecuteOrchestratorAsync 可能在 OrchestratorEngine 启动前失败（如 WorkFlow 缺失），
                         * 此时 RunHistory 已被标记 Running + CurrentRunning 已写入，需在此清理 */
                        await CleanupDirectRunFailureAsync(
                            testCaseId, environmentId, runHistoryIdLong, orchestratorResult.ErrorMessage);

                        try
                        {
                            var failureAnalysisBLL = new YiSha.Business.AIMCPPlaywright.FailureAnalysisBLL();
                            await failureAnalysisBLL.TriggerAnalysisAsync(runHistoryIdLong);
                        }
                        catch (Exception analysisEx)
                        {
                            LogHelper.Warn($"[DirectRun] TriggerAnalysisAsync failed for RunHistoryId={runHistoryIdLong}: {analysisEx.Message}");
                        }
                    }

                    /* 验证 Finalize 是否正常完成，未完成则记录 Error（不兜底，让问题暴露） */
                    var rhId = runHistoryId.ParseToLong();
                    if (rhId > 0)
                    {
                        var rhCheck = await testCaseRunHistoryBLL.GetEntity(rhId);
                        if (rhCheck?.Data != null && rhCheck.Data.RunStatus != TestCaseRunStatus.Finished)
                        {
                            LogHelper.Error(
                                $"[DirectRun] RunHistoryId={runHistoryId} Finalize 未完成！RunStatus={rhCheck.Data.RunStatus}, " +
                                "Orchestrator 内部 FinalizeRunStatus/WriteFailedEndAndCleanup 可能未执行，请排查");
                        }
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"[DirectRun] Orchestrator 执行异常: TestCaseId={testCaseId}, {ex.Message}");
                    /* Orchestrator 内部 catch 已调 WriteFailedEndAndCleanup，此处仅记录异常 */
                }
                finally
                {
                    /* P-Fix-DirectRunCTS: release CTS to avoid leak. Mirrors
                     * PostTestCaseToAIAgentJob L714 finally block. */
                    RunCancellationRegistry.Release(runGuidForCancel);

                    /* P-Fix-LockForward: release the decision-point reservation.
                     * Idempotent — if ExecuteCaseAsync adopted the lock, its own
                     * finally already released it and this TryRemove is a no-op.
                     * Covers engine failures BEFORE ExecuteCaseAsync was reached
                     * (config error, OpenAI/MCP endpoint unreachable). Mirrors the
                     * AutoJob background task's finally (belt-and-suspenders). */
                    try
                    {
                        CaseReentryLockRegistry.ReleaseRunLock(testCaseId, environmentId, suiteId);
                    }
                    catch (Exception lockEx)
                    {
                        LogHelper.Warn($"[DirectRun] Background Task finally ReleaseRunLock failed for TestCaseId={testCaseId}: {lockEx.Message}");
                    }
                }

                /* 无论成功失败，都尝试触发下游 Deferred case */
                try
                {
                    var rhForTrigger = await testCaseRunHistoryBLL.GetEntity(runHistoryIdLong);
                    if (rhForTrigger?.Data != null && !string.IsNullOrEmpty(rhForTrigger.Data.RunBatchGuid))
                    {
                        var triggerService = new YiSha.Business.AIMCPPlaywright.DownstreamTriggerService();
                        bool upstreamSuccess = rhForTrigger.Data.RunResult == TestCaseRunResult.Success;
                        var releasedCases = await triggerService.OnUpstreamCompletedAsync(
                            testCaseId, rhForTrigger.Data.RunBatchGuid,
                            upstreamSuccess: upstreamSuccess,
                            upstreamCaseName: rhForTrigger.Data.TestName);

                        // Immediately trigger DirectRun for released downstream cases
                        foreach (var released in releasedCases)
                        {
                            LogHelper.Info($"[DownstreamTrigger] Triggering DirectRun for released downstream TestCaseId={released.TestCaseId}, RunHistoryId={released.RunHistoryId}");
                            _ = Task.Run(async () =>
                            {
                                try
                                {
                                    await TryDirectRunOrchestratorAsync(
                                        released.TestCaseId,
                                        released.SuiteId,
                                        released.EnvironmentId,
                                        released.ProjectId,
                                        released.RunHistoryId.ToString(),
                                        "start");
                                }
                                catch (Exception directRunEx)
                                {
                                    LogHelper.Error($"[DownstreamTrigger] DirectRun failed for released TestCaseId={released.TestCaseId}: {directRunEx.Message}");
                                }
                            });
                        }
                    }
                }
                catch (Exception triggerEx)
                {
                    LogHelper.Error($"[DirectRun] DownstreamTrigger failed for TestCaseId={testCaseId}: {triggerEx.Message}");
                }
            });

            /* P-Fix-LockForward: background task launched — its finally owns the
             * lock release now; tell the caller NOT to release the reservation. */
            return true;
        }

        private async Task CleanupDirectRunFailureAsync(
            long testCaseId, long environmentId, long runHistoryId, string errorMessage)
        {
            try
            {
                if (runHistoryId > 0)
                {
                    var rh = await testCaseRunHistoryBLL.GetEntity(runHistoryId);
                    if (rh?.Data != null && rh.Data.RunStatus == TestCaseRunStatus.Running)
                    {
                        rh.Data.RunStatus = TestCaseRunStatus.Finished;
                        rh.Data.RunResult = TestCaseRunResult.Failure;
                        rh.Data.PostResult = errorMessage;
                        rh.Data.EndRunTime = DateTime.Now;
                        await testCaseRunHistoryBLL.SaveForm(rh.Data);
                    }
                }

                if (environmentId > 0)
                {
                    await testCaseCurrentRunningBLL.DeleteByTestCaseId(testCaseId, environmentId.ToString());
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[DirectRun] CleanupDirectRunFailureAsync failed for TestCaseId={testCaseId}: {ex.Message}");
            }
        }

        /// <summary>
        /// 解析 Orchestrator 使用的 AIWorkFlow。
        /// OneForma 等项目：ProjectId + WorkFlowEnum 精确匹配。
        /// Flow 等全局工作流：ProjectId/WorkFlowEnum 为 NULL，按 TestingCopilotConfig 中的 Name 回退。
        /// </summary>
        private async Task<AIWorkFlowEntity> ResolveOrchestratorWorkFlowAsync(long projectId, string runMode)
        {
            var workFlowEnum = runMode == "lock"
                ? WorkFlowEnum.RunLockedTestCase
                : WorkFlowEnum.GenerateAndRunTestCase_MCPTool;

            var workFlowList = await aiWorkFlowBLL.GetList(new AIWorkFlowListParam
            {
                ProjectId = projectId,
                WorkFlowEnum = workFlowEnum
            });
            var workFlow = workFlowList?.Data?.FirstOrDefault();

            if (workFlow == null && runMode == "lock")
            {
                LogHelper.Warn("[ExecuteOrchestrator] RunLockedTestCase 工作流未配置，回退到 GenerateAndRunTestCase_MCPTool");
                workFlowList = await aiWorkFlowBLL.GetList(new AIWorkFlowListParam
                {
                    ProjectId = projectId,
                    WorkFlowEnum = WorkFlowEnum.GenerateAndRunTestCase_MCPTool
                });
                workFlow = workFlowList?.Data?.FirstOrDefault();
            }

            if (workFlow != null)
                return workFlow;

            var configName = runMode == "lock"
                ? GlobalContext.TestingCopilotConfig?.IdentifyEffectOnLockedTestCaseRunner
                : GlobalContext.TestingCopilotConfig?.IdentifyEffectOnTestCaseRunner;

            if (string.IsNullOrWhiteSpace(configName))
                return null;

            var allWorkflows = await aiWorkFlowBLL.GetList(new AIWorkFlowListParam());
            workFlow = allWorkflows?.Data?.FirstOrDefault(w => w.Name == configName);
            if (workFlow != null)
            {
                LogHelper.Info(
                    $"[ExecuteOrchestrator] ProjectId={projectId} 未找到项目级 WorkFlowEnum={workFlowEnum}，" +
                    $"回退到全局工作流 Name={configName}, WorkFlowId={workFlow.Id}");
            }
            return workFlow;
        }

        private async Task<OrchestratorEngineResult> ExecuteOrchestratorAsync(long testCaseId, long suiteId, long environmentId, string runMode, long runHistoryId = 0, bool enableRecording = false, CancellationToken cancellationToken = default, bool runLockPreAcquired = false)
        {
            var testCase = await testCaseBLL.GetEntity(testCaseId);
            if (testCase?.Data == null)
                return new OrchestratorEngineResult { Success = false, ErrorMessage = "TestCase not found" };

            var projectId = testCase.Data.ProjectId;
            var workFlow = await ResolveOrchestratorWorkFlowAsync(projectId, runMode);

            var openAiBaseUrl = _configuration["Orchestrator:OpenAI:BaseUrl"] ?? "";
            var openAiApiKey = _configuration["Orchestrator:OpenAI:ApiKey"] ?? workFlow?.ApiKey;

            if (string.IsNullOrEmpty(openAiApiKey))
                return new OrchestratorEngineResult { Success = false, ErrorMessage = "AIWorkFlowEntity 未配置或 ApiKey 为空，且 Orchestrator:OpenAI:ApiKey 也未配置" };
            var apiType = _configuration["Orchestrator:OpenAI:ApiType"] ?? "azure";
            var apiVersion = _configuration["Orchestrator:OpenAI:ApiVersion"] ?? "2024-12-01-preview";
            var deploymentName = _configuration["Orchestrator:OpenAI:DeploymentName"] ?? "gpt-4.1";

            /* MCP 配置: 统一从 appsettings.json 读取 (项目级 DB 字段已废弃) */
            var mcpBaseUrl = _configuration["Orchestrator:MCP:BaseUrl"] ?? "";
            var oneformaMcpEndpoint = _configuration["Orchestrator:MCP:OneFormaMcpEndpoint"] ?? "";
            var playwrightMcpEndpoint = _configuration["Orchestrator:MCP:PlaywrightMcpEndpoint"]
                ?? $"{mcpBaseUrl.TrimEnd('/')}/api/mcp";

            if (runMode == "start" && string.IsNullOrEmpty(openAiBaseUrl))
                return new OrchestratorEngineResult { Success = false, ErrorMessage = "Run Start 模式需要 Orchestrator:OpenAI:BaseUrl 配置" };

            if (string.IsNullOrEmpty(mcpBaseUrl))
                return new OrchestratorEngineResult { Success = false, ErrorMessage = "Orchestrator:MCP:BaseUrl 未配置 (请检查 appsettings.json)" };

            LogHelper.Info($"[ExecuteOrchestrator] TestCaseId={testCaseId}, SuiteId={suiteId}, " +
                $"EnvironmentId={environmentId}, RunMode={runMode}, McpSource=Global, " +
                $"McpBaseUrl={mcpBaseUrl}, PlaywrightMcpEndpoint={playwrightMcpEndpoint}, OneFormaMcpEndpoint={oneformaMcpEndpoint}");

            var webApiBaseUrl = _configuration["Orchestrator:MCP:WebApiBaseUrl"] ?? "http://localhost:5001";

            /* Spec: unify-harness-update-flow-and-promote-intenthint Task 8 —
             * IntentHintSource config removed. OrchestratorEngine hardcodes db
             * mode (Spec Task 6 — IntentHintLoader always reads
             * TestCaseEntity.IntentHints; legacy_llm/legacy_file removed). */
            using var engine = new OrchestratorEngine(
                openAiBaseUrl, openAiApiKey, mcpBaseUrl,
                oneformaMcpEndpoint: oneformaMcpEndpoint,
                playwrightMcpEndpoint: playwrightMcpEndpoint,
                apiType: apiType,
                apiVersion: apiVersion,
                deploymentName: deploymentName,
                webApiBaseUrl: webApiBaseUrl);

            /* 启用录制模式：enableRecording=true 时注入 RecordingWaiter + RecordingCoordinator */
            if (enableRecording && _recordingWaiter != null && _recordingCoordinator != null)
            {
                engine.SetRecordingInfrastructure(_recordingWaiter, _recordingCoordinator, true);
                LogHelper.Info($"[ExecuteOrchestrator] Recording enabled for TestCaseId={testCaseId}, RunMode={runMode}");
            }

            return await engine.ExecuteAsync(testCaseId, suiteId, environmentId, runMode: runMode, existingRunHistoryId: runHistoryId, cancellationToken: cancellationToken, runLockPreAcquired: runLockPreAcquired);
        }

        /// <summary>
        /// 直接通过 Orchestrator 执行测试用例（跳过入队，仅用于调试/手动触发）
        ///
        /// 支持三种运行模式:
        ///   Run Standard (默认): 已标准化步骤直接执行，不调 Dify 标准化
        ///   Run Start: 先调 Dify StandardTestCase 工作流标准化，再执行
        ///   Run Lock: 从 DB 取锁定脚本直接执行，不调 Dify 标准化
        /// </summary>
        [HttpPost]
        public async Task<TData<OrchestratorEngineResult>> ExecuteTestCaseDirect([FromBody] ExecuteTestCaseDirectInput input)
        {
            if (input.TestCaseId <= 0)
                return new TData<OrchestratorEngineResult> { Tag = 0, Message = "TestCaseId required" };

            var runMode = string.IsNullOrEmpty(input.RunMode) ? "standard" : input.RunMode.ToLower();
            LogHelper.Info($"[ExecuteTestCaseDirect] TestCaseId={input.TestCaseId}, " +
                $"EnvironmentId={input.EnvironmentId}, SuiteId={input.SuiteId}, RunMode={runMode}");

            try
            {
                var result = await ExecuteOrchestratorAsync(input.TestCaseId, input.SuiteId, input.EnvironmentId, runMode);

                LogHelper.Info($"[ExecuteTestCaseDirect] 执行完成: Success={result.Success}, " +
                    $"RunGuid={result.RunGuid}, Error={result.ErrorMessage ?? "(none)"}");

                return new TData<OrchestratorEngineResult>
                {
                    Tag = result.Success ? 1 : 0,
                    Message = result.ErrorMessage,
                    Data = result
                };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[ExecuteTestCaseDirect] 异常: {ex.Message}");
                return new TData<OrchestratorEngineResult>
                {
                    Tag = 0,
                    Message = $"执行异常: {ex.Message}"
                };
            }
        }

        /// <summary>
        /// Temporary: Query AIWorkFlowEntity for debugging
        /// </summary>
        [HttpGet]
        public async Task<TData<List<AIWorkFlowEntity>>> GetAIWorkFlowList([FromQuery] long? projectId)
        {
            var param = new AIWorkFlowListParam();
            if (projectId.HasValue)
                param.ProjectId = projectId;
            var result = await aiWorkFlowBLL.GetList(param);
            return result;
        }

        #endregion

        #region P1-Task9: RerunPrecheckFailed (harness-runtime-executability-precheck)

        /// <summary>
        /// P1-Task9: Re-run the runtime executability precheck against all cases with
        /// PrecheckResult = "failed" (optionally "not_run") for the given project.
        /// This is the closed-loop re-run path — does NOT require a full batch run.
        ///
        /// Spec: harness-runtime-executability-precheck, requirement #5 "Closed-Loop Re-run".
        /// Auto-unblock policy (spec "Open Questions" point 1, default = auto-unblock):
        /// when a precheck-failed case re-runs and PASSES, RunStatus is reset from
        /// Blocked to NoStart so the case becomes eligible for the next batch run.
        /// </summary>
        /// <param name="request">{ projectId: long, headed: bool = false, includeNotRun: bool = false }</param>
        /// <returns>{ total, passed, failed, skipped, unblocked, results: [...], errorMessage }</returns>
        [HttpPost]
        public async Task<JsonResult> RerunPrecheckFailed([FromBody] RerunPrecheckRequest request)
        {
            if (request == null || request.ProjectId <= 0)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = "projectId is required and must be positive",
                });
            }

            try
            {
                var result = await precheckRerunBLL.RerunPrecheckFailedAsync(
                    request.ProjectId, request.Headed, request.IncludeNotRun);

                return new JsonResult(new
                {
                    Tag = 1,
                    Data = result,
                });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Re-run precheck failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// P1-Task9: Get the count of cases with PrecheckResult = "failed" for a project.
        /// Used by the frontend to decide whether to show the "Re-run precheck" button
        /// (button is only visible when N > 0).
        /// </summary>
        [HttpGet]
        public async Task<JsonResult> GetPrecheckFailedCount([FromQuery] long projectId)
        {
            if (projectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                int count = await precheckRerunBLL.GetPrecheckFailedCountAsync(projectId);
                return new JsonResult(new { Tag = 1, Data = new { Count = count } });
            }
            catch (Exception ex)
            {
                return new JsonResult(new { Tag = 0, Message = ex.Message });
            }
        }

        /// <summary>
        /// P0-3 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): batch-write
        /// precheck verdicts to TestCaseEntity. Called by the Python case-level
        /// pipeline's post-precheck hook (_post_precheck_results_to_api) after
        /// running with --include-precheck — in that mode import_postprocess does
        /// NOT run (cases are already in DB), so precheck_results.json must be
        /// persisted via this API. Closes the suite "Re-precheck After Edit"
        /// loop: the UI now shows fresh PrecheckResult / FailedStep / Reason.
        /// Auto-unblocks failed→passed cases (RunStatus Blocked→NoStart), same
        /// policy as RerunPrecheckFailed.
        /// </summary>
        /// <param name="request">
        /// { projectId: long, updates: [{ testCaseId, precheckResult,
        ///   failedStep?: int, failedReason?: string }] }
        /// </param>
        /// <returns>{ tag, data: { total, updated, unblocked, errors: [...] } }</returns>
        [HttpPost]
        public async Task<JsonResult> UpdatePrecheckResults([FromBody] UpdatePrecheckResultsRequest request)
        {
            if (request == null || request.Updates == null || request.Updates.Count == 0)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = "updates must be a non-empty array",
                });
            }
            if (request.Updates.Any(u => u.TestCaseId <= 0))
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = "every update requires a positive testCaseId",
                });
            }

            try
            {
                var result = await precheckRerunBLL.UpdatePrecheckResultsBatchAsync(
                    request.ProjectId, request.Updates);

                return new JsonResult(new
                {
                    Tag = 1,
                    Data = result,
                });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Update precheck results failed: {ex.Message}",
                });
            }
        }

        #endregion

        // ── Spec: ui-drift-auto-detection ──
        // DOM census / drift report endpoints. Called by the Python census+diff
        // pipeline (ImportDomCensusSnapshot / SaveUiDriftReport /
        // UpdateUiDriftStatus) and the frontend Library page (GetDomCensusBatches /
        // GetDomCensusSnapshotList / GetUiDriftStatusCount).
        // Routes follow existing [controller]/[action] convention: /TestCase/{ActionName}

        #region UI Drift Auto-Detection

        /// <summary>
        /// POST /TestCase/ImportDomCensusSnapshot
        /// UI-drift auto-detection: bulk-insert one DOM census batch (one row per
        /// interactive element per page, captured by the Playwright census probe
        /// against the live deployed app). Stored batches feed the drift diff.
        /// </summary>
        /// <param name="request">
        /// { projectId: long, batchId: string, probeTime: DateTime,
        ///   items: [{ pageName, url, elementLabel, elementType, visible,
        ///             enabled, count, inModal }] }
        /// </param>
        /// <returns>{ tag, data: { imported: int } }</returns>
        [HttpPost]
        public async Task<JsonResult> ImportDomCensusSnapshot([FromBody] ImportDomCensusSnapshotRequest request)
        {
            if (request == null || request.ProjectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }
            if (string.IsNullOrEmpty(request.BatchId))
            {
                return new JsonResult(new { Tag = 0, Message = "batchId is required" });
            }
            if (request.Items == null || request.Items.Count == 0)
            {
                return new JsonResult(new { Tag = 0, Message = "items must be a non-empty array" });
            }

            try
            {
                int imported = await uiDriftBLL.ImportDomCensusSnapshotAsync(request);
                return new JsonResult(new
                {
                    Tag = 1,
                    Data = new ImportDomCensusSnapshotResponse { Imported = imported },
                });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Import DOM census snapshot failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// GET /TestCase/GetDomCensusBatches?projectId=...&amp;top=5
        /// UI-drift auto-detection: distinct census batches of a project
        /// (BatchId, ProbeTime = max, ItemCount) ordered by ProbeTime desc.
        /// </summary>
        /// <returns>{ tag, data: [{ batchId, probeTime, itemCount }] }</returns>
        [HttpGet]
        public async Task<JsonResult> GetDomCensusBatches([FromQuery] long projectId, int top = 5)
        {
            if (projectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                var batches = await uiDriftBLL.GetDomCensusBatchesAsync(projectId, top < 1 ? 5 : top);
                return new JsonResult(new { Tag = 1, Data = batches });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get DOM census batches failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/GetDomCensusSnapshotList
        /// UI-drift auto-detection: page through all snapshot rows of one census
        /// batch. Response mirrors the GetSuiteTestCasePageList shape
        /// (Data rows + Total).
        /// </summary>
        /// <param name="input">
        /// { projectId: long, batchId: string, pageSize, pageIndex, sort, sortType }
        /// </param>
        /// <returns>{ tag, data: [snapshot rows], total: int }</returns>
        [HttpPost]
        public async Task<JsonResult> GetDomCensusSnapshotList([FromBody] DomCensusSnapshotListParam input)
        {
            if (input == null || input.ProjectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }
            if (string.IsNullOrEmpty(input.BatchId))
            {
                return new JsonResult(new { Tag = 0, Message = "batchId is required" });
            }

            try
            {
                var result = await uiDriftBLL.GetDomCensusSnapshotListAsync(input, (Pagination)input);
                return new JsonResult(new
                {
                    Tag = result.Tag,
                    Message = result.Message,
                    Data = result.Data,
                    Total = result.Total,
                });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get DOM census snapshot list failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/SaveUiDriftReport
        /// UI-drift auto-detection: bulk-insert the diff between two census
        /// batches (one row per Added / Removed / Changed element). DetectedAt
        /// is stamped server-side at save time.
        /// </summary>
        /// <param name="request">
        /// { projectId: long, batchIdPrev: string, batchIdLatest: string,
        ///   items: [{ pageName, elementLabel, changeType, detail }] }
        /// </param>
        /// <returns>{ tag, data: { saved: int } }</returns>
        [HttpPost]
        public async Task<JsonResult> SaveUiDriftReport([FromBody] SaveUiDriftReportRequest request)
        {
            if (request == null || request.ProjectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }
            if (string.IsNullOrEmpty(request.BatchIdPrev) || string.IsNullOrEmpty(request.BatchIdLatest))
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = "batchIdPrev and batchIdLatest are required",
                });
            }
            if (request.Items == null || request.Items.Count == 0)
            {
                return new JsonResult(new { Tag = 0, Message = "items must be a non-empty array" });
            }

            try
            {
                int saved = await uiDriftBLL.SaveUiDriftReportAsync(request);
                return new JsonResult(new
                {
                    Tag = 1,
                    Data = new SaveUiDriftReportResponse { Saved = saved },
                });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Save UI drift report failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/UpdateUiDriftStatus
        /// UI-drift auto-detection: bulk-write drift verdicts back to
        /// TestCaseEntity. Narrow update — only UiDriftStatus / UiDriftDetail /
        /// DriftBaselineVersion (+ BaseModifyTime) are touched, mirroring
        /// UpdatePrecheckResults. An empty/null driftBaselineVersion keeps the
        /// row's existing version (never overwritten with an empty value).
        /// </summary>
        /// <param name="request">
        /// { updates: [{ testCaseId: long, uiDriftStatus: string,
        ///               uiDriftDetail: string, driftBaselineVersion: string }] }
        /// </param>
        /// <returns>{ tag, data: { updated: int } }</returns>
        [HttpPost]
        public async Task<JsonResult> UpdateUiDriftStatus([FromBody] UpdateUiDriftStatusRequest request)
        {
            if (request == null || request.Updates == null || request.Updates.Count == 0)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = "updates must be a non-empty array",
                });
            }
            if (request.Updates.Any(u => u.TestCaseId <= 0))
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = "every update requires a positive testCaseId",
                });
            }
            // Versioned-baseline triage (spec: versioned-baseline-drift-triage)
            // adds changed/unchanged; the legacy clean/drifted values stay valid
            // for backward compatibility with older probe runs.
            if (request.Updates.Any(u => u.UiDriftStatus != "clean"
                && u.UiDriftStatus != "drifted"
                && u.UiDriftStatus != "not_checked"
                && u.UiDriftStatus != "changed"
                && u.UiDriftStatus != "unchanged"))
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = "uiDriftStatus must be one of: changed, unchanged, not_checked, clean, drifted",
                });
            }

            try
            {
                int updated = await uiDriftBLL.UpdateUiDriftStatusAsync(request);
                return new JsonResult(new
                {
                    Tag = 1,
                    Data = new UpdateUiDriftStatusResponse { Updated = updated },
                });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Update UI drift status failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// GET /TestCase/GetUiDriftStatusCount?projectId=...
        /// UI-drift auto-detection: project-level drift summary over non-deleted
        /// cases. Drifted = UiDriftStatus == "drifted"; NotDrifted = everything
        /// else (clean + not_checked + null/empty).
        /// </summary>
        /// <returns>{ tag, data: { drifted: int, notDrifted: int } }</returns>
        [HttpGet]
        public async Task<JsonResult> GetUiDriftStatusCount([FromQuery] long projectId)
        {
            if (projectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                var counts = await uiDriftBLL.GetUiDriftStatusCountAsync(projectId);
                return new JsonResult(new { Tag = 1, Data = counts });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get UI drift status count failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// GET /TestCase/GetUiDriftReports?projectId=...&amp;top=100
        /// UI-drift auto-detection: the latest page-level drift report rows
        /// (PageName / ElementLabel / ChangeType / Detail — the "why" behind
        /// drifted verdicts). Read-only: renders whatever the last
        /// SaveUiDriftReport persisted, never triggers a census re-probe.
        /// </summary>
        /// <returns>{ tag, data: [UiDriftReportEntity rows], detectedAt desc }</returns>
        [HttpGet]
        public async Task<JsonResult> GetUiDriftReports([FromQuery] long projectId, [FromQuery] int top = 100)
        {
            if (projectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                var reports = await uiDriftBLL.GetUiDriftReportsAsync(projectId, top < 1 ? 100 : Math.Min(top, 500));
                return new JsonResult(new { Tag = 1, Data = reports });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get UI drift reports failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// GET /TestCase/GetDriftVersionSummary?projectId=...&amp;version=v1.2
        /// Versioned-baseline drift triage (spec: versioned-baseline-drift-triage):
        /// version-scoped drift summary over non-deleted cases, computed purely
        /// from UiDriftStatus + DriftBaselineVersion (no census diffing).
        /// drifted = legacy mask-source verdicts in their own bucket; not_checked
        /// covers every case without a changed/drifted/unchanged verdict at this
        /// version. version_distortion = "code changed but version not bumped".
        /// Version master (master-data revision): ``version`` may be the stable
        /// VersionCode OR the formal DisplayName (either matches); an omitted
        /// version summarizes the project's newest STAMPED census batch (the
        /// Home default-resolution rule — only a project with no stamped batch
        /// falls back to the "not initialized" empty-stamp bucket).
        /// The response echoes the resolved versionCode + versionName.
        /// </summary>
        /// <returns>{ tag, data: { changed, drifted, unchanged, not_checked, version_distortion, versionCode, versionName } }</returns>
        [HttpGet]
        public async Task<JsonResult> GetDriftVersionSummary([FromQuery] long projectId, [FromQuery] string version)
        {
            if (projectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                var summary = await uiDriftBLL.GetDriftVersionSummaryAsync(projectId, version ?? "");
                return new JsonResult(new { Tag = 1, Data = summary });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get drift version summary failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// GET /TestCase/GetDriftVersionMasterList?projectId=...
        /// Version master (master-data revision): all known baseline versions of
        /// a project, oldest first. Each row: { id, projectId, versionCode,
        /// displayName, confirmed, source, remark } — census rows and case
        /// verdicts store the stable versionCode; displayName is the formal
        /// name editable via SaveDriftVersionMaster.
        /// </summary>
        /// <returns>{ tag, data: [DriftVersionMasterModel] }</returns>
        [HttpGet]
        public async Task<JsonResult> GetDriftVersionMasterList([FromQuery] long projectId)
        {
            if (projectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                var masters = await uiDriftBLL.GetDriftVersionMasterListAsync(projectId);
                return new JsonResult(new { Tag = 1, Data = masters });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get drift version master list failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/ResolveDriftVersionMaster
        /// Version master (master-data revision): return-or-create the master
        /// row for a raw version text (the census probe calls this at startup
        /// with the FE package.json version). rawVersion non-empty → find by
        /// DisplayName (then VersionCode); create when missing (VersionCode =
        /// next auto number V1/V2/..., DisplayName = rawVersion, Source =
        /// "pkg"). rawVersion empty → return the project's unconfirmed manual
        /// draft row; create it when missing (Source = "manual", no name yet).
        /// </summary>
        /// <param name="request">{ projectId: long, rawVersion: string (nullable) }</param>
        /// <returns>{ tag, data: DriftVersionMasterModel }</returns>
        [HttpPost]
        public async Task<JsonResult> ResolveDriftVersionMaster([FromBody] ResolveDriftVersionMasterRequest request)
        {
            if (request == null || request.ProjectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                var master = await uiDriftBLL.ResolveDriftVersionMasterAsync(request);
                return new JsonResult(new { Tag = 1, Data = master });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Resolve drift version master failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/SaveDriftVersionMaster
        /// Version master (master-data revision): create (id = 0) or update
        /// (id &gt; 0) a master row. Only displayName / confirmed / remark are
        /// editable — versionCode is allocated server-side and NEVER changed,
        /// so renaming the formal version name is a one-row edit with
        /// whole-chain effect (Library dropdown, Home card, summaries).
        /// </summary>
        /// <param name="request">
        /// { id: long (0 = create), projectId: long (create only),
        ///   displayName: string, confirmed: bool|null, remark: string }
        /// </param>
        /// <returns>{ tag, data: DriftVersionMasterModel }</returns>
        [HttpPost]
        public async Task<JsonResult> SaveDriftVersionMaster([FromBody] SaveDriftVersionMasterRequest request)
        {
            if (request == null)
            {
                return new JsonResult(new { Tag = 0, Message = "request body is required" });
            }

            try
            {
                var master = await uiDriftBLL.SaveDriftVersionMasterAsync(request);
                return new JsonResult(new { Tag = 1, Data = master });
            }
            catch (ArgumentException ex)
            {
                return new JsonResult(new { Tag = 0, Message = ex.Message });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Save drift version master failed: {ex.Message}",
                });
            }
        }

        #endregion

        // ── Spec: role-permission-handling-and-case-dualization ──
        // 权限墙双轨处置 endpoints. Called by the Python role_recovery
        // orchestrator (UpdateRoleHandleStatus) and the Library / Home UI
        // (GetRoleHandleSummary stat block + ConfirmRoleHandle Popconfirm).
        // Routes follow existing [controller]/[action] convention: /TestCase/{ActionName}

        #region Role Handling (权限墙双轨处置)

        private readonly RoleHandleBLL roleHandleBLL = new RoleHandleBLL();

        /// <summary>
    /// GET /TestCase/GetRoleHandleSummary?projectId=...
    /// 权限墙双轨处置: project-level counters for the Library
    /// "Role Handling (N)" stat block and the Home Role Handling tab —
    /// { wall, privileged, needs_human, wall_broken, pending, lastHandledAt }.
    /// wallBroken = non-deleted cases whose RoleHandleDetail contains
    /// 'wall_broken' (权限墙失效 alarm, 安全级发现).
    /// pending = medium-confidence privileged clones awaiting confirmation
    /// (待确认 — role_privileged AND detail IS NULL/''/LIKE '%pending%').
    /// </summary>
    /// <returns>{ tag, data: { wall, privileged, needs_human, wall_broken, pending, lastHandledAt } }</returns>
        [HttpGet]
        public async Task<JsonResult> GetRoleHandleSummary([FromQuery] long projectId)
        {
            if (projectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }

            try
            {
                var summary = await roleHandleBLL.GetRoleHandleSummaryAsync(projectId);
                return new JsonResult(new { Tag = 1, Data = summary });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get role handle summary failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/UpdateRoleHandleStatus
        /// 权限墙双轨处置: bulk-write the per-case role-handling marker
        /// (RoleHandleStatus + RoleHandleDetail + RoleHandledAt) and backfill
        /// RoleId. Safety contract (spec "角色回填安全"):
        ///   - status closed set: role_wall | role_privileged | needs_human;
        ///   - every caseId must exist under projectId;
        ///   - a non-empty roleId must ∈ the project's AgentAccountSecret role
        ///     domain (非法角色名拒绝写入 — NOTHING is written on violation);
        ///   - roleId fills EMPTY RoleIds only (手工值保护, 非空不覆盖).
        /// </summary>
        /// <param name="request">
        /// { projectId: long, caseIds: [long], status: string,
        ///   detail: string (nullable), roleId: string (optional) }
        /// </param>
        /// <returns>{ tag, data: { updated, roleIdBackfilled, roleIdSkipped } }</returns>
        [HttpPost]
        public async Task<JsonResult> UpdateRoleHandleStatus([FromBody] UpdateRoleHandleStatusRequest request)
        {
            if (request == null || request.CaseIds == null || request.CaseIds.Count == 0)
            {
                return new JsonResult(new { Tag = 0, Message = "caseIds must be a non-empty array" });
            }
            if (request.ProjectId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "projectId is required" });
            }
            if (request.CaseIds.Any(id => id <= 0))
            {
                return new JsonResult(new { Tag = 0, Message = "every caseId must be positive" });
            }

            try
            {
                var result = await roleHandleBLL.UpdateRoleHandleStatusAsync(request);
                return new JsonResult(new { Tag = 1, Data = result });
            }
            catch (InvalidOperationException ex)
            {
                // Role-domain / case-scope violations → 非法拒绝, nothing written.
                LogHelper.Warn($"[TestCaseController.UpdateRoleHandleStatus] rejected: {ex.Message}");
                return new JsonResult(new { Tag = 0, Message = ex.Message });
            }
            catch (ArgumentException ex)
            {
                return new JsonResult(new { Tag = 0, Message = ex.Message });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Update role handle status failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/ConfirmRoleHandle
        /// 权限墙双轨处置: medium-confidence Popconfirm 一键确认 — sets
        /// RoleHandleDetail='confirmed' (+ RoleHandledAt) and, when
        /// environmentId is supplied, enqueues the case through the existing
        /// TestCaseEnqueueService batch mechanism (same path as
        /// EnqueueAllForProject: dependency resolution + login mutex).
        /// </summary>
        /// <param name="request">
        /// { caseId: long (required), environmentId: long (required to enqueue),
        ///   suiteId: long (optional) }
        /// </param>
        /// <returns>{ tag, data: { updated, enqueued, batchRunId } }</returns>
        [HttpPost]
        public async Task<JsonResult> ConfirmRoleHandle([FromBody] ConfirmRoleHandleRequest request)
        {
            if (request == null || request.CaseId <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "caseId is required" });
            }

            try
            {
                int updated = await roleHandleBLL.ConfirmRoleHandleAsync(request.CaseId);
                if (updated <= 0)
                {
                    return new JsonResult(new
                    {
                        Tag = 0,
                        Message = $"case {request.CaseId} not found",
                    });
                }

                var response = new ConfirmRoleHandleResponse { Updated = updated };
                if (request.EnvironmentId > 0)
                {
                    // 复用现有入队机制 — identical request shape as
                    // EnqueueAllForProject (AllowNoStartUpdate so an already
                    // NoStart case is re-queued idempotently; CleanCurrentRunning
                    // clears stale running records; ResetRunTimes for a clean rerun).
                    var batchResult = await _enqueueService.EnqueueTestCaseBatchAsync(
                        new List<EnqueueTestCaseRequest>
                        {
                            new EnqueueTestCaseRequest
                            {
                                TestCaseId = request.CaseId,
                                EnvironmentId = request.EnvironmentId,
                                SuiteId = request.SuiteId,
                                ScreenName = ScreenNameEnum.Single,
                                AllowNoStartUpdate = true,
                                CleanCurrentRunning = true,
                                ResetRunTimes = true,
                            },
                        },
                        request.SuiteId);
                    response.Enqueued = batchResult.TotalEnqueued > 0;
                    response.BatchRunId = batchResult.BatchRunId;
                    LogHelper.Info(
                        $"[TestCaseController.ConfirmRoleHandle] enqueue — caseId={request.CaseId}, "
                        + $"enqueued={batchResult.TotalEnqueued}, failed={batchResult.TotalFailed}, "
                        + $"batchRunId={batchResult.BatchRunId}");
                }
                else
                {
                    LogHelper.Info(
                        $"[TestCaseController.ConfirmRoleHandle] confirmed without enqueue "
                        + $"(environmentId missing) — caseId={request.CaseId}");
                }
                return new JsonResult(new { Tag = 1, Data = response });
            }
            catch (ArgumentException ex)
            {
                return new JsonResult(new { Tag = 0, Message = ex.Message });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Confirm role handle failed: {ex.Message}",
                });
            }
        }

        #endregion

        // ── Spec: appium-device-routing-by-role-design §3.3 ──
        // Role 级 Appium 设备路由配置 CRUD. Consumed by the 管理配置页 (Web 仓,
        // 仿 Project Setting App 配置区模式). 路由消费端为 OrchestratorEngine
        // (GetEntityByRoleId, 仅 IsActive=1 且 BaseIsDelete=0). 响应统一
        // {Tag, Data|Message}，参数校验失败直接 Tag=0，业务校验违规
        // (InvalidOperationException) → 拒绝写入（RoleHandle 三件套同款形态）。
        // Routes follow existing [controller]/[action] convention: /TestCase/{ActionName}

        #region Device Config (Role 级 Appium 设备路由配置)

        private readonly TestCaseDeviceConfigBLL _deviceConfigBLL = new TestCaseDeviceConfigBLL();

        /// <summary>
        /// GET /TestCase/GetDeviceConfigList?keyword=&amp;includeInactive=
        /// 配置列表（RoleId/设备名/服务器摘要），keyword 按 RoleId 子串过滤。
        /// includeInactive=false 时仅返回启用行；软删行恒不返回。
        /// </summary>
        [HttpGet]
        public async Task<JsonResult> GetDeviceConfigList([FromQuery] string keyword, [FromQuery] bool includeInactive = false)
        {
            try
            {
                var list = await _deviceConfigBLL.GetList(keyword, includeInactive);
                return new JsonResult(new { Tag = 1, Data = list });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get device config list failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// GET /TestCase/GetDeviceConfig?id= 或 ?roleId=
        /// 单条详情（ExtraCapabilitiesJson 原文回显）。id 优先；id 缺省时按
        /// roleId（trim 归一后精确匹配，未启用行也返回以便编辑回显）。均未提供
        /// 或不存在 → Tag=0。
        /// </summary>
        [HttpGet]
        public async Task<JsonResult> GetDeviceConfig([FromQuery] long id = 0, [FromQuery] string roleId = null)
        {
            if (id <= 0 && string.IsNullOrWhiteSpace(roleId))
            {
                return new JsonResult(new { Tag = 0, Message = "id or roleId is required" });
            }

            try
            {
                TestCaseDeviceConfigEntity config;
                if (id > 0)
                {
                    config = await _deviceConfigBLL.GetEntity(id);
                }
                else
                {
                    // 管理回显需含停用行：按 roleId 精确过滤（BaseIsDelete=0，不限 IsActive）
                    var list = await _deviceConfigBLL.GetList(roleId.Trim(), includeInactive: true);
                    config = list.FirstOrDefault(e => e.RoleId == roleId.Trim());
                }
                if (config == null)
                {
                    return new JsonResult(new { Tag = 0, Message = "device config not found" });
                }
                return new JsonResult(new { Tag = 1, Data = config });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Get device config failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/SaveDeviceConfig
        /// Upsert：Id=0 新建、Id&gt;0 编辑。服务端校验：RoleId trim 归一必填 ≤200、
        /// AppiumServerUrl 必填去尾斜杠、ExtraCapabilitiesJson ≤8KB 且为 JSON
        /// object（不下发畸形 caps）、RoleId 唯一（BaseIsDelete=0 范围，与过滤
        /// 唯一索引同口径）——违规 Tag=0 拒绝，不写库。
        /// </summary>
        /// <param name="request">SaveDeviceConfigRequest（见 YiSha.Model.APIInput.TestCase）</param>
        /// <returns>{ tag, data: { id, roleId } }</returns>
        [HttpPost]
        public async Task<JsonResult> SaveDeviceConfig([FromBody] SaveDeviceConfigRequest request)
        {
            if (request == null)
            {
                return new JsonResult(new { Tag = 0, Message = "request body is required" });
            }

            try
            {
                var entity = new TestCaseDeviceConfigEntity
                {
                    Id = request.Id,
                    RoleId = request.RoleId,
                    AppiumServerUrl = request.AppiumServerUrl,
                    DeviceUdid = request.DeviceUdid,
                    DeviceName = request.DeviceName,
                    PlatformVersion = request.PlatformVersion,
                    DefaultAppPackage = request.DefaultAppPackage,
                    ExtraCapabilitiesJson = request.ExtraCapabilitiesJson,
                    IsActive = request.IsActive,
                };
                await _deviceConfigBLL.SaveForm(entity);
                LogHelper.Info(
                    $"[TestCaseController.SaveDeviceConfig] saved — id={entity.Id}, roleId={entity.RoleId}, "
                    + $"server={entity.AppiumServerUrl}, isActive={entity.IsActive}");
                return new JsonResult(new { Tag = 1, Data = new { id = entity.Id, roleId = entity.RoleId } });
            }
            catch (InvalidOperationException ex)
            {
                // RoleId 唯一性 / JSON 语法 / 字段校验违规 → 拒绝, nothing written.
                LogHelper.Warn($"[TestCaseController.SaveDeviceConfig] rejected: {ex.Message}");
                return new JsonResult(new { Tag = 0, Message = ex.Message });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Save device config failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/DeleteDeviceConfig — 软删（BaseIsDelete=1）：该 Role 的
        /// 路由随即降级回默认链（执行中 case 已缓存 profile，本次运行按旧配置
        /// 走完，§10.1 一致性窗口）；软删释放过滤唯一索引槽位，Role 名可复用。
        /// </summary>
        [HttpPost]
        public async Task<JsonResult> DeleteDeviceConfig([FromBody] DeleteDeviceConfigRequest request)
        {
            if (request == null || request.Id <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "id is required" });
            }

            try
            {
                bool deleted = await _deviceConfigBLL.DeleteForm(request.Id);
                if (!deleted)
                {
                    return new JsonResult(new { Tag = 0, Message = $"device config {request.Id} not found" });
                }
                LogHelper.Info($"[TestCaseController.DeleteDeviceConfig] soft-deleted — id={request.Id}");
                return new JsonResult(new { Tag = 1, Data = new { id = request.Id, deleted = true } });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Delete device config failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/SetDeviceConfigActive — 启用/停用切换。停用（IsActive=0）
        /// = 路由降级回默认链（§6 场景②）；不占用删除语义，Role 名仍被唯一索引持有。
        /// </summary>
        [HttpPost]
        public async Task<JsonResult> SetDeviceConfigActive([FromBody] SetDeviceConfigActiveRequest request)
        {
            if (request == null || request.Id <= 0)
            {
                return new JsonResult(new { Tag = 0, Message = "id is required" });
            }

            try
            {
                bool updated = await _deviceConfigBLL.SetActive(request.Id, request.IsActive);
                if (!updated)
                {
                    return new JsonResult(new { Tag = 0, Message = $"device config {request.Id} not found" });
                }
                LogHelper.Info(
                    $"[TestCaseController.SetDeviceConfigActive] id={request.Id}, isActive={request.IsActive}");
                return new JsonResult(new { Tag = 1, Data = new { id = request.Id, isActive = request.IsActive } });
            }
            catch (Exception ex)
            {
                return new JsonResult(new
                {
                    Tag = 0,
                    Message = $"Set device config active failed: {ex.Message}",
                });
            }
        }

        /// <summary>
        /// POST /TestCase/TestDeviceConfigConnectivity — 连通性测试（管理页
        /// [测试连通] 按钮，spec: appium-device-routing-by-role-design §3.3/§3.4）。
        /// 对 server 发 GET /status（W3C handshake，5s 超时）报告 reachable +
        /// 版本；deviceUdid 非空时再 GET /sessions 报告目标 udid 是否已被活动
        /// session 占用（udidBusy，§8.2 同一探测口径）。探测失败不抛异常——
        /// reachable=false + detail 回显原因，由前端行内展示。
        /// </summary>
        /// <returns>{ tag, data: { reachable, version, udidBusy, detail } }
        /// （udidBusy=null 表示未提供 udid 或探测未执行）</returns>
        [HttpPost]
        public async Task<JsonResult> TestDeviceConfigConnectivity(
            [FromBody] TestDeviceConfigConnectivityRequest request)
        {
            if (request == null || string.IsNullOrWhiteSpace(request.AppiumServerUrl))
            {
                return new JsonResult(new { Tag = 0, Message = "appiumServerUrl is required" });
            }

            // 归一：去尾斜杠；缺 scheme 补 http://（WaitForFrontendReadyAsync 同款口径）
            string baseUrl = request.AppiumServerUrl.Trim().TrimEnd('/');
            if (!baseUrl.StartsWith("http://", StringComparison.OrdinalIgnoreCase)
                && !baseUrl.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
            {
                baseUrl = "http://" + baseUrl;
            }
            string udid = request.DeviceUdid?.Trim();

            bool reachable = false;
            string version = null;
            bool? udidBusy = null;
            string detail = null;

            using (var httpClient = new HttpClient { Timeout = TimeSpan.FromSeconds(5) })
            {
                // ① GET /status — W3C: {"value":{"ready":true,...,"build":{"version":"..."}}}
                try
                {
                    var statusResponse = await httpClient.GetAsync($"{baseUrl}/status");
                    if (statusResponse.IsSuccessStatusCode)
                    {
                        var statusJson = JObject.Parse(await statusResponse.Content.ReadAsStringAsync());
                        version = statusJson["value"]?["build"]?["version"]?.ToString();
                        reachable = true;
                    }
                    else
                    {
                        detail = $"GET /status → HTTP {(int)statusResponse.StatusCode}";
                    }
                }
                catch (Exception ex)
                {
                    // 网络/超时/非 JSON 响应统一归为不可达（探测端点永不 500）
                    detail = $"GET /status failed: {ex.Message}";
                }

                // ② GET /sessions — 目标 udid 占用探测（仅 udid 非空且 server 可达时）
                if (reachable && udid != null)
                {
                    try
                    {
                        var sessionsResponse = await httpClient.GetAsync($"{baseUrl}/sessions");
                        if (sessionsResponse.IsSuccessStatusCode)
                        {
                            var sessionsJson = JObject.Parse(await sessionsResponse.Content.ReadAsStringAsync());
                            udidBusy = SessionsContainUdid(sessionsJson["value"], udid);
                        }
                        else
                        {
                            detail = $"GET /sessions → HTTP {(int)sessionsResponse.StatusCode}";
                        }
                    }
                    catch (Exception ex)
                    {
                        // /sessions 探测失败不影响 reachable 结论，仅占用结果未知
                        detail = $"GET /sessions failed: {ex.Message}";
                    }
                }
            }

            LogHelper.Info(
                $"[TestCaseController.TestDeviceConfigConnectivity] server={baseUrl}, udid={udid ?? "(none)"}"
                + $" → reachable={reachable}, version={version ?? "(unknown)"}, udidBusy={udidBusy?.ToString() ?? "n/a"}");
            return new JsonResult(new { Tag = 1, Data = new { reachable, version, udidBusy, detail } });
        }

        /// <summary>
        /// /sessions 响应中是否包含指定 udid 的活动 session。W3C value 为
        /// [{"id":..,"capabilities":{..}}] 数组；legacy 可能是单对象。caps 键名
        /// 覆盖 udid/deviceUDID 及 appium: 前缀变体；caps 缺失时按序列化原文
        /// 包含判定（§8.2 "占用"口径：宁报占用不漏报）。
        /// </summary>
        private static bool SessionsContainUdid(JToken sessionsValue, string udid)
        {
            if (sessionsValue == null)
            {
                return false;
            }
            IEnumerable<JToken> sessions = sessionsValue.Type == JTokenType.Array
                ? sessionsValue.Children()
                : new[] { sessionsValue };
            foreach (var session in sessions)
            {
                if (session == null)
                {
                    continue;
                }
                var caps = session["capabilities"] as JObject;
                if (caps != null)
                {
                    foreach (var key in new[] { "udid", "deviceUDID", "appium:udid", "appium:deviceUDID" })
                    {
                        if (string.Equals(caps[key]?.ToString(), udid, StringComparison.Ordinal))
                        {
                            return true;
                        }
                    }
                }
                if (session.ToString(Formatting.None).Contains(udid))
                {
                    return true;
                }
            }
            return false;
        }

        #endregion

        // ── Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7) ──
        // IntentHint persistence endpoints. Used by:
        //   - harness import_pre_sediment.py (POST UpdateIntentHints)
        //   - Frontend TestCasePage "Allow LLM Fallback" toggle (POST SetLlmFallbackEligible)
        //   - Frontend "sort by harness time" / "filter by LLM eligible" UI (GET by-harness-time / by-llm-eligible)
        // Routes follow existing [controller]/[action] convention: /TestCase/{ActionName}

        #region IntentHint Persistence (Task 7)

        private readonly IntentHintBLL _intentHintBLL = new IntentHintBLL();

        /// <summary>
        /// GET /TestCase/GetIntentHints?caseId=...
        /// Spec Task 7.6 — read IntentHints JSON for a case.
        /// Returns Tag=1 + Data=null when case exists but IntentHints column is NULL (legacy case).
        /// </summary>
        [HttpGet]
        public async Task<TData<List<YiSha.Business.AIMCPPlaywright.Orchestrator.IntentHintEntry>>> GetIntentHints(long caseId)
        {
            return await _intentHintBLL.GetIntentHintsAsync(caseId);
        }

        /// <summary>
        /// POST /TestCase/UpdateIntentHints?caseId=...
        /// Body: {"intentHints": "&lt;json&gt;", "obtainedAt": "2026-08-13T...", "source": "harness_standardize"}
        /// Spec Task 7.6 — harness writes IntentHints JSON + timestamp + syncs case-level eligible flag.
        /// </summary>
        [HttpPost]
        public async Task<TData<int>> UpdateIntentHints(long caseId, [FromBody] UpdateIntentHintsRequest body)
        {
            if (body == null)
            {
                return new TData<int> { Tag = 0, Message = "Request body is required" };
            }

            DateTime obtainedAt = body.ObtainedAtIso != null
                ? DateTime.Parse(body.ObtainedAtIso, null, System.Globalization.DateTimeStyles.RoundtripKind)
                : DateTime.UtcNow;

            return await _intentHintBLL.UpdateIntentHintsAsync(caseId, body.IntentHints, obtainedAt, body.Source ?? "harness_standardize");
        }

        /// <summary>
        /// POST /TestCase/UpdateTestStepComplete?caseId=...
        /// Body: {"testStepCompleteJson": "&lt;json or base64&gt;"}
        /// Spec Task 1.2 — harness/UI writes the TestStepComplete JSON blob for a case.
        /// Uses direct SQL UPDATE (like UpdateIntentHints) to bypass SaveForm optimistic-lock
        /// check, since batch_standardizer POSTs IntentHints then TSC in rapid succession.
        /// Phase A TSC migration: TSC now lives on TestCaseEntity only; RunHistory.TSC is a
        /// read-only snapshot (no longer synced here).
        /// </summary>
        [HttpPost]
        public async Task<TData<int>> UpdateTestStepComplete(
            long caseId,
            [FromBody] UpdateTestStepCompleteRequest body,
            string environmentId = "",
            string suiteId = "")
        {
            LogHelper.Info(
                $"[TestCaseController.UpdateTestStepComplete] enter — caseId={caseId}, " +
                $"body_null={body == null}, tsc_json_len={body?.TestStepCompleteJson?.Length ?? 0}, " +
                $"envId={environmentId}, suiteId={suiteId}");

            if (body == null)
            {
                return new TData<int> { Tag = 0, Message = "Request body is required" };
            }

            // 1. Direct SQL UPDATE on TestCaseEntity — bypasses SaveForm optimistic-lock check.
            var result = await testCaseBLL.UpdateTestStepCompleteFieldAsync(caseId, body.TestStepCompleteJson);
            LogHelper.Info(
                $"[TestCaseController.UpdateTestStepComplete] TestCase updated — caseId={caseId}, " +
                $"tag={result.Tag}, rows={result.Data}");

            // TSC now lives on TestCaseEntity (Phase A migration) — RunHistory.TSC is read-only snapshot

            return result;
        }

        /// <summary>
        /// POST /TestCase/SetLlmFallbackEligible?caseId=...
        /// Body: {"eligible": true}
        /// Spec Task 7.6 — UI toggles case-level LLM fallback flag (syncs per-step flags in IntentHints JSON).
        /// </summary>
        [HttpPost]
        public async Task<TData<int>> SetLlmFallbackEligible(long caseId, [FromBody] SetLlmFallbackEligibleRequest body)
        {
            if (body == null)
            {
                return new TData<int> { Tag = 0, Message = "Request body is required" };
            }
            return await _intentHintBLL.SetLlmFallbackEligibleAsync(caseId, body.Eligible);
        }

        /// <summary>
        /// GET /TestCase/GetTestCaseByHarnessTime?projectId=...&amp;order=desc
        /// Spec Task 7.6 — list cases ordered by IntentHintObtainedAt (most recently harnessed first).
        /// </summary>
        [HttpGet]
        public async Task<TData<List<TestCaseEntity>>> GetTestCaseByHarnessTime(long? projectId, string order = "desc")
        {
            return await _intentHintBLL.GetCasesByHarnessTimeAsync(projectId, order);
        }

        /// <summary>
        /// GET /TestCase/GetTestCaseByLlmEligible?projectId=...&amp;eligible=true
        /// Spec Task 7.6 — list cases filtered by LlmFallbackEligible flag.
        /// </summary>
        [HttpGet]
        public async Task<TData<List<TestCaseEntity>>> GetTestCaseByLlmEligible(long? projectId, bool eligible = false)
        {
            return await _intentHintBLL.GetCasesByLlmEligibleAsync(projectId, eligible);
        }

        #endregion

        #region P6.1: Admin Reset-Running Endpoint (autojob-and-queue-redesign/spec.md v1.1.2)

        /// <summary>
        /// POST /TestCase/ResetRunning?testCaseId=X&suiteId=Y&environmentId=Z
        /// Force-reset a stuck Running RunHistory row to NoStart.
        ///
        /// This is the SINGLE authorized entry point that may set
        /// EnqueueTestCaseRequest.ResetActiveRun=true. Requires operator
        /// role (IsSystem == 1). Non-operator gets 403.
        ///
        /// Rate limited: 1 reset per testCaseId per 60 seconds.
        /// Audit logged with caller identity + source IP.
        /// </summary>
        [HttpPost]
        public async Task<TData<string>> ResetRunning(long testCaseId, long suiteId = 0, long environmentId = 0)
        {
            if (testCaseId <= 0)
                return new TData<string> { Tag = 0, Message = "testCaseId is required" };

            // Authorization: extract token, resolve operator, check IsSystem
            var token = HttpContext.Request.Headers["Authorization"].ToString();
            if (!string.IsNullOrEmpty(token) && token.StartsWith("Bearer ", StringComparison.OrdinalIgnoreCase))
                token = token.Substring(7).Trim();

            if (string.IsNullOrEmpty(token))
                return new TData<string> { Tag = 0, Message = "Authentication required" };

            OperatorInfo operatorUser = null;
            try
            {
                operatorUser = await Operator.Instance.Current(token);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[ResetRunning] token resolve failed: {ex.Message}");
                return new TData<string> { Tag = 0, Message = "Invalid token" };
            }

            if (operatorUser == null || operatorUser.IsSystem != 1)
            {
                LogHelper.Warn($"[ResetRunning] TestCaseId={testCaseId} rejected: caller is not admin");
                return new TData<string> { Tag = 0, Message = "Forbidden: operator role required" };
            }

            // Extract remote IP for audit
            var remoteIp = HttpContext.Connection.RemoteIpAddress?.ToString()
                          ?? HttpContext.Request.Headers["X-Forwarded-For"].ToString();

            // Delegate to TestCaseResetRunningService (the only place ResetActiveRun=true is set)
            var resetService = new TestCaseResetRunningService(_enqueueService);
            var result = await resetService.ResetRunningAsync(
                testCaseId, suiteId, environmentId,
                operatorUser.UserName, operatorUser.UserId, remoteIp);

            return new TData<string>
            {
                Tag = result.Tag,
                Message = result.Message,
                Data = result.RunHistoryId
            };
        }

        /// <summary>
        /// POST /TestCase/CleanupStaleAndReenqueueAll
        /// Batch cleanup of stale records + re-enqueue for a project.
        ///
        /// Solves the "stale records accumulation" problem: force-resets ALL
        /// stuck Running/NoStart RunHistory rows for a project, clears ghost
        /// TestCaseCurrentRunning records, and re-enqueues every case to
        /// NoStart for a clean execution slate.
        ///
        /// Requires operator role (IsSystem == 1). Audit logged with caller
        /// identity + source IP.
        /// </summary>
        /// <param name="input">ProjectId (required), EnvironmentId (required),
        /// SuiteId (optional)</param>
        /// <returns>BatchEnqueueResult with TotalEnqueued / TotalFailed</returns>
        [HttpPost]
        public async Task<TData<BatchEnqueueResult>> CleanupStaleAndReenqueueAll(CleanupStaleAndReenqueueInput input)
        {
            if (string.IsNullOrEmpty(input?.ProjectId))
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "ProjectId is required" };

            long projectIdLong = input.ProjectId.ParseToLong();
            long envIdLong = input.EnvironmentId.ParseToLong();
            long suiteIdLong = input.SuiteId.ParseToLong();

            if (projectIdLong <= 0)
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "ProjectId is required and must be > 0" };
            if (envIdLong <= 0)
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "EnvironmentId is required and must be > 0" };

            // Authorization: extract token, resolve operator, check IsSystem
            var token = HttpContext.Request.Headers["Authorization"].ToString();
            if (!string.IsNullOrEmpty(token) && token.StartsWith("Bearer ", StringComparison.OrdinalIgnoreCase))
                token = token.Substring(7).Trim();

            if (string.IsNullOrEmpty(token))
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "Authentication required" };

            OperatorInfo operatorUser = null;
            try
            {
                operatorUser = await Operator.Instance.Current(token);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[CleanupStaleAndReenqueueAll] token resolve failed: {ex.Message}");
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "Invalid token" };
            }

            if (operatorUser == null || operatorUser.IsSystem != 1)
            {
                LogHelper.Warn($"[CleanupStaleAndReenqueueAll] projectId={projectIdLong} rejected: caller is not admin");
                return new TData<BatchEnqueueResult> { Tag = 0, Message = "Forbidden: operator role required" };
            }

            // Extract remote IP for audit
            var remoteIp = HttpContext.Connection.RemoteIpAddress?.ToString()
                          ?? HttpContext.Request.Headers["X-Forwarded-For"].ToString();

            // Delegate to TestCaseResetRunningService batch method
            var resetService = new TestCaseResetRunningService(_enqueueService);
            var batchResult = await resetService.CleanupStaleAndReenqueueBatchAsync(
                projectIdLong, envIdLong, suiteIdLong,
                operatorUser.UserName, operatorUser.UserId, remoteIp);

            LogHelper.Info(
                $"[CleanupStaleAndReenqueueAll] projectId={projectIdLong} " +
                $"enqueued={batchResult.TotalEnqueued} failed={batchResult.TotalFailed} " +
                $"by operator={operatorUser.UserName}");

            return new TData<BatchEnqueueResult>
            {
                Tag = batchResult.TotalFailed > 0 && batchResult.TotalEnqueued == 0 ? 0 : 1,
                Message = batchResult.TotalFailed > 0
                    ? $"Cleaned + enqueued {batchResult.TotalEnqueued}, failed {batchResult.TotalFailed}"
                    : $"Cleaned stale records + enqueued {batchResult.TotalEnqueued} case(s) successfully",
                Data = batchResult
            };
        }

        #endregion
    }

    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
    /// Request body for POST /TestCase/UpdateIntentHints.
    /// </summary>
    public class UpdateIntentHintsRequest
    {
        /// <summary>Pre-serialized IntentHintEntry[] JSON. NULL allowed for clearing.</summary>
        public string IntentHints { get; set; }

        /// <summary>ISO 8601 timestamp (e.g., "2026-08-13T14:30:00Z"). If null, server uses UtcNow.</summary>
        public string ObtainedAtIso { get; set; }

        /// <summary>Provenance: harness_standardize / harness_resolver / manual_edit / recording.</summary>
        public string Source { get; set; }
    }

    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
    /// Request body for POST /TestCase/SetLlmFallbackEligible.
    /// </summary>
    public class SetLlmFallbackEligibleRequest
    {
        /// <summary>New case-level flag value.</summary>
        public bool Eligible { get; set; }
    }

    /// <summary>
    /// Spec Task 1.2 — Request body for POST /TestCase/UpdateTestStepComplete.
    /// </summary>
    public class UpdateTestStepCompleteRequest
    {
        /// <summary>Pre-serialized TestStepComplete JSON blob (may be Base64-encoded).</summary>
        public string TestStepCompleteJson { get; set; }
    }

    public class SetAutoStepLockInput
    {
        public long TestCaseId { get; set; }
        public bool AutoStepLock { get; set; }
    }

    public class UnlockStepInput
    {
        public long TestCaseId { get; set; }
        public int StepNo { get; set; }
    }

    public class WriteBackInput
    {
        public long TestCaseId { get; set; }
    }

    public class ExecuteTestCaseDirectInput
    {
        public long TestCaseId { get; set; }
        public long EnvironmentId { get; set; }
        public long SuiteId { get; set; }

        /// <summary>
        /// 运行模式:
        ///   "standard" = Run Standard (已标准化步骤直接执行，不调 Dify 标准化)
        ///   "start"    = Run Start (先调 Dify StandardTestCase 标准化，再执行)
        ///   "lock"     = Run Lock (从 DB 取锁定脚本直接执行，不调 Dify 标准化)
        ///   默认 "standard"
        /// </summary>
        public string RunMode { get; set; } = "standard";
    }
}