using Microsoft.AspNetCore.Mvc;
using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Model.Result.AIMCPPlaywright.TestGroup;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 测试组接口
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class TestGroupController : ControllerBase
    {
        private TestGroupBLL testGroupBLL = new TestGroupBLL();
        private TestGroupCaseMappingBLL testGroupCaseMappingBLL = new TestGroupCaseMappingBLL();
        private TestCaseRunHistoryEntityBLL testCaseRunHistoryBLL = new TestCaseRunHistoryEntityBLL();
        private TestGroupRunHistoryBLL testGroupRunHistoryBLL = new TestGroupRunHistoryBLL();
        private TestCaseVariableBLL testCaseVariableBLL = new TestCaseVariableBLL();

        /// <summary>
        /// 获取所有测试组（不分页）
        /// </summary>
        /// <param name="projectId">项目ID（可选）</param>
        /// <param name="status">状态（可选）</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<TestGroupEntity>>> GetAllGroupList(string projectId, string status)
        {
            TestGroupListParam param = new TestGroupListParam();
            if (!string.IsNullOrEmpty(projectId))
            {
                param.ProjectId = projectId;
            }
            return await testGroupBLL.GetList(param);
        }

        /// <summary>
        /// 获取测试组详情
        /// </summary>
        /// <param name="id"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<TestGroupEntity>> GetEntity(long id)
        {
            return await testGroupBLL.GetEntity(id);
        }

        /// <summary>
        /// 创建或更新测试组
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdateGroup(TestGroupEntity entity)
        {
            if (entity.ProjectId == 0)
            {
                return new TData<string> { Tag = 0, Message = "ProjectId不能为空" };
            }

            if (string.IsNullOrEmpty(entity.Groupname))
            {
                return new TData<string> { Tag = 0, Message = "Groupname不能为空" };
            }

            long? excludeId = entity.Id != 0 ? entity.Id : null;
            bool exists = await testGroupBLL.ExistByName(entity.ProjectId, entity.Groupname, excludeId);
            if (exists)
            {
                return new TData<string> { Tag = 0, Message = "该ProjectId下已存在相同名称的测试组" };
            }

            if (!string.IsNullOrEmpty(entity.Id.ToString()) && entity.Id != 0)
            {
                var exist = await testGroupBLL.GetEntity(entity.Id.ParseToLong());
                if (exist != null && exist.Data != null)
                {
                    exist.Data.Groupname = entity.Groupname;
                    exist.Data.GroupDesc = entity.GroupDesc;
                    exist.Data.Status = entity.Status;
                    exist.Data.EnvironmentId = entity.EnvironmentId;
                    return await testGroupBLL.SaveForm(exist.Data);
                }
            }
            entity.ProjectId = entity.ProjectId;
            entity.EnvironmentId = entity.EnvironmentId;
            entity.Groupname = entity.Groupname;
            entity.GroupDesc = entity.GroupDesc;
            entity.Status = entity.Status;
            var result = await testGroupBLL.SaveForm(entity);
            return result;
        }

        /// <summary>
        /// 删除测试组（同时删除关联的用例映射）
        /// </summary>
        /// <param name="id"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteTestGroup(long id)
        {
            await testGroupCaseMappingBLL.DeleteByTestGroupId(id);
            return await testGroupBLL.DeleteForm(id.ToString());
        }

        /// <summary>
        /// 获取测试组用例映射列表
        /// </summary>
        /// <param name="testGroupId">测试组ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<TestGroupCaseMappingModel>>> GetCaseMappingList(long testGroupId)
        {
            TestGroupCaseMappingListParam param = new TestGroupCaseMappingListParam();
            param.TestGroupId = testGroupId;
            var result = await testGroupCaseMappingBLL.GetList(param);

            var modelList = result.Data.Select(x => new TestGroupCaseMappingModel
            {
                Id = x.Id.ToString(),
                TestGroupId = x.TestGroupId.ToString(),
                TestcaseId = x.TestcaseId.ToString(),
                SortOrder = x.SortOrder,
                Status = x.Status.ToString(),
            }).ToList();

            return new TData<List<TestGroupCaseMappingModel>> { Data = modelList, Tag = result.Tag };
        }

        /// <summary>
        /// 创建或更新测试组用例映射
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdateCaseMapping(TestGroupCaseMappingEntity entity)
        {
            if (entity.Id != 0 && !string.IsNullOrEmpty(entity.Id.ToString()))
            {
                var exist = await testGroupCaseMappingBLL.GetEntity(entity.Id.ParseToLong());
                if (exist != null && exist.Data != null)
                {
                    exist.Data.SortOrder = entity.SortOrder;
                    exist.Data.Status = entity.Status;
                    return await testGroupCaseMappingBLL.SaveForm(exist.Data);
                }
            }
            else
            {
                // 校验：同一个组中不能重复添加相同的caseId
                TestGroupCaseMappingListParam param = new TestGroupCaseMappingListParam();
                param.TestGroupId = entity.TestGroupId;
                param.TestcaseId = entity.TestcaseId;
                var existingMappings = await testGroupCaseMappingBLL.GetList(param);
                if (existingMappings.Data != null && existingMappings.Data.Any())
                {
                    return new TData<string> { Tag = 0, Message = "该测试组中已存在相同的用例映射" };
                }
            }
            var result = await testGroupCaseMappingBLL.SaveForm(entity);
            return result;
        }

        /// <summary>
        /// 批量创建测试组用例映射
        /// </summary>
        /// <param name="mappings">用例映射列表</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> BatchCreateCaseMapping(List<TestGroupCaseMappingEntity> mappings)
        {
            if (mappings == null || mappings.Count == 0)
            {
                return new TData { Tag = 0, Message = "映射数据不能为空" };
            }

            long? testGroupId = mappings.FirstOrDefault()?.TestGroupId;
            if (!testGroupId.HasValue)
            {
                return new TData { Tag = 0, Message = "TestGroupId不能为空" };
            }

            foreach (var mapping in mappings)
            {
                await testGroupCaseMappingBLL.SaveForm(mapping);
            }

            return new TData { Tag = 1, Message = "批量创建成功" };
        }

        /// <summary>
        /// 删除测试组用例映射
        /// </summary>
        /// <param name="ids">映射ID，多个用逗号分隔</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteCaseMapping(string ids)
        {
            return await testGroupCaseMappingBLL.DeleteForm(ids);
        }

        /// <summary>
        /// 根据caseId和EnvironmentId查询TestCaseRunHistoryEntity，返回TestStepComplete中parameter不为空的步骤
        /// </summary>
        /// <param name="caseId">用例ID</param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<TestCaseSteps>>> GetTestStepsWithParameter(long caseId, long environmentId)
        {
            if (caseId == 0)
            {
                return new TData<List<TestCaseSteps>> { Tag = 0, Message = "caseId不能为空" };
            }

            if (environmentId == 0)
            {
                return new TData<List<TestCaseSteps>> { Tag = 0, Message = "environmentId不能为空" };
            }

            var historyEntity = await testCaseRunHistoryBLL.GetEntity(caseId, environmentId);
            if (historyEntity == null || historyEntity.Data == null)
            {
                return new TData<List<TestCaseSteps>> { Tag = 1, Data = new List<TestCaseSteps>() };
            }

#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
            var testStepComplete = historyEntity.Data.TestStepComplete;
#pragma warning restore CS0618
            if (string.IsNullOrEmpty(testStepComplete))
            {
                return new TData<List<TestCaseSteps>> { Tag = 1, Data = new List<TestCaseSteps>() };
            }

            try
            {
                string decodedJson = SecurityHelper.Base64Decoded(testStepComplete);
                if (string.IsNullOrEmpty(decodedJson))
                {
                    return new TData<List<TestCaseSteps>> { Tag = 1, Data = new List<TestCaseSteps>() };
                }

                TestStepEntity testStepEntity = JsonConvert.DeserializeObject<TestStepEntity>(decodedJson);
                if (testStepEntity?.steps == null || !testStepEntity.steps.Any())
                {
                    return new TData<List<TestCaseSteps>> { Tag = 1, Data = new List<TestCaseSteps>() };
                }

                // Phase B: read from TestCaseVariable table, not TSC JSON.
                // TSC step.parameter / step.contractType are stripped in Phase B; the
                // authoritative source is TestCaseVariableEntity keyed by (TestCaseId, SuiteId, step_no).
                long variableTestCaseId = historyEntity.Data.TestCaseId;
                long variableSuiteId = historyEntity.Data.SuiteId;

                var variablesResult = await testCaseVariableBLL.GetByTestCaseId(variableTestCaseId, variableSuiteId);
                var variableMap = new Dictionary<int, TestCaseVariableEntity>();
                if (variablesResult?.Data != null)
                {
                    foreach (var variableEntity in variablesResult.Data)
                    {
                        if (!variableEntity.step_no.HasValue) continue;
                        if (!variableEntity.ContractType.HasValue || string.IsNullOrEmpty(variableEntity.UserVarName)) continue;
                        if (!variableMap.ContainsKey(variableEntity.step_no.Value))
                        {
                            variableMap[variableEntity.step_no.Value] = variableEntity;
                        }
                    }
                }

                var filteredSteps = new List<TestCaseSteps>();
                foreach (var step in testStepEntity.steps.OrderBy(s => s.step_no))
                {
                    if (variableMap.TryGetValue(step.step_no, out var variableEntity))
                    {
                        step.parameter = variableEntity.UserVarName;
                        step.contractType = variableEntity.ContractType;
                        filteredSteps.Add(step);
                    }
                    else if (!string.IsNullOrEmpty(step.parameter))
                    {
                        // Legacy TSC rows (pre-Phase B) may still carry inline parameter/contractType;
                        // preserve them so historical snapshots remain visible to the frontend.
                        filteredSteps.Add(step);
                    }
                }

                return new TData<List<TestCaseSteps>> { Tag = 1, Data = filteredSteps };
            }
            catch (System.Exception ex)
            {
                LogHelper.Error($"解析TestStepComplete失败: {ex.Message}");
                return new TData<List<TestCaseSteps>> { Tag = 0, Message = "解析步骤数据失败" };
            }
        }

        /// <summary>
        /// 批量添加case到TestCaseEntity表中，并根据casename自动创建一个组，把这一次批次的case都绑定到这个组里
        /// </summary>
        /// <param name="request">批量添加请求</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> BatchAddCasesAndCreateGroup(BatchAddCasesRequest request)
        {
            if (request == null || request.Cases == null || !request.Cases.Any())
            {
                return new TData<string> { Tag = 0, Message = "用例数据不能为空" };
            }

            if (request.Cases.Any(c => string.IsNullOrEmpty(c.TestName)))
            {
                return new TData<string> { Tag = 0, Message = "所有用例的TestName不能为空" };
            }

            try
            {
                // 1. 批量保存TestCaseEntity
                TestCaseBLL testCaseBLL = new TestCaseBLL();

                // 获取当前最大的 TestId
                int maxTestId = 0;
                var allCases = await testCaseBLL.GetList(new TestCaseListParam());
                if (allCases.Data != null && allCases.Data.Any())
                {
                    maxTestId = allCases.Data
                        .Where(c => !string.IsNullOrEmpty(c.TestId) && c.TestId.StartsWith("tc-"))
                        .Select(c => c.TestId.Substring(3))
                        .Where(s => int.TryParse(s, out _))
                        .Select(s => int.Parse(s))
                        .DefaultIfEmpty(0)
                        .Max();
                }

                // 为每个用例设置 TestId、IsAutomation 和 NewCreate
                int currentTestId = maxTestId + 1;
                foreach (var testCase in request.Cases)
                {
                    // 设置自增长的 TestId
                    testCase.TestId = $"tc-{currentTestId.ToString("000")}";
                    currentTestId++;

                    // 设置默认值
                    testCase.IsAutomation = 1;
                    testCase.NewCreate = 1;
                }

                var saveResult = await testCaseBLL.SaveForm(request.Cases);
                if (saveResult.Tag != 1)
                {
                    return new TData<string> { Tag = 0, Message = "保存用例失败" };
                }

                // 2. 提取组名（使用第一个用例的TestName作为基础）
                string firstCaseName = request.Cases.First().TestName;
                // string groupName = $"批量导入_{firstCaseName}_{DateTime.Now.ToString("yyyyMMddHHmmss")}";

                // 3. 创建TestGroupEntity
                TestGroupEntity testGroupEntity = new TestGroupEntity
                {
                    ProjectId = request.Cases.First().ProjectId, // 使用第一个用例的ProjectId
                    EnvironmentId = request.EnvironmentId ?? 0,
                    Groupname = firstCaseName,
                    GroupDesc = 0,
                    Status = 1 // 默认为启用状态
                };

                var groupResult = await testGroupBLL.SaveForm(testGroupEntity);
                if (groupResult.Tag != 1 || string.IsNullOrEmpty(groupResult.Data))
                {
                    return new TData<string> { Tag = 0, Message = "创建测试组失败" };
                }

                long testGroupId = groupResult.Data.ParseToLong();

                // 4. 批量创建TestGroupCaseMappingEntity
                List<TestGroupCaseMappingEntity> mappings = new List<TestGroupCaseMappingEntity>();
                int sortOrder = 1;
                foreach (var testCase in request.Cases)
                {
                    if (testCase.Id.HasValue)
                    {
                        TestGroupCaseMappingEntity mapping = new TestGroupCaseMappingEntity
                        {
                            TestGroupId = testGroupId,
                            TestcaseId = testCase.Id.Value,
                            SortOrder = sortOrder++,
                            Status = 1 // 默认为启用状态
                        };
                        mappings.Add(mapping);
                    }
                }

                if (mappings.Any())
                {
                    foreach (var mapping in mappings)
                    {
                        await testGroupCaseMappingBLL.SaveForm(mapping);
                    }
                }

                // 如果提供了 SuiteId，将新创建的用例绑定到该套件
                if (request.SuiteId.HasValue && request.SuiteId > 0)
                {
                    SuiteBLL suiteBLL = new SuiteBLL();
                    var suiteEntity = await suiteBLL.GetEntity(request.SuiteId.Value);
                    if (suiteEntity != null && suiteEntity.Data != null)
                    {
                        // 收集新创建的用例ID
                        List<string> newCaseIds = new List<string>();
                        foreach (var testCase in request.Cases)
                        {
                            if (testCase.Id.HasValue)
                            {
                                newCaseIds.Add(testCase.Id.Value.ToString());
                            }
                        }

                        // 更新套件的 TestCaseIds 字段
                        if (newCaseIds.Any())
                        {
                            string existingIds = suiteEntity.Data.TestCaseIds;
                            List<string> allCaseIds = new List<string>();

                            if (!string.IsNullOrEmpty(existingIds))
                            {
                                allCaseIds.AddRange(existingIds.Split(',').Where(id => !string.IsNullOrEmpty(id)));
                            }

                            // 添加新的用例ID，去重
                            allCaseIds.AddRange(newCaseIds);
                            allCaseIds = allCaseIds.Distinct().ToList();

                            suiteEntity.Data.TestCaseIds = string.Join(",", allCaseIds);
                            await suiteBLL.SaveForm(suiteEntity.Data);
                        }
                    }
                }

                return new TData<string> { Tag = 1, Data = testGroupId.ToString(), Message = $"成功批量添加{request.Cases.Count}个用例并创建测试组" };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"批量添加用例并创建组失败: {ex.Message}");
                return new TData<string> { Tag = 0, Message = "操作失败，请稍后重试" };
            }
        }

        /// <summary>
        /// 获取测试组用例列表（与GetSuiteTestCasePageList接口保持一致）
        /// </summary>
        /// <param name="input">查询参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TestGroupTestCaseResult> GetGroupTestCasePageList(TestCaseListParam input)
        {
            TestCaseBLL testCaseBLL = new TestCaseBLL();

            // 处理 TestCaseIds 入参，如果是逗号分隔的字符串，转换为 List<string>
            if (input != null && input.TestCaseIds != null && input.TestCaseIds.Count == 1)
            {
                string testCaseIdsStr = input.TestCaseIds[0];
                if (!string.IsNullOrEmpty(testCaseIdsStr) && testCaseIdsStr.Contains(","))
                {
                    input.TestCaseIds = testCaseIdsStr.Split(",").ToList();
                }
            }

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

        /// <summary>
        /// 创建或更新测试组运行历史
        /// </summary>
        /// <param name="testGroupId">测试组ID</param>
        /// <param name="totalCaseCount">用例总数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateTestGroupRunHistory(string testGroupId, string totalCaseCount)
        {
            if (string.IsNullOrEmpty(testGroupId))
            {
                return new TData<string> { Tag = 0, Message = "TestGroupId不能为空" };
            }

            if (string.IsNullOrEmpty(totalCaseCount))
            {
                return new TData<string> { Tag = 0, Message = "TotalCaseCount不能为空" };
            }

            int count = totalCaseCount.ParseToInt();
            if (count <= 0)
            {
                return new TData<string> { Tag = 0, Message = "TotalCaseCount必须大于0" };
            }

            var testGroupEntity = await testGroupBLL.GetEntity(testGroupId.ParseToLong());
            if (testGroupEntity == null || testGroupEntity.Data == null)
            {
                return new TData<string> { Tag = 0, Message = "测试组不存在" };
            }

            try
            {
                // 查询是否已存在该测试组的运行历史
                TestGroupRunHistoryBLL testGroupRunHistoryBLL = new TestGroupRunHistoryBLL();
                TestGroupRunHistoryListParam param = new TestGroupRunHistoryListParam
                {
                    TestGroupId = testGroupId.ParseToLong()
                };
                var existingHistory = await testGroupRunHistoryBLL.GetList(param);

                TestGroupRunHistoryEntity runHistoryEntity;
                if (existingHistory.Data != null && existingHistory.Data.Any())
                {
                    // 如果存在，更新第一条记录
                    runHistoryEntity = existingHistory.Data.First();
                    runHistoryEntity.RunStatus = (TestCaseRunStatus)0; // 重置为0
                    runHistoryEntity.RunResult = (TestCaseRunResult)0; // 重置为0
                }
                else
                {
                    // 如果不存在，创建新记录
                    runHistoryEntity = new TestGroupRunHistoryEntity
                    {
                        TestGroupId = testGroupId.ParseToLong(),
                        ProjectId = testGroupEntity.Data.ProjectId,
                        EnvironmentId = testGroupEntity.Data.EnvironmentId,
                        RunGuid = Guid.NewGuid().ToString(),
                        RunStatus = (TestCaseRunStatus)0, // 设置为0
                        RunResult = (TestCaseRunResult)0, // 设置为0
                        TotalCaseCount = count,
                        CurrentSortOrder = 0,
                        ContinueOnFailure = 0
                    };
                }

                await testGroupRunHistoryBLL.SaveForm(runHistoryEntity);
                return new TData<string> { Tag = 1, Data = runHistoryEntity.Id.ToString(), Message = "操作测试组运行历史成功" };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"操作测试组运行历史失败: {ex.Message}");
                return new TData<string> { Tag = 0, Message = "操作失败，请稍后重试" };
            }
        }

        /// <summary>
        /// 根据用例ID查询绑定的测试组
        /// </summary>
        /// <param name="caseId">用例ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<TestGroupEntity>>> GetGroupsByCaseId(string caseId)
        {
            if (string.IsNullOrEmpty(caseId))
            {
                return new TData<List<TestGroupEntity>> { Tag = 0, Message = "caseId不能为空" };
            }

            if (!long.TryParse(caseId, out long testcaseId))
            {
                return new TData<List<TestGroupEntity>> { Tag = 0, Message = "caseId格式错误" };
            }

            try
            {
                // 查询该用例绑定的所有测试组映射
                TestGroupCaseMappingBLL testGroupCaseMappingBLL = new TestGroupCaseMappingBLL();
                TestGroupCaseMappingListParam mappingParam = new TestGroupCaseMappingListParam
                {
                    TestcaseId = testcaseId
                };
                var mappingResult = await testGroupCaseMappingBLL.GetList(mappingParam);

                if (mappingResult.Data == null || !mappingResult.Data.Any())
                {
                    return new TData<List<TestGroupEntity>> { Tag = 1, Data = new List<TestGroupEntity>(), Message = "该用例未绑定任何测试组" };
                }

                // 收集测试组ID
                var groupIds = mappingResult.Data.Select(x => x.TestGroupId).Distinct().ToList();

                // 查询测试组详细信息
                List<TestGroupEntity> groups = new List<TestGroupEntity>();
                foreach (var groupId in groupIds)
                {
                    var groupResult = await testGroupBLL.GetEntity(groupId);
                    if (groupResult.Data != null)
                    {
                        groups.Add(groupResult.Data);
                    }
                }

                return new TData<List<TestGroupEntity>> { Tag = 1, Data = groups, Message = "查询成功" };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"查询用例绑定的测试组失败: {ex.Message}");
                return new TData<List<TestGroupEntity>> { Tag = 0, Message = "操作失败，请稍后重试" };
            }
        }
    }
}
