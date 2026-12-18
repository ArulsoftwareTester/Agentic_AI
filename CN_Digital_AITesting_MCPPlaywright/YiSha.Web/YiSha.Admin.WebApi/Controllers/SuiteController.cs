using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.Suite;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class SuiteController : ControllerBase
    {
        private readonly SuiteBLL _suiteBLL;
        private readonly TestCaseBLL _testCaseBLL;
        private readonly BreakingChangeAndTestCaseMappingBLL _breakingChangeAndTestCaseMappingBLL;
        private readonly TestCaseRunHistoryEntityBLL _testCaseRunHistoryEntityBLL;
        private readonly TestCaseVariableBLL _testCaseVariableBLL;
        private readonly ExecutionPlanService _executionPlanService;
        private readonly ParameterDependencyService _parameterDependencyService;
        private readonly VariableTraceBLL _variableTraceBLL;
        private readonly VariableDependencyGraphService _variableDependencyGraphService;

        public SuiteController(
            SuiteBLL suiteBLL,
            TestCaseBLL testCaseBLL,
            BreakingChangeAndTestCaseMappingBLL breakingChangeAndTestCaseMappingBLL,
            TestCaseRunHistoryEntityBLL testCaseRunHistoryEntityBLL,
            TestCaseVariableBLL testCaseVariableBLL,
            ExecutionPlanService executionPlanService,
            ParameterDependencyService parameterDependencyService,
            VariableTraceBLL variableTraceBLL,
            VariableDependencyGraphService variableDependencyGraphService)
        {
            _suiteBLL = suiteBLL;
            _testCaseBLL = testCaseBLL;
            _breakingChangeAndTestCaseMappingBLL = breakingChangeAndTestCaseMappingBLL;
            _testCaseRunHistoryEntityBLL = testCaseRunHistoryEntityBLL;
            _testCaseVariableBLL = testCaseVariableBLL;
            _executionPlanService = executionPlanService;
            _parameterDependencyService = parameterDependencyService;
            _variableTraceBLL = variableTraceBLL;
            _variableDependencyGraphService = variableDependencyGraphService;
        }
        /// <summary>
        /// （Suit页面）根据Id获取test case suite 中setting详情
        /// </summary>
        /// <param name="id"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<SuiteEntity>> Get(long id)
        {
            var result = await _suiteBLL.GetEntity(id);
            return result;
        }

        ///  <summary>
        /// （Suit页面）添加或修改test case suite 中setting内容
        /// </summary>  
        /// <param name="entity"></param>   
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdate(SuiteCreateOrUpdateInput entity)
        {
            // 验证必填字段Name
            if (string.IsNullOrEmpty(entity.Name?.Trim()))
            {
                return new TData<string> { Tag = 0, Message = "Suite name cannot be empty" };
            }

            // 更新操作：Id不为空时
            if (!string.IsNullOrEmpty(entity.Id))
            {
                var exist = await _suiteBLL.GetEntity(entity.Id.ParseToLong());
                if (exist?.Data == null)
                {
                    return new TData<string> { Tag = 0, Message = "Invalid suite ID" };
                }

                // 更新字段
                exist.Data.Name = entity.Name.Trim();

                // 确保ProjectId不为0，如果提供了新的ProjectId则更新，否则保持原值
                if (!string.IsNullOrEmpty(entity.ProjectId))
                {
                    long newProjectId = entity.ProjectId.ParseToLong();
                    if (newProjectId <= 0)
                    {
                        return new TData<string> { Tag = 0, Message = "Valid ProjectId is required for suite update (cannot be 0)" };
                    }
                    exist.Data.ProjectId = newProjectId;
                }

                exist.Data.Maxmum = entity.queueSize.ParseToInt();
                exist.Data.Role = entity.Role;
                // 仅当RunTime有有效值时才更新，避免空值导致默认日期
                if (entity.RunTime != default(DateTime))
                {
                    exist.Data.RunTime = entity.RunTime;
                }
                exist.Data.Description = entity.Description;
                exist.Data.TestPhase = entity.TestPhase;
                exist.Data.IsBVT = entity.IsBVT;
                exist.Data.DebugMode = entity.DebugMode;
                // Suite 级 LoginMutex 开关（Spec P5 灰度发布）
                exist.Data.EnableLoginMutex = entity.EnableLoginMutex;
                return await _suiteBLL.SaveForm(exist.Data);
            }
            // 新增操作：Id为空时
            // 验证ProjectId有效性（不能为null、空字符串或"0"）
            if (string.IsNullOrEmpty(entity.ProjectId) || entity.ProjectId == "0" || entity.ProjectId.ParseToLong() <= 0)
            {
                return new TData<string> { Tag = 0, Message = "Valid ProjectId is required for suite creation (cannot be 0 or empty)" };
            }
            // 执行新增
            return await _suiteBLL.SaveForm(new SuiteEntity
            {
                ProjectId = entity.ProjectId.ParseToLong(),
                Name = entity.Name.Trim(),
                Maxmum = entity.queueSize.ParseToInt(),
                Role = entity.Role,
                Description = entity.Description,
                RunTime = entity.RunTime,
                TestPhase = entity.TestPhase,
                IsBVT = entity.IsBVT
            });
        }
        /// <summary>
        /// （首页）获取 suite 列表
        /// </summary>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<SuiteEntityModel>>> GetSuiteList(SuiteListParam input)
        {
            var result = await _suiteBLL.GetPageListForSuiteList(input, input, input.Summeryinfo == true);
            var suiteModels = new List<SuiteEntityModel>();

            long? environmentId = null;
            if (!string.IsNullOrEmpty(input.EnvironmentId) && long.TryParse(input.EnvironmentId, out long envId))
            {
                environmentId = envId;
            }

            Dictionary<long, List<long>> suiteTestCaseMappings = new();
            foreach (var item in result.Data)
            {
                var ids = item.TestCaseIds?.Split(',', StringSplitOptions.RemoveEmptyEntries)
                    .Select(id => long.TryParse(id, out long l) ? l : 0L)
                    .Where(id => id > 0)
                    .Distinct()
                    .ToList() ?? new List<long>();
                suiteTestCaseMappings[item.Id.Value] = ids;
            }

            Dictionary<long, TestCaseSummaryEntity> batchSummaries = null;
            if (input.Summeryinfo == true)
            {
                var mappingsForBatch = new Dictionary<long, List<long>>(suiteTestCaseMappings);

                if (!string.IsNullOrEmpty(input.MapType) && (input.MapType.Trim() == "0" || input.MapType.Trim() == "2"))
                {
                    var allTestCaseIds = suiteTestCaseMappings.Values
                        .SelectMany(ids => ids)
                        .Select(id => id.ToString())
                        .Distinct()
                        .ToList();

                    if (allTestCaseIds.Any())
                    {
                        var bkmList = await _breakingChangeAndTestCaseMappingBLL.GetList(new BreakingChangeAndTestCaseMappingListParam
                        {
                            Type = input.MapType.Trim(),
                            TestCaseIdList = allTestCaseIds
                        });

                        var bkmTestCaseIds = bkmList.Data.Select(s => s.TestCaseID).Distinct().ToHashSet();

                        foreach (var suiteId in mappingsForBatch.Keys.ToList())
                        {
                            mappingsForBatch[suiteId] = mappingsForBatch[suiteId]
                                .Where(id => bkmTestCaseIds.Contains(id))
                                .ToList();
                        }
                    }
                }

                batchSummaries = await _testCaseBLL.GetSuitTestCaseSummaryDataBatch(mappingsForBatch, environmentId);
            }

            foreach (var item in result.Data)
            {
                var suiteId = item.Id.Value;
                var testCaseIdList = suiteTestCaseMappings.TryGetValue(suiteId, out var ids) ? ids : new List<long>();

                var suiteModel = new SuiteEntityModel
                {
                    Id = item.Id.ToString(),
                    Name = item.Name,
                    ProjectId = item.ProjectId.ToString(),
                    Maxmum = item.Maxmum,
                    Role = item.Role,
                    BaseModifyTime = item.BaseModifyTime,
                    RunTime = item.RunTime,
                    Description = item.Description,
                    TestPhase = item.TestPhase,
                    IsBVT = item.IsBVT,
                };

                if (input.Summeryinfo == true)
                {
                    if (batchSummaries != null && batchSummaries.TryGetValue(suiteId, out var summary))
                    {
                        suiteModel.Count = summary.Count ?? 0;
                        suiteModel.Pass = summary.Pass ?? 0;
                        suiteModel.Fail = summary.Fail ?? 0;
                        suiteModel.Running = summary.Running ?? 0;
                        suiteModel.NoStartCount = summary.NoStartCount ?? 0;
                        suiteModel.NoRunCount = summary.NoRunCount ?? 0;
                        suiteModel.CancelledCount = summary.CancelledCount ?? 0;
                        suiteModel.Pending =
                            (summary.Count ?? 0) - (summary.Pass ?? 0) - (summary.Fail ?? 0) - (summary.Running ?? 0);
                    }
                    else
                    {
                        suiteModel.Count = testCaseIdList.Count;
                        suiteModel.Pass = 0;
                        suiteModel.Fail = 0;
                        suiteModel.Running = 0;
                        suiteModel.Pending = 0;
                        suiteModel.NoStartCount = 0;
                        suiteModel.NoRunCount = 0;
                        suiteModel.CancelledCount = 0;
                    }
                }
                suiteModels.Add(suiteModel);
            }

            return new TData<List<SuiteEntityModel>>
            {
                Tag = result.Tag,
                Message = result.Message,
                Data = suiteModels,
                Total = result.Total
            };
        }

        /// <summary>
        /// （Suit页面）删除 test case suite  
        /// </summary>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteSuite(string ids)
        {
            var exist = await _suiteBLL.GetEntity(ids.ParseToLong());
            if (exist != null && exist.Data != null)
            {
                var result = await _suiteBLL.DeleteForm(ids);
                return result;
            }
            else
            {
                return new TData { Tag = 0, Message = "Invalid ids" };
            }
        }

        /// <summary>
        /// 获取执行计划
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="batchRunId">批量运行ID，0表示获取所有测试用例的执行计划</param>
        /// <returns>执行计划</returns>
        /// <remarks>
        /// 功能说明：根据Suite ID生成执行计划，包含测试用例的执行顺序和打平的变量依赖关系
        /// 前端使用场景：SuiteDetail页面，用户点击"查看执行计划"按钮时调用
        /// 数据来源：
        /// - TestCaseVariableEntity：获取变量契约信息，直接获取依赖关系
        /// - TestCaseEntity：获取测试用例的名称和TestId
        /// 输入：
        /// - suiteId：Suite的ID
        /// - batchRunId：批量运行ID，0表示获取所有测试用例的执行计划，非0表示只获取用户勾选的测试用例的执行计划
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：执行计划对象，包含执行顺序（打平的结构，每个测试用例包含其依赖关系）
        /// 测试场景：
        /// 1. 正常场景：Suite包含多个测试用例，生成执行计划
        /// 2. 空场景：Suite不包含测试用例，返回空执行计划
        /// 3. 依赖场景：测试用例之间存在依赖关系，生成正确的执行顺序
        /// 4. 变量传递场景：测试用例之间存在变量传递，生成正确的执行顺序
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1, "batchRunId": 0 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "",
        ///   "Data": {
        ///     "SuiteId": 1,
        ///     "ExecutionOrder": [
        ///       {
        ///         "TestCaseId": 1,
        ///         "TestCaseName": "登录测试",
        ///         "TestId": "TC001",
        ///         "Dependencies": []
        ///       },
        ///       {
        ///         "TestCaseId": 2,
        ///         "TestCaseName": "下单测试",
        ///         "TestId": "TC002",
        ///         "Dependencies": [
        ///           {
        ///             "TestCaseId": 1,
        ///             "TestCaseName": "登录测试",
        ///             "TestId": "TC001",
        ///             "VariableName": "token"
        ///           }
        ///         ]
        ///       }
        ///     ]
        ///   }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetExecutionPlan(long suiteId, long batchRunId = 0)
        {
            TData<ExecutionPlan> obj = new TData<ExecutionPlan>();
            var suite = await _suiteBLL.GetEntity(suiteId);
            if (suite.Data != null)
            {
                // 直接从变量表获取依赖关系，生成执行计划
                // 由于用户一定会提供 batchRunId，并且每一次 run 都会把该 suite 下面之前的选择都清除掉
                // 所以直接使用用户提供的 batchRunId，不再查询 BatchRunEntity 表
                var plan = await _executionPlanService.GenerateExecutionPlanForBatchRun(suiteId, batchRunId);
                
                // 获取所有测试用例的信息，填充名称和TestId
                if (plan.ExecutionOrder != null && plan.ExecutionOrder.Count > 0)
                {
                    foreach (var testCaseInfo in plan.ExecutionOrder)
                    {
                        var testCase = await _testCaseBLL.GetEntity(testCaseInfo.TestCaseId);
                        if (testCase?.Data != null)
                        {
                            testCaseInfo.TestCaseName = testCase.Data.TestName;
                            testCaseInfo.TestId = testCase.Data.TestId;
                            testCaseInfo.StepCount = GetStepCount(testCase.Data.TestStepComplete);
                        }
                        
                        // 填充依赖项的名称和TestId
                        if (testCaseInfo.Dependencies != null && testCaseInfo.Dependencies.Count > 0)
                        {
                            for (int i = 0; i < testCaseInfo.Dependencies.Count; i++)
                            {
                                var depItem = testCaseInfo.Dependencies[i] as YiSha.Service.AIMCPPlaywright.DependencyItem;
                                if (depItem != null)
                                {
                                    var depTestCase = await _testCaseBLL.GetEntity(depItem.TestCaseId);
                                    if (depTestCase?.Data != null)
                                    {
                                        depItem.TestCaseName = depTestCase.Data.TestName;
                                        depItem.TestId = depTestCase.Data.TestId;
                                    }
                                }
                            }
                        }
                    }
                }
                
                obj.Data = plan;
                obj.Tag = 1;
                
                // 如果存在依赖错误，设置消息
                if (plan.HasDependencyErrors && plan.DependencyErrorMessages.Any())
                {
                    obj.Message = string.Join("; ", plan.DependencyErrorMessages);
                }
            }
            return Ok(obj);
        }
        
        /// <summary>
        /// 更新执行计划变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="testCaseId">测试用例ID</param>
        /// <param name="outputVariables">输出变量</param>
        /// <param name="isPreExecution">是否为执行前调用</param>
        /// <returns>更新后的执行计划</returns>
        /// <remarks>
        /// 功能说明：更新执行计划中的变量，支持执行前和执行后调用
        /// 使用场景：
        /// 1. 执行后调用：当测试用例执行完成且有输出变量时，调用此接口更新执行计划
        /// 2. 执行前调用：当准备执行下一个测试用例时，调用此接口确保输入变量获取到最新值
        /// 输入：
        /// - suiteId：Suite的ID
        /// - testCaseId：测试用例ID
        /// - outputVariables：测试用例执行后的输出变量（执行后调用时传入，执行前调用时可传null）
        /// - isPreExecution：是否为执行前调用
        /// 输出：
        /// - 更新后的执行计划，包含最新的变量值
        /// - OutVariables：包含套件中所有测试用例的输出变量，只包含suite中case的out部分
        /// - InVariables：包含套件中所有测试用例的输入变量，会获取到最新的变量值
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> UpdateExecutionPlan(long suiteId, long testCaseId, [FromBody] Dictionary<string, string> outputVariables, bool isPreExecution = false)
        {
            TData<ExecutionPlan> obj = new TData<ExecutionPlan>();
            var suite = await _suiteBLL.GetEntity(suiteId);
            if (suite.Data != null)
            {
                // 更新执行计划变量
                // 执行后调用：只有当测试用例有Out参数且有输出变量时才会更新变量池
                // 执行前调用：检查测试用例是否有In参数需求，确保输入变量获取到最新值
                var plan = await _executionPlanService.UpdateExecutionPlan(suiteId, testCaseId, outputVariables, isPreExecution);
                
                // 获取所有测试用例的信息，填充名称和TestId
                if (plan.ExecutionOrder != null && plan.ExecutionOrder.Count > 0)
                {
                    foreach (var testCaseInfo in plan.ExecutionOrder)
                    {
                        var testCase = await _testCaseBLL.GetEntity(testCaseInfo.TestCaseId);
                        if (testCase?.Data != null)
                        {
                            testCaseInfo.TestCaseName = testCase.Data.TestName;
                            testCaseInfo.TestId = testCase.Data.TestId;
                        }
                        
                        // 填充依赖项的名称和TestId
                        if (testCaseInfo.Dependencies != null && testCaseInfo.Dependencies.Count > 0)
                        {
                            for (int i = 0; i < testCaseInfo.Dependencies.Count; i++)
                            {
                                var depItem = testCaseInfo.Dependencies[i] as YiSha.Service.AIMCPPlaywright.DependencyItem;
                                if (depItem != null)
                                {
                                    var depTestCase = await _testCaseBLL.GetEntity(depItem.TestCaseId);
                                    if (depTestCase?.Data != null)
                                    {
                                        depItem.TestCaseName = depTestCase.Data.TestName;
                                        depItem.TestId = depTestCase.Data.TestId;
                                    }
                                }
                            }
                        }
                    }
                }
                
                obj.Data = plan;
                obj.Tag = 1;
            }
            return Ok(obj);
        }
        
        /// <summary>
        /// 获取批量运行的执行计划
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="batchRunId">批量运行ID</param>
        /// <returns>执行计划</returns>
        /// <remarks>
        /// 功能说明：根据用户勾选的测试用例列表和依赖关系，生成最优执行顺序的执行计划
        /// 使用场景：
        /// - 批量运行时，获取只包含用户勾选的测试用例的执行计划
        /// 输入：
        /// - suiteId：Suite的ID
        /// - batchRunId：批量运行ID
        /// 输出：
        /// - 执行计划，只包含用户勾选的测试用例
        /// - OutVariables：只包含勾选的测试用例的输出变量
        /// - InVariables：只包含勾选的测试用例的输入变量
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetBatchRunExecutionPlan(long suiteId, long batchRunId)
        {
            TData<ExecutionPlan> obj = new TData<ExecutionPlan>();
            var suite = await _suiteBLL.GetEntity(suiteId);
            if (suite.Data != null)
            {
                // 直接从变量表获取依赖关系，生成执行计划，只包含用户勾选的测试用例
                var plan = await _executionPlanService.GenerateExecutionPlanForBatchRun(suiteId, batchRunId);

                // 获取所有测试用例的信息，填充名称和TestId
                if (plan.ExecutionOrder != null && plan.ExecutionOrder.Count > 0)
                {
                    foreach (var testCaseInfo in plan.ExecutionOrder)
                    {
                        var testCase = await _testCaseBLL.GetEntity(testCaseInfo.TestCaseId);
                        if (testCase?.Data != null)
                        {
                            testCaseInfo.TestCaseName = testCase.Data.TestName;
                            testCaseInfo.TestId = testCase.Data.TestId;
                        }
                        
                        // 填充依赖项的名称和TestId
                        if (testCaseInfo.Dependencies != null && testCaseInfo.Dependencies.Count > 0)
                        {
                            for (int i = 0; i < testCaseInfo.Dependencies.Count; i++)
                            {
                                var depItem = testCaseInfo.Dependencies[i] as YiSha.Service.AIMCPPlaywright.DependencyItem;
                                if (depItem != null)
                                {
                                    var depTestCase = await _testCaseBLL.GetEntity(depItem.TestCaseId);
                                    if (depTestCase?.Data != null)
                                    {
                                        depItem.TestCaseName = depTestCase.Data.TestName;
                                        depItem.TestId = depTestCase.Data.TestId;
                                    }
                                }
                            }
                        }
                    }
                }
                
                obj.Data = plan;
                obj.Tag = 1;
                
                // 如果存在依赖错误，设置消息
                if (plan.HasDependencyErrors && plan.DependencyErrorMessages.Any())
                {
                    obj.Message = string.Join("; ", plan.DependencyErrorMessages);
                }
            }
            return Ok(obj);
        }

        /// <summary>
        /// 获取变量池状态
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>变量池状态</returns>
        /// <remarks>
        /// 功能说明：获取当前变量池的状态，包括所有变量及其值
        /// 前端使用场景：
        /// - SuiteDetail页面，执行计划弹窗中显示变量状态
        /// - TestCase管理页面，右侧全局变量窗口显示变量状态
        /// 数据来源：
        /// - 变量池：内存中的变量池存储
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：变量池状态对象，包含变量列表和变量数量
        /// 测试场景：
        /// 1. 空池场景：变量池为空，返回空变量列表
        /// 2. 单变量场景：变量池中只有一个变量
        /// 3. 多变量场景：变量池中有多个变量
        /// 4. 变量覆盖场景：变量池中包含被覆盖的变量
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "",
        ///   "Data": {
        ///     "Variables": {
        ///       "variable1": "value1",
        ///       "variable2": "value2",
        ///       "variable3": "value3"
        ///     },
        ///     "VariableCount": 3
        ///   }
        /// }
        /// </remarks>
        [HttpGet]
        public IActionResult GetVariableStatus(long suiteId)
        {
            TData<VariableStatus> obj = new TData<VariableStatus>();
            var status = _executionPlanService.GetVariableStatus(suiteId);
            obj.Data = status;
            obj.Tag = 1;
            return Ok(obj);
        }

        /// <summary>
        /// 重置全局变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>操作结果</returns>
        /// <remarks>
        /// 功能说明：重置全局变量，恢复从test case里面拿out参数值的初始状态，同时还原变量表中的对应值
        /// 前端使用场景：
        /// - SuiteDetail页面，用户点击"重置全局变量"按钮时调用
        /// - 重新执行Suite前，自动重置全局变量
        /// 数据来源：
        /// - 变量池：内存中的变量池存储
        /// - TestCaseVariableEntity：存储变量信息
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 测试场景：
        /// 1. 正常场景：重置非空变量池
        /// 2. 空池场景：重置已空的变量池
        /// 3. 多次重置场景：连续多次重置全局变量
        /// 4. 还原变量表场景：重置时还原变量表中的值
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "重置全局变量成功"
        /// }
        /// 缓存处理：
        /// - 重置完成后调用ExecutionPlanService.ResetGlobalVariables更新缓存
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> ResetGlobalVariables(long suiteId)
        {
            TData obj = new TData();
            
            var allVariables = await _testCaseVariableBLL.GetList(new TestCaseVariableListParam { SuiteId = suiteId });
            
            if (allVariables.Data != null && allVariables.Data.Count > 0)
            {
                var resolvedValueService = new YiSha.Business.AIMCPPlaywright.VariableResolvedValueService();
                await resolvedValueService.ResetVariablesAsync(suiteId, allVariables.Data.ToList(), _testCaseVariableBLL);
            }
            
            obj.Tag = 1;
            obj.Message = "Global variables reset successfully";
            return Ok(obj);
        }

        /// <summary>
        /// 更新DebugMode
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="debugMode">DebugMode值</param>
        /// <returns>操作结果</returns>
        /// <remarks>
        /// 功能说明：更新Suite的DebugMode值，控制全局变量的启用
        /// 前端使用场景：SuiteDetail页面，用户在Suite设置中切换DebugMode开关时调用
        /// 数据来源：
        /// - SuiteEntity：更新DebugMode字段
        /// 输入：
        /// - suiteId：Suite的ID
        /// - debugMode：DebugMode值，0=正常模式，1=调试模式
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 测试场景：
        /// 1. 正常模式场景：设置DebugMode为0
        /// 2. 调试模式场景：设置DebugMode为1
        /// 3. 无效值场景：设置DebugMode为无效值
        /// 4. 不存在Suite场景：更新不存在的Suite的DebugMode
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1, "debugMode": 1 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "更新DebugMode成功"
        /// }
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> UpdateDebugMode(long suiteId, byte debugMode)
        {
            var result = await _suiteBLL.UpdateDebugMode(suiteId, debugMode);
            return Ok(result);
        }

        /// <summary>
        /// 执行前检查
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>检查结果</returns>
        /// <remarks>
        /// 功能说明：执行前检查所有In变量是否有值，避免因变量缺失导致的执行失败
        /// 前端使用场景：SuiteDetail页面，用户点击"执行"按钮前调用
        /// 数据来源：
        /// - SuiteEntity：获取Suite基本信息
        /// - TestCaseEntity：获取测试用例列表
        /// - TestCaseVariableEntity：获取变量契约信息
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 测试场景：
        /// 1. 正常场景：所有In变量都有值，检查通过
        /// 2. 缺失变量场景：存在In变量没有值，检查失败
        /// 3. 空Suite场景：Suite不包含测试用例，检查通过
        /// 4. 不存在Suite场景：检查不存在的Suite，检查失败
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "检查通过"
        /// }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> PreCheckExecution(long suiteId)
        {
            TData obj = new TData();
            try
            {
                // 检查Suite是否存在
                var suite = await _suiteBLL.GetEntity(suiteId);
                if (suite.Data == null)
                {
                    obj.Tag = 0;
                    obj.Message = "Suite不存在";
                    return Ok(obj);
                }

                // 获取Suite中的测试用例ID列表
                var testCaseIdList = suite.Data.TestCaseIds?.Split(',', StringSplitOptions.RemoveEmptyEntries)
                    .Select(id => id.ParseToLong())
                    .ToList() ?? new List<long>();

                if (!testCaseIdList.Any())
                {
                    obj.Tag = 1;
                    obj.Message = "Suite中没有测试用例，检查通过";
                    return Ok(obj);
                }

                // 执行参数依赖检查
                var report = await _parameterDependencyService.CheckParameterDependencies(testCaseIdList, suiteId);

                if (report.HasMissingDependencies)
                {
                    obj.Tag = 0;
                    obj.Message = $"{report.TestCasesWithMissingDependencies} test case(s) have In variables with missing providers";
                }
                else
                {
                    obj.Tag = 1;
                    obj.Message = "Check passed";
                }
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Check failed, please try again";
                LogHelper.Error("执行前检查失败", ex);
            }
            return Ok(obj);
        }

        /// <summary>
        /// 批量运行前的参数依赖检查
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="testCaseIds">测试用例ID列表</param>
        /// <returns>依赖检查报告</returns>
        /// <remarks>
        /// 功能说明：批量运行前检查测试用例的参数依赖关系，确保 in 参数有对应的供给方
        /// 前端使用场景：SuiteDetail页面，用户点击"batch run"或"batch run with log"按钮前调用
        /// 数据来源：
        /// - TestCaseVariableEntity：获取变量契约信息
        /// 输入：
        /// - suiteId：Suite的ID
        /// - testCaseIds：测试用例ID列表，多个ID用逗号分隔
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：依赖检查报告，包含缺失的参数供给方
        /// 测试场景：
        /// 1. 正常场景：所有In变量都有供给方，检查通过
        /// 2. 缺失变量场景：存在In变量没有供给方，检查失败
        /// 3. 空列表场景：测试用例ID列表为空，检查通过
        /// 4. 不存在Suite场景：检查不存在的Suite，检查失败
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1, "testCaseIds": "1,2,3" }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "检查完成",
        ///   "Data": {
        ///     "HasMissingDependencies": false,
        ///     "TotalTestCases": 3,
        ///     "TestCasesWithMissingDependencies": 0,
        ///     "TestCases": [
        ///       {
        ///         "TestCaseId": 1,
        ///         "MissingDependencies": []
        ///       },
        ///       {
        ///         "TestCaseId": 2,
        ///         "MissingDependencies": []
        ///       },
        ///       {
        ///         "TestCaseId": 3,
        ///         "MissingDependencies": []
        ///       }
        ///     ]
        ///   }
        /// }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> CheckBatchRunDependencies(long suiteId, string testCaseIds)
        {
            TData<ParameterDependencyService.ParameterDependencyReport> obj = new TData<ParameterDependencyService.ParameterDependencyReport>();
            try
            {
                // 检查Suite是否存在
                var suite = await _suiteBLL.GetEntity(suiteId);
                if (suite.Data == null)
                {
                    obj.Tag = 0;
                    obj.Message = "Suite不存在";
                    return Ok(obj);
                }

                // 解析测试用例ID列表
                var testCaseIdList = testCaseIds?.Split(',', StringSplitOptions.RemoveEmptyEntries)
                    .Select(id => id.ParseToLong())
                    .ToList() ?? new List<long>();

                if (!testCaseIdList.Any())
                {
                    obj.Tag = 1;
                    obj.Message = "Test case list is empty, check passed";
                    obj.Data = new ParameterDependencyService.ParameterDependencyReport
                    {
                        HasMissingDependencies = false,
                        TotalTestCases = 0,
                        TestCasesWithMissingDependencies = 0,
                        TestCases = new List<ParameterDependencyService.TestCaseDependencyInfo>()
                    };
                    return Ok(obj);
                }

                // 执行参数依赖检查
                var report = await _parameterDependencyService.CheckParameterDependencies(testCaseIdList, suiteId);

                obj.Data = report;
                obj.Tag = 1;
                obj.Message = report.HasMissingDependencies ? "Some In variables have missing providers" : "Check passed";
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Check failed, please try again";
                LogHelper.Error("批量运行依赖检查失败", ex);
            }
            return Ok(obj);
        }

        /// <summary>
        /// 获取全局变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>全局变量</returns>
        /// <remarks>
        /// 功能说明：从TestCaseVariableEntity表查询SuiteId对应的Out参数，作为全局变量
        /// 前端使用场景：
        /// - SuiteDetail页面，全局变量窗口显示全局变量列表
        /// - TestCase管理页面，右侧全局变量窗口显示全局变量列表
        /// 数据来源：
        /// - TestCaseVariableEntity：获取变量契约信息
        /// - 变量池：获取用户临时添加的变量（用于Debug模式）
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：全局变量列表，包含用户变量名、值和来源
        /// 测试场景：
        /// 1. 正常场景：Suite包含多个测试用例，返回全局变量列表
        /// 2. 空场景：Suite不包含测试用例，返回空全局变量列表
        /// 3. 无Out参数场景：Suite包含测试用例但没有Out参数，返回空全局变量列表
        /// 4. 不存在Suite场景：查询不存在的Suite，返回空全局变量列表
        /// 5. Debug模式场景：包含用户临时添加的变量
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1 }
        /// 输出：
        /// {
        ///   "Tag": 1,
        ///   "Message": "",
        ///   "Data": [
        ///     {
        ///       "UserVarName": "projectId",
        ///       "Value": "12345",
        ///       "Source": 1
        ///     },
        ///     {
        ///       "UserVarName": "userId",
        ///       "Value": "67890",
        ///       "Source": 1
        ///     },
        ///     {
        ///       "UserVarName": "token",
        ///       "Value": "abcdef123456",
        ///       "Source": 2
        ///     }
        ///   ]
        /// }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> GetGlobalVariables(long suiteId)
        {
            TData<List<GlobalVariableInfo>> obj = new TData<List<GlobalVariableInfo>>();
            var globalVariables = await _executionPlanService.GetGlobalVariables(suiteId);
            obj.Data = globalVariables;
            obj.Tag = 1;
            return Ok(obj);
        }

        /// <summary>
        /// 保存全局变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="variables">变量列表</param>
        /// <returns>操作结果</returns>
        /// <remarks>
        /// 功能说明：保存全局变量，支持批量保存，包含用户临时变量和从变量表中来的数据
        /// 前端使用场景：
        /// - SuiteDetail页面，用户在Global Variable弹窗中点击"添加临时变量"按钮时调用
        /// - 批量更新多个变量时调用
        /// - 保存从变量表中修改的变量值
        /// 数据来源：
        /// - TestCaseVariableEntity：存储变量信息
        /// 输入：
        /// - suiteId：Suite的ID
        /// - variables：变量列表，包含用户变量名、值、来源等信息
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 测试场景：
        /// 1. 正常场景：成功保存临时变量
        /// 2. 重复变量名场景：变量名已存在，覆盖原有值
        /// 3. 空值场景：变量值为空
        /// 4. 批量保存场景：一次保存多个临时变量
        /// 5. 保存变量表中的变量：保存从变量表中修改的变量值
        /// Mock数据：
        /// 输入：
        /// {
        ///   "suiteId": 1,
        ///   "variables": [
        ///     { "userVarName": "token", "value": "abcdef123", "source": 2 },
        ///     { "userVarName": "userId", "value": "12345", "source": 1 }
        ///   ]
        /// }
        /// 输出：
        /// { "Tag": 1, "Message": "" }
        /// 缓存处理：
        /// - 保存完成后调用ExecutionPlanService.SaveGlobalVariables更新缓存
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> SaveGlobalVariable(long suiteId, [FromBody] List<GlobalVariableInfo> variables)
        {
            TData obj = new TData();
            try
            {
                // 输入验证
                if (suiteId <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = "SuiteId不能为空";
                    return Ok(obj);
                }
                
                if (variables == null || variables.Count == 0)
                {
                    obj.Tag = 0;
                    obj.Message = "Variable list cannot be empty";
                    return Ok(obj);
                }
                
                // 使用共享服务类
                var manager = new YiSha.Business.AIMCPPlaywright.TestCaseVariableManager();
                
                // 获取Suite对应的所有变量
                var allVariables = await _testCaseVariableBLL.GetList(new TestCaseVariableListParam { SuiteId = suiteId });
                
                // 提取套件中所有测试用例的Out参数变量名
                var testCaseOutVariables = manager.ExtractOutVariables(allVariables.Data, suiteId);
                
                // 转换为GlobalVariableInfo列表（直接使用，无需转换）
                // variables 已经是 List<GlobalVariableInfo> 类型
                
                // 检查变量冲突（传入 allVariables 用于区分新建/更新操作）
                var conflictResult = manager.ValidateVariableConflicts(variables, testCaseOutVariables, suiteId, allVariables.Data);
                if (!conflictResult.IsSuccess)
                {
                    obj.Tag = 0;
                    obj.Message = conflictResult.Message;
                    return Ok(obj);
                }
                
                // 保存变量到数据库
                await manager.SaveVariablesToDatabaseAsync(suiteId, variables, _testCaseVariableBLL);
                
                obj.Tag = 1;
                obj.Message = "Saved successfully";
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Save failed, please try again";
                // 记录错误日志
                YiSha.Util.LogHelper.Error("保存全局变量失败", ex);
            }
            return Ok(obj);
        }
        
        /// <summary>
        /// 删除全局变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="userVarName">用户变量名</param>
        /// <returns>操作结果</returns>
        /// <remarks>
        /// 功能说明：删除全局变量，支持删除用户临时添加的变量
        /// 前端使用场景：
        /// - SuiteDetail页面，用户在Global Variable弹窗中点击"删除"按钮时调用
        /// 数据来源：
        /// - TestCaseVariableEntity：存储变量信息
        /// 输入：
        /// - suiteId：Suite的ID
        /// - userVarName：用户变量名
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 测试场景：
        /// 1. 正常场景：成功删除临时变量
        /// 2. 不存在场景：删除不存在的变量
        /// 3. 非临时变量场景：尝试删除非临时变量
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1, "userVarName": "token" }
        /// 输出：
        /// { "Tag": 1, "Message": "删除成功" }
        /// 缓存处理：
        /// - 删除完成后调用ExecutionPlanService.DeleteGlobalVariable更新缓存
        /// </remarks>
        [HttpPost]
        public async Task<IActionResult> DeleteGlobalVariable(long suiteId, string userVarName)
        {
            TData obj = new TData();
            try
            {
                // 输入验证
                if (suiteId <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = "SuiteId不能为空";
                    return Ok(obj);
                }
                
                if (string.IsNullOrEmpty(userVarName))
                {
                    obj.Tag = 0;
                    obj.Message = "Variable name cannot be empty";
                    return Ok(obj);
                }
                
                // 获取Suite对应的所有变量
                var allVariables = await _testCaseVariableBLL.GetList(new TestCaseVariableListParam());
                
                // 查找对应的变量
                var variable = allVariables.Data.FirstOrDefault(v => v.SuiteId == suiteId && v.UserVarName == userVarName);
                
                if (variable != null)
                {
                    // 只允许删除用户临时添加的变量（source=2）
                    if (variable.Source.HasValue && variable.Source.Value == YiSha.Enum.AIMCPPlaywright.VariableSourceEnum.UserTemp)
                    {
                        await _testCaseVariableBLL.DeleteForm(variable.Id.ToString());
                        
                        obj.Tag = 1;
                        obj.Message = "Deleted successfully";
                    }
                    else
                    {
                        obj.Tag = 0;
                        obj.Message = "Only user-added temporary variables can be deleted";
                    }
                }
                else
                {
                    obj.Tag = 0;
                    obj.Message = "Variable not found";
                }
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Delete failed, please try again";
                // 记录错误日志
                YiSha.Util.LogHelper.Error("删除全局变量失败", ex);
            }
            return Ok(obj);
        }
        
        /// <summary>
        /// 删除全局变量（接受参数对象）
        /// </summary>
        /// <param name="param">删除参数</param>
        /// <returns>操作结果</returns>
        /// <remarks>
        /// 功能说明：删除全局变量，支持删除用户临时添加的变量（接受参数对象格式）
        /// 前端使用场景：
        /// - TestCaseDetail页面，用户点击"Run from Start"按钮前调用
        /// - Suite页面，用户点击batch run按钮前调用
        /// 数据来源：
        /// - TestCaseVariableEntity：存储变量信息
        /// 输入：
        /// - suiteId：Suite的ID
        /// - variableName：变量名
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// 测试场景：
        /// 1. 正常场景：成功删除临时变量
        /// 2. 不存在场景：删除不存在的变量
        /// 3. 非临时变量场景：尝试删除非临时变量
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1, "variableName": "token" }
        /// 输出：
        /// { "Tag": 1, "Message": "删除成功" }
        /// 缓存处理：
        /// - 删除完成后调用ExecutionPlanService.DeleteGlobalVariable更新缓存
        /// </remarks>
        [HttpPost("DeleteGlobalVariableByParam")]
        public async Task<IActionResult> DeleteGlobalVariableByParam([FromBody] DeleteGlobalVariableParam param)
        {
            TData obj = new TData();
            try
            {
                // 输入验证
                if (param == null)
                {
                    obj.Tag = 0;
                    obj.Message = "Parameters cannot be empty";
                    return Ok(obj);
                }
                
                if (param.SuiteId <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = "SuiteId不能为空";
                    return Ok(obj);
                }
                
                if (string.IsNullOrEmpty(param.VariableName))
                {
                    obj.Tag = 0;
                    obj.Message = "Variable name cannot be empty";
                    return Ok(obj);
                }
                
                // 调用原来的删除方法
                var result = await DeleteGlobalVariable(param.SuiteId, param.VariableName);
                return result;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Delete failed, please try again";
                // 记录错误日志
                YiSha.Util.LogHelper.Error("删除全局变量失败", ex);
                return Ok(obj);
            }
        }
        
        /// <summary>
        /// 删除全局变量参数
        /// </summary>
        public class DeleteGlobalVariableParam
        {
            /// <summary>
            /// Suite ID
            /// </summary>
            public long SuiteId { get; set; }
            
            /// <summary>
            /// 变量名
            /// </summary>
            public string VariableName { get; set; }
        }

        /// <summary>
        /// 检查是否有已设定的变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>检查结果</returns>
        /// <remarks>
        /// 功能说明：检查指定套件是否有已设定的变量（包括用户临时添加的变量和测试用例的Out参数）
        /// 前端使用场景：
        /// - TestCaseDetail页面，用户点击"Run from Start"按钮前调用
        /// - 当用户已经设定了变量，Run from Start会覆盖这些变量，需要给出提醒
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - Tag：操作结果，1表示成功，0表示失败
        /// - Message：操作消息
        /// - Data：布尔值，表示是否有已设定的变量
        /// 测试场景：
        /// 1. 有变量场景：Suite有已设定的变量，返回true
        /// 2. 无变量场景：Suite没有已设定的变量，返回false
        /// 3. 不存在Suite场景：检查不存在的Suite，返回false
        /// Mock数据：
        /// 输入：
        /// { "suiteId": 1 }
        /// 输出：
        /// { "Tag": 1, "Message": "", "Data": true }
        /// </remarks>
        [HttpGet]
        public async Task<IActionResult> HasSetVariables(long suiteId)
        {
            TData<bool> obj = new TData<bool>();
            try
            {
                // 检查Suite是否存在
                var suite = await _suiteBLL.GetEntity(suiteId);
                if (suite.Data == null)
                {
                    obj.Tag = 0;
                    obj.Message = "Suite不存在";
                    obj.Data = false;
                    return Ok(obj);
                }

                // 检查是否有已设定的变量
                var hasSetVariables = await _executionPlanService.HasSetVariables(suiteId);
                obj.Data = hasSetVariables;
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Check failed, please try again";
                obj.Data = false;
                LogHelper.Error("检查是否有已设定变量失败", ex);
            }
            return Ok(obj);
        }

        [HttpGet]
        public async Task<IActionResult> GetVariableDependencyGraph([FromQuery] long suiteId)
        {
            var obj = new TData<VariableDependencyGraphDTO>();
            try
            {
                if (suiteId <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = "SuiteId无效";
                    return Ok(obj);
                }

                var graph = await _variableDependencyGraphService.GetDependencyGraphAsync(suiteId);
                obj.Data = graph;
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Failed to get variable dependency graph";
                LogHelper.Error("获取变量依赖图失败", ex);
            }
            return Ok(obj);
        }

        private int GetStepCount(string testStepComplete)
        {
            if (string.IsNullOrEmpty(testStepComplete))
            {
                return 0;
            }

            try
            {
                string decodedJson = testStepComplete;
                if (SecurityHelper.IsBase64String(testStepComplete))
                {
                    decodedJson = SecurityHelper.Base64Decoded(testStepComplete);
                }

                if (string.IsNullOrEmpty(decodedJson))
                {
                    return 0;
                }

                var testStepEntity = Newtonsoft.Json.JsonConvert.DeserializeObject<TestStepEntity>(decodedJson);
                return testStepEntity?.steps?.Count ?? 0;
            }
            catch (Exception ex)
            {
                LogHelper.Debug($"GetStepCount failed: {ex.Message}");
                return 0;
            }
        }

        #region P7: Suite Batch Progress (autojob-and-queue-redesign/spec.md v1.1.2)

        /// <summary>
        /// GET /Suite/GetSuiteBatchProgress?suiteId=X
        /// Returns aggregate counts (total, running, noStart, pass, fail, etc.)
        /// and a Running-first sorted case list for the Suite batch progress page.
        /// </summary>
        [HttpGet]
        public async Task<TData<SuiteBatchProgressPayload>> GetSuiteBatchProgress(long suiteId)
        {
            if (suiteId <= 0)
                return new TData<SuiteBatchProgressPayload> { Tag = 0, Message = "suiteId is required" };

            try
            {
                var runHistoryService = new TestCaseRunHistoryEntityService();
                var progressService = new SuiteBatchProgressService(runHistoryService);
                var payload = await progressService.GetSuiteBatchProgressAsync(suiteId);
                return new TData<SuiteBatchProgressPayload>
                {
                    Tag = 1,
                    Data = payload
                };
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[GetSuiteBatchProgress] SuiteId={suiteId} failed: {ex.Message}", ex);
                return new TData<SuiteBatchProgressPayload> { Tag = 0, Message = ex.Message };
            }
        }

        #endregion
    }
}
