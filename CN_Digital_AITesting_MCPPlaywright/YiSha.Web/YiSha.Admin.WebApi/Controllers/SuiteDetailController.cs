using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Model;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai;
using System.Linq;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Text;
using YiSha.Util;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;
using System.Threading;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Model.APIInput.BatchRun;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 套件详情接口
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class SuiteDetailController : ControllerBase
    {
        private readonly SuiteDetailBLL _suiteDetailBLL = new SuiteDetailBLL();
        private readonly TestCaseBLL _testCaseBLL = new TestCaseBLL();

        /// <summary>
        /// 第三步：批量下载套件中锁定状态的测试用例脚本
        /// </summary>
        /// <param name="module">模块名称</param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="projectId">项目ID</param>
        /// <returns>压缩包路径</returns>
        [HttpGet]
        public async Task<TData<string>> BatchDownloadLockedTestCaseScripts(string module, string environmentId, string projectId)
        {
            var result = new TData<string>();
            try
            {
                // 1. 验证模块名称
                if (string.IsNullOrEmpty(module))
                {
                    result.Tag = 0;
                    result.Message = "模块名称不能为空";
                    return result;
                }

                // 2. 根据模块名称获取测试用例
                var testCaseBLL = new TestCaseBLL();
                var testCaseRunHistoryBLL = new TestCaseRunHistoryEntityBLL();
                var lockedTestCases = new List<TestCaseEntity>();

                // 获取所有测试用例
                var testCaseList = await testCaseBLL.GetList(new TestCaseListParam());
                if (testCaseList != null && testCaseList.Data != null && testCaseList.Data.Any())
                {
                    // 筛选属于指定模块的测试用例
                    var filteredTestCases = testCaseList.Data.Where(tc => (tc.Module ?? "未分类") == module).ToList();

                    if (!filteredTestCases.Any())
                    {
                        result.Tag = 0;
                        result.Message = "该模块中没有测试用例";
                        return result;
                    }

                    // 筛选锁定状态的测试用例
                    foreach (var testCase in filteredTestCases)
                    {
                        // 检查测试用例是否处于锁定状态
                        var testCaseRunHistory = await testCaseRunHistoryBLL.GetEntity(testCase.Id.Value, environmentId.ParseToLong());
                        if (testCaseRunHistory != null && testCaseRunHistory.Data != null && testCaseRunHistory.Data.IsLockQuery)
                        {
                            lockedTestCases.Add(testCase);
                        }
                    }
                }

                if (!lockedTestCases.Any())
                {
                    result.Tag = 0;
                    result.Message = "所有套件中没有锁定状态的测试用例";
                    return result;
                }

                // 5. 创建临时目录用于存放所有脚本文件夹
                string baseDir = "Resource" + Path.DirectorySeparatorChar + "BatchTestCaseScripts" + Path.DirectorySeparatorChar + DateTime.Now.ToString("yyyy-MM-dd").Replace('-', Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar + DateTime.Now.ToString("HHmmssffff") + Path.DirectorySeparatorChar;
                string absoluteBaseDir = Path.Combine(GlobalContext.HostingEnvironment.ContentRootPath, baseDir);
                if (!Directory.Exists(absoluteBaseDir))
                {
                    Directory.CreateDirectory(absoluteBaseDir);
                }

                // 6. 为每个锁定的测试用例生成脚本
                foreach (var testCase in lockedTestCases)
                {
                    try
                    {
                        // 获取测试用例的运行历史
                        var testCaseEntity = await testCaseRunHistoryBLL.GetEntity(testCase.Id.Value, environmentId.ParseToLong());
                        if (testCaseEntity == null || testCaseEntity.Data == null)
                        {
                            continue;
                        }

                        // 获取测试用例的查询结果
                        var testCaseRunResultBLL = new TestCaseRunResultBLL();
                        var testCaseQueryList = await testCaseRunResultBLL.GetList(new TestCaseRunResultListParam
                        {
                            RunGuid = testCaseEntity.Data.RunGuid,
                            EnvironmentId = environmentId.ParseToLong()
                        });

                        if (testCaseQueryList == null || !testCaseQueryList.Data.Any())
                        {
                            continue;
                        }

                        var caseQueryList = testCaseQueryList.Data.Select(x => (BaseTestCaseRunResultEntity)x).OrderBy(x => x.BaseCreateTime).ToList();
                        StringBuilder pythonScript = new StringBuilder();
                        string indent = "    ";

                        foreach (var query in caseQueryList)
                        {
                            if (query.TestSteps.ToLower().StartsWith("end")
                                || query.TestSteps.ToLower().StartsWith("start")
                                || query.TestSteps.ToLower().StartsWith("workflow"))
                            {
                                continue;
                            }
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

                        // 创建以TestId命名的文件夹
                        string testId = testCase.TestId ?? "unknown";
                        string caseDir = Path.Combine(absoluteBaseDir, testId);
                        if (!Directory.Exists(caseDir))
                        {
                            Directory.CreateDirectory(caseDir);
                        }

                        // 复制脚本模板到目标文件夹
                        string queryTemplatePath = Path.Combine(GlobalContext.HostingEnvironment.ContentRootPath, "StaticFile" + Path.DirectorySeparatorChar + "RunScriptForLocal");
                        Process.Start("xcopy", $@"""{queryTemplatePath}"" ""{caseDir}"" /E /I /H /Y");

                        // 等待文件复制完成
                        string runBatScriptPath = Path.Combine(caseDir, "Run.bat");
                        int retryCount = 0;
                        while (!FileHelper.FileExist(runBatScriptPath))
                        {
                            retryCount++;
                            Thread.Sleep(1000);
                            if (retryCount > 3)
                            {
                                continue;
                            }
                        }

                        // 替换测试脚本模板中的参数
                        string runPlaywrightFileName = "RunPlaywright.py";
                        var runPlayWrightFilePath = Path.Combine(caseDir, runPlaywrightFileName);
                        if (FileHelper.FileExist(runPlayWrightFilePath))
                        {
                            var runPlayWrightFileContent = FileHelper.ReadFile(runPlayWrightFilePath);
                            runPlayWrightFileContent = PythonScriptFormat(runPlayWrightFileContent, pythonScript.ToString());
                            FileHelper.WriteFile(runPlayWrightFilePath, runPlayWrightFileContent);
                        }
                    }
                    catch (Exception ex)
                    {
                        // 单个用例处理失败不影响其他用例
                        LogHelper.Error($"处理测试用例 {testCase.TestId} 时出错: {ex.Message}");
                        continue;
                    }
                }

                // 7. 创建压缩包
                var zipFilePath = absoluteBaseDir.TrimEnd(Path.DirectorySeparatorChar) + ".zip";
                ZipFile.CreateFromDirectory(absoluteBaseDir, zipFilePath);

                // 8. 返回压缩包路径
                var relativeZipPath = zipFilePath.Replace(GlobalContext.HostingEnvironment.ContentRootPath, "");
                result.Tag = 1;
                result.Data = relativeZipPath;
                result.Message = "批量下载成功";
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "批量下载失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// Python脚本格式化
        /// </summary>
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
        ///第三步:根据BatchRunId获取锁定状态的测试用例数据列表
        /// </summary>
        /// <param name="batchRunId">批次运行ID</param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="status">筛选状态：1=pass, 2=fail, 3=Request resolution不为空</param>
        /// <param name="tester">测试员</param>
        /// <param name="module">模块</param>
        /// <returns>锁定状态的测试用例数据列表</returns>
        [HttpGet]
        public async Task<TData<List<LockedTestCaseModel>>> GetLockedTestCasesByBatchRunId(long batchRunId, string environmentId, int? status = null, string tester = null, string module = null)
        {
            var result = new TData<List<LockedTestCaseModel>>();
            try
            {
                // 参数验证
                if (batchRunId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "批量运行ID必须大于0";
                    result.Data = new List<LockedTestCaseModel>();
                    return result;
                }
                
                if (string.IsNullOrEmpty(environmentId) || !long.TryParse(environmentId, out _))
                {
                    result.Tag = 0;
                    result.Message = "环境ID不能为空且必须为有效数字";
                    result.Data = new List<LockedTestCaseModel>();
                    return result;
                }
                
                if (status.HasValue && (status.Value < 1 || status.Value > 3))
                {
                    result.Tag = 0;
                    result.Message = "状态参数必须为1-3之间的值";
                    result.Data = new List<LockedTestCaseModel>();
                    return result;
                }
                
                // 调用Service层方法获取锁定状态的测试用例
                var suiteDetailService = new SuiteDetailService();
                var lockedTestCasesFromService = await suiteDetailService.GetLockedTestCasesByBatchRunId(batchRunId, environmentId, status, tester, module);

                if (!lockedTestCasesFromService.Any())
                {
                    result.Tag = 0;
                    result.Message = "没有找到锁定状态的测试用例";
                    result.Data = new List<LockedTestCaseModel>();
                    return result;
                }

                // 构建返回模型
                var lockedTestCases = new List<LockedTestCaseModel>();

                // 批量获取测试用例基本信息
                var testCaseIds = lockedTestCasesFromService.Select(rh => rh.TestCaseId).ToList();
                var testCaseService = new TestCaseService();
                var testCases = await testCaseService.GetList(new TestCaseListParam { TestCaseIds = testCaseIds.Select(id => id.ToString()).ToList() });
                var testCaseDict = testCases.ToDictionary(tc => tc.Id.ParseToLong(), tc => tc);

                foreach (var testCaseRunHistory in lockedTestCasesFromService)
                {
                    // 获取测试用例基本信息
                    if (!testCaseDict.TryGetValue(testCaseRunHistory.TestCaseId, out var testCase))
                    {
                        continue;
                    }

                    // 构建锁定测试用例模型
                    var lockedTestCase = new LockedTestCaseModel
                    {
                        TestCaseId = testCase.Id.Value,
                        TestId = testCase.TestId,
                        TestName = testCase.TestName,
                        Module = testCase.Module,
                        Priority = testCase.Priority,
                        RunResult = testCaseRunHistory.RunResult.ParseToInt(),
                        RunStatus = testCaseRunHistory.RunStatus.ParseToInt(),
                        IsLockQuery = testCaseRunHistory.IsLockQuery,
                        EnvironmentId = environmentId,
                        IsAutomation = testCase.IsAutomation,
                        Requestresolution = testCase.Requestresolution,
                    };

                    lockedTestCases.Add(lockedTestCase);
                }
                if (!lockedTestCases.Any())
                {
                    result.Tag = 0;
                    result.Message = "没有找到锁定状态的测试用例";
                    result.Data = new List<LockedTestCaseModel>();
                    return result;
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
                result.Data = new List<LockedTestCaseModel>();
                LogHelper.Error(ex);
            }
            return result;
        }
        /// <summary>
        /// 第三步：页面左侧module统计
        /// </summary>
        /// <param name="inputBatchRun">查询参数：BatchRunId+EnvironmentId</param>
        /// <returns>模块执行状态统计列表</returns>
        [HttpPost]
        public async Task<TData<List<ModuleStatisticsModel>>> GetSuiteExecutionStatus(SuiteDetailsParam inputBatchRun)
        {
            var result = new TData<List<ModuleStatisticsModel>>();
            try
            {
                // 直接调用服务层方法获取模块执行状态统计
                var statisticsList = await _testCaseBLL.GetModuleExecutionStatusByBatchRunId(
                    inputBatchRun.BatchRunId ?? 0,
                    inputBatchRun.EnvironmentId.ParseToLong()
                );

                // 封装返回结果
                result.Data = statisticsList;
                result.Total = statisticsList.Count;
                result.Tag = 1;
                result.Message = "获取套件执行状态成功";
            }
            catch (Exception ex)
            {
                // 异常处理：保证返回结构完整，避免空指针
                result.Tag = 0;
                result.Message = $"获取套件执行状态失败：{ex.Message}";
                result.Data = new List<ModuleStatisticsModel>(); // 异常时返回空列表
                LogHelper.Error(ex);
            }
            return result;
        }
        /// <summary>
        /// 第四步：统计失败用例（RunResult=2）的problemsResult出现次数，返回TOP10
        /// </summary>
        /// <param name="inputBatchRun">查询参数：BatchRunId+EnvironmentId</param>
        /// <returns>problemsResult统计结果（TOP10）</returns>
        [HttpPost]
        public async Task<TData<List<ProblemsResultStatisticsModel>>> GetProblemsResultTopTenStatistics(SuiteDetailsParam inputBatchRun)
        {
            var result = new TData<List<ProblemsResultStatisticsModel>>();
            try
            {
                // 直接调用服务层方法获取失败用例ProblemCategory TOP10统计
                var statisticsList = await _testCaseBLL.GetProblemsResultTopTenStatistics(
                    inputBatchRun.BatchRunId ?? 0,
                    inputBatchRun.EnvironmentId.ParseToLong()
                );

                // 封装返回结果
                result.Data = statisticsList;
                result.Total = statisticsList.Count; // 实际统计的条数（最多10条）
                result.Tag = 1;
                result.Message = "失败用例ProblemCategory TOP10统计成功";
            }
            catch (Exception ex)
            {
                // 异常处理：保证返回结构完整，避免空指针
                result.Tag = 0;
                result.Message = $"失败用例ProblemCategory统计失败：{ex.Message}";
                result.Data = new List<ProblemsResultStatisticsModel>(); // 异常时返回空列表
                LogHelper.Error(ex);
            }

            return result;
        }
        /// <summary>
        /// 第四步：获取按测试员分组的测试用例统计数据
        /// </summary>
        /// <param name="inputBatchRun">查询参数：BatchRunId+EnvironmentId</param>
        /// <returns>按测试员分组的测试用例统计数据列表</returns>
        [HttpPost]
        public async Task<TData<List<TesterTestCaseStatisticsModel>>> GetTesterTestStatistics(SuiteDetailsParam inputBatchRun)
        {
            var result = new TData<List<TesterTestCaseStatisticsModel>>();
            try
            {
                // 1. 直接根据BatchRunId获取批次关联的模块和测试员信息
                List<BatchRunModuleModel> relationList = await _testCaseBLL.GetGetBatchRunSuitModelByRunBatchIds(inputBatchRun.BatchRunId ?? 0);
                if (relationList == null || !relationList.Any())
                {
                    result.Data = new List<TesterTestCaseStatisticsModel>();
                    result.Total = 0;
                    result.Tag = 1;
                    result.Message = "按测试员统计成功，无数据";
                    return result;
                }

                // 2. 提取所有模块
                var modules = relationList
                    .Select(r => r.Module)
                    .Where(m => !string.IsNullOrEmpty(m))
                    .Distinct()
                    .ToList();

                if (!modules.Any())
                {
                    result.Data = new List<TesterTestCaseStatisticsModel>();
                    result.Total = 0;
                    result.Tag = 1;
                    result.Message = "按测试员统计成功，无数据";
                    return result;
                }

                // 3. 根据模块获取测试用例及运行历史
                var testCaseDetailList = await _testCaseBLL.GetTestCaseWithRunHistoryByModules(
                    modules,
                    inputBatchRun.EnvironmentId.ParseToLong(),
                    "TestCaseId",
                    "desc"
                );

                // 4. 为测试用例详情赋值测试员信息
                var moduleToTesterDict = relationList
                    .Where(r => !string.IsNullOrEmpty(r.Module) && !string.IsNullOrEmpty(r.Tester))
                    .ToDictionary(r => r.Module, r => r.Tester, StringComparer.OrdinalIgnoreCase);

                foreach (var detail in testCaseDetailList)
                {
                    if (!string.IsNullOrEmpty(detail.Module) && moduleToTesterDict.TryGetValue(detail.Module, out var tester))
                    {
                        detail.Tester = tester;
                    }
                }

                // 5. 按Tester分组统计
                List<TesterTestCaseStatisticsModel> statisticsList = new List<TesterTestCaseStatisticsModel>();
                if (testCaseDetailList.Any())
                {
                    // 按Tester分组（处理null为空字符串，避免分组异常）
                    var groupedByTester = testCaseDetailList
                        .GroupBy(item => item.Tester ?? string.Empty);

                    foreach (var testerGroup in groupedByTester)
                    {
                        var testerItems = testerGroup.ToList();
                        int testerTotal = testerItems.Count; // 该测试员的总用例数
                        int passCount = testerItems.Count(item => item.RunResult == 1); // 通过数
                        int failCount = testerItems.Count(item => item.RunResult == 2); // 失败数

                        // 计算通过率（除零保护：总用例数为0时通过率0%）
                        double passRate = testerTotal == 0 ? 0 : (double)passCount / testerTotal * 100;

                        // 构建统计模型
                        statisticsList.Add(new TesterTestCaseStatisticsModel
                        {
                            Tester = testerGroup.Key,
                            PassCount = passCount,
                            FailCount = failCount,
                            PassRate = Math.Round(passRate, 1)
                        });
                    }
                }

                // 6. 封装返回结果
                result.Data = statisticsList;
                result.Total = statisticsList.Count; // 统计的测试员数量
                result.Tag = 1;
                result.Message = "按测试员统计成功";
            }
            catch (Exception ex)
            {
                // 异常处理：保证返回结构完整，避免空指针
                result.Tag = 0;
                result.Message = $"按测试员统计失败：{ex.Message}";
                result.Data = new List<TesterTestCaseStatisticsModel>(); // 异常时返回空列表
                LogHelper.Error(ex);
            }

            return result;
        }

        /// <summary>
        /// 第四步：获取按模块分组的测试用例统计数据
        /// </summary>
        /// <param name="inputBatchRun">查询参数：BatchRunId+EnvironmentId</param>
        /// <returns>按模块分组的测试用例统计数据列表</returns>
        [HttpPost]
        public async Task<TData<List<ModuleTestCaseStatisticsModel>>> GetModuleTestCaseStatistics(SuiteDetailsParam inputBatchRun)
        {
            var result = new TData<List<ModuleTestCaseStatisticsModel>>();
            try
            {
                var statisticsList = await _testCaseBLL.GetModuleTestCaseStatistics(
                    inputBatchRun.BatchRunId,
                    inputBatchRun.EnvironmentId.ParseToLong(),
                    inputBatchRun.ProjectId
                );

                result.Data = statisticsList;
                result.Total = statisticsList.Count;
                result.Tag = 1;
                result.Message = "获取模块测试用例统计数据成功";
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"获取模块测试用例统计数据失败：{ex.Message}";
                result.Data = new List<ModuleTestCaseStatisticsModel>();
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 根据ProblemCategory和batchId查询问题测试用例列表
        /// </summary>
        /// <param name="batchId">批次ID</param>
        /// <param name="problemCategory">问题类别</param>
        /// <param name="environmentId">环境ID</param>
        /// <returns>问题测试用例列表</returns>
        [HttpGet]
        public async Task<TData<List<ProblemTestCaseModel>>> GetProblemTestCasesByCategory(long batchId, string problemCategory, string environmentId)
        {
            var result = new TData<List<ProblemTestCaseModel>>();
            try
            {
                // 1. 根据BatchId获取批次关联的模块列表
                List<BatchRunModuleModel> relationList = await _testCaseBLL.GetGetBatchRunSuitModelByRunBatchIds(batchId);
                if (relationList == null || !relationList.Any())
                {
                    result.Data = new List<ProblemTestCaseModel>();
                    result.Total = 0;
                    result.Tag = 1;
                    result.Message = "没有找到批次关联的模块";
                    return result;
                }

                // 2. 提取所有模块
                var modules = relationList
                    .Select(r => r.Module)
                    .Where(m => !string.IsNullOrEmpty(m))
                    .Distinct()
                    .ToList();

                if (!modules.Any())
                {
                    result.Data = new List<ProblemTestCaseModel>();
                    result.Total = 0;
                    result.Tag = 1;
                    result.Message = "没有找到批次关联的模块";
                    return result;
                }

                // 3. 根据模块获取测试用例及运行历史
                var testCaseDetailList = await _testCaseBLL.GetTestCaseWithRunHistoryByModules(
                    modules,
                    environmentId.ParseToLong(),
                    "TestCaseId",
                    "desc"
                );

                // 4. 筛选符合问题类别的测试用例
                var problemTestCases = testCaseDetailList
                    .Where(item => item.ProblemCategory == problemCategory)
                    .ToList();

                if (!problemTestCases.Any())
                {
                    result.Data = new List<ProblemTestCaseModel>();
                    result.Total = 0;
                    result.Tag = 1;
                    result.Message = "没有找到该问题类别的测试用例";
                    return result;
                }

                // 5. 构建返回模型
                var problemTestCaseModels = new List<ProblemTestCaseModel>();
                foreach (var testCase in problemTestCases)
                {
                    var model = new ProblemTestCaseModel
                    {
                        TestCaseId = testCase.TestCaseId,
                        Category = testCase.ProblemCategory,
                        IssueSummary = testCase.ProblemsResult,
                        TestCaseName = testCase.TestCaseName,
                        Status = testCase.Status == 1 ? "Finished" : "In Progress",
                        RunResult = testCase.RunResult == 1 ? "Pass" : testCase.RunResult == 2 ? "Fail" : "Not Run",
                        Role = testCase.Role,
                        Runtime = testCase.RunTime,
                        AutomationManual = testCase.IsAutomation ? "Automation" : "Manual",
                        RequestResolution = testCase.Requestresolution
                    };
                    problemTestCaseModels.Add(model);
                }

                // 6. 封装返回结果
                result.Data = problemTestCaseModels;
                result.Total = problemTestCaseModels.Count;
                result.Tag = 1;
                result.Message = "获取问题测试用例列表成功";
            }
            catch (Exception ex)
            {
                // 异常处理：保证返回结构完整，避免空指针
                result.Tag = 0;
                result.Message = $"获取问题测试用例列表失败：{ex.Message}";
                result.Data = new List<ProblemTestCaseModel>(); // 异常时返回空列表
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 更新测试用例的Requestresolution字段
        /// </summary>
        /// <param name="input">更新请求</param>
        /// <returns>更新结果</returns>
        [HttpPost]
        public async Task<TData> UpdateTestCaseRequestResolution([FromBody] UpdateRequestResolutionInput input)
        {
            var result = new TData();
            try
            {
                // 输入验证
                if (input == null || string.IsNullOrWhiteSpace(input.CaseId))
                {
                    result.Tag = 0;
                    result.Message = "参数不能为空";
                    return result;
                }

                // 1. 根据CaseId获取测试用例
                var testCaseBLL = new TestCaseBLL();
                var testCaseEntity = await testCaseBLL.GetEntity(input.CaseId.ParseToLong());
                if (testCaseEntity?.Data == null)
                {
                    result.Tag = 0;
                    result.Message = "未找到指定的测试用例";
                    return result;
                }

                // 2. 更新Requestresolution字段
                testCaseEntity.Data.Requestresolution = input.Requestresolution;
                await testCaseBLL.SaveForm(testCaseEntity.Data);

                result.Tag = 1;
                result.Message = "更新成功";
            }
            catch (Exception ex)
            {
                // 异常处理：保证返回结构完整，避免空指针
                result.Tag = 0;
                result.Message = $"更新失败：{ex.Message}";
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 更新Requestresolution的输入模型
        /// </summary>
        public class UpdateRequestResolutionInput
        {
            /// <summary>
            /// 测试用例ID
            /// </summary>
            public string CaseId { get; set; }

            /// <summary>
            /// 请求解决内容
            /// </summary>
            public string Requestresolution { get; set; }
        }
    }
}