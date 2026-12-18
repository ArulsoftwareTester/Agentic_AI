using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using Newtonsoft.Json;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 执行计划服务
    /// </summary>
    /// <remarks>
    /// 功能说明：生成和管理执行计划，处理测试用例的执行顺序和变量依赖关系
    /// 执行流程：
    /// 1. 生成执行计划：根据测试用例的依赖关系生成最优执行顺序
    /// 2. 执行测试用例：处理输入变量和输出变量，更新变量池
    /// 3. 更新执行计划：执行完成后更新执行计划中的变量状态
    /// 场景说明：
    /// - 批量执行：支持批量执行测试用例，自动处理变量依赖关系
    /// - 调试模式：支持用户临时添加的变量，用于调试
    /// - 锁定脚本模式：只使用测试用例的 Out 参数，不使用用户临时添加的变量
    /// 考虑点：
    /// - 性能优化：使用缓存减少数据库查询，提高响应速度
    /// - 数据一致性：确保缓存与数据库数据保持一致
    /// - 错误处理：所有操作都有异常捕获和日志记录
    /// - 可测试性：依赖注入设计，便于单元测试
    /// </remarks>
    public class ExecutionPlanService
    {
        private DependencyResolverService _dependencyResolverService;
        private TestCaseVariableService _testCaseVariableService;
        private TestCaseService _testCaseService;

        public ExecutionPlanService() : this(
            new TestCaseVariableService(),
            new TestCaseService())
        {
        }

        public ExecutionPlanService(TestCaseVariableService testCaseVariableService, TestCaseService testCaseService = null)
        {
            _testCaseVariableService = testCaseVariableService;
            _testCaseService = testCaseService ?? new TestCaseService();
            _dependencyResolverService = new DependencyResolverService(_testCaseVariableService);
        }

        /// <summary>
        /// 检查用户选择的测试用例是否存在依赖问题
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="selectedTestCaseIds">用户勾选的测试用例ID列表</param>
        /// <returns>依赖检查结果</returns>
        private async Task<(bool HasErrors, List<string> ErrorMessages, List<long> ExpandedCaseIds)> CheckDependencies(long suiteId, List<long> selectedTestCaseIds)
        {
            var errorMessages = new List<string>();
            var expandedCaseIds = new List<long>();

            var variables = await _testCaseVariableService.GetBySuiteId(suiteId);

            var outVarToCase = variables
                .Where(v => v.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(v.UserVarName))
                .GroupBy(v => v.UserVarName, StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g => g.Key, g => g.Select(v => v.TestCaseId).Distinct().ToList(), StringComparer.OrdinalIgnoreCase);

            var scope = new HashSet<long>(selectedTestCaseIds);
            bool expanded;
            int iteration = 0;
            const int MAX_ITERATIONS = 20;

            do
            {
                expanded = false;
                iteration++;

                if (iteration > MAX_ITERATIONS)
                {
                    LogHelper.Warn($"[CheckDependencies] Max iterations reached, possible circular dependency. SuiteId={suiteId}");
                    break;
                }

                var inVars = variables
                    .Where(v => scope.Contains(v.TestCaseId)
                             && v.ContractType == VariableContractTypeEnum.In
                             && !string.IsNullOrEmpty(v.OriginalValue))
                    .ToList();

                foreach (var inVar in inVars)
                {
                    string originalValue = inVar.OriginalValue ?? string.Empty;
                    var matches = System.Text.RegularExpressions.Regex.Matches(originalValue, @"\{([^}]+)\}");
                    foreach (System.Text.RegularExpressions.Match match in matches)
                    {
                        string varName = match.Groups[1].Value;
                        if (outVarToCase.TryGetValue(varName, out var providerCaseIds))
                        {
                            foreach (var providerCaseId in providerCaseIds)
                            {
                                if (!scope.Contains(providerCaseId))
                                {
                                    scope.Add(providerCaseId);
                                    expanded = true;
                                    expandedCaseIds.Add(providerCaseId);
                                    LogHelper.Info($"[CheckDependencies] Cascade: Case {inVar.TestCaseId} In '{{{{{varName}}}}}' → added Case {providerCaseId}");
                                }
                            }
                        }
                        else
                        {
                            errorMessages.Add($"测试用例 {inVar.TestCaseId} 的输入参数 {inVar.UserVarName} 没有对应的输出参数 (需要 {{{varName}}})");
                        }
                    }
                }
            }
            while (expanded);

            bool hasErrors = errorMessages.Any();
            return (hasErrors, errorMessages, scope.ToList());
        }

        /// <summary>
        /// 生成执行计划
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>执行计划</returns>
        /// <remarks>
        /// 功能说明：根据测试用例列表和依赖关系，生成最优执行顺序的执行计划
        /// 实现步骤：
        /// 1. 直接从变量表获取依赖关系
        /// 2. 使用拓扑排序算法生成执行顺序
        /// 3. 构建执行计划对象，包含执行顺序、测试用例信息和打平的依赖关系
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - ExecutionPlan对象：包含执行顺序、测试用例信息和打平的依赖关系
        /// </remarks>
        public async Task<ExecutionPlan> GenerateExecutionPlan(long suiteId)
        {
            return await GenerateExecutionPlanForBatchRun(suiteId, 0);
        }
        
        /// <summary>
        /// 为批量运行生成执行计划
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <param name="batchRunId">批量运行ID</param>
        /// <returns>执行计划</returns>
        /// <remarks>
        /// 功能说明：根据用户勾选的测试用例列表和依赖关系，生成最优执行顺序的执行计划
        /// 实现步骤：
        /// 1. 直接从变量表获取依赖关系
        /// 2. 使用拓扑排序算法生成执行顺序
        /// 3. 构建执行计划对象，包含执行顺序、测试用例信息和打平的依赖关系
        /// 4. 如果提供了batchRunId，只包含用户勾选的测试用例
        /// 输入：
        /// - suiteId：Suite的ID
        /// - batchRunId：批量运行ID，0表示不考虑勾选情况
        /// 输出：
        /// - ExecutionPlan对象：包含执行顺序、测试用例信息和打平的依赖关系
        /// </remarks>
        public async Task<ExecutionPlan> GenerateExecutionPlanForBatchRun(long suiteId, long batchRunId)
        {
            // 清除依赖解析服务的缓存，确保获取最新的依赖关系
            _dependencyResolverService.ClearCache(suiteId);
            
            // 直接从变量表获取依赖关系，生成执行顺序
            var dependencyResult = await _dependencyResolverService.ResolveDependencies(suiteId);

            // 构建执行计划
            ExecutionPlan plan = new ExecutionPlan
            {
                SuiteId = suiteId,
                ExecutionOrder = new List<TestCaseInfo>(),
                OutVariables = new List<VariableInfo>(),
                InVariables = new List<VariableInfo>(),
                HasDependencyErrors = false,
                DependencyErrorMessages = new List<string>()
            };

            // 获取用户勾选的测试用例ID列表
            List<long> selectedTestCaseIds = new List<long>();
            if (batchRunId > 0)
            {
                var batchRunService = new BatchRunService();
                var batchRunEntity = await batchRunService.GetEntity(batchRunId);
                if (batchRunEntity != null && !string.IsNullOrEmpty(batchRunEntity.SelectedTestCaseIds))
                {
                    selectedTestCaseIds = batchRunEntity.SelectedTestCaseIds
                        .Split(',', StringSplitOptions.RemoveEmptyEntries)
                        .Select(id => long.Parse(id.Trim()))
                        .Where(id => id > 0)
                        .ToList();
                }
            }

            // 检查依赖关系并自动级联扩展
            List<long> finalTestCaseIds = selectedTestCaseIds;
            if (selectedTestCaseIds.Any())
            {
                var (hasErrors, errorMessages, expandedCaseIds) = await CheckDependencies(suiteId, selectedTestCaseIds);
                plan.HasDependencyErrors = hasErrors;
                plan.DependencyErrorMessages = errorMessages;
                plan.ExpandedCaseIds = expandedCaseIds;
                finalTestCaseIds = expandedCaseIds;
            }

            // 构建依赖关系字典，包含级联扩展后的所有测试用例
            var dependencyDict = new Dictionary<long, List<object>>();
            if (dependencyResult.Dependencies != null)
            {
                foreach (var depInfo in dependencyResult.Dependencies)
                {
                    // 只处理最终列表中的测试用例
                    if (!finalTestCaseIds.Any() || finalTestCaseIds.Contains(depInfo.TestCaseId))
                    {
                        // 过滤依赖项，只保留最终列表中的测试用例
                        var filteredDependencies = new List<object>();
                        if (finalTestCaseIds.Any())
                        {
                            foreach (var depItem in depInfo.Dependencies)
                            {
                                var item = depItem as DependencyItem;
                                if (item != null && finalTestCaseIds.Contains(item.TestCaseId))
                                {
                                    filteredDependencies.Add(item);
                                }
                            }
                        }
                        else
                        {
                            filteredDependencies = depInfo.Dependencies.Cast<object>().ToList();
                        }
                        
                        dependencyDict[depInfo.TestCaseId] = filteredDependencies;
                    }
                }
            }

            // 构建测试用例名称字典，从依赖解析结果中获取
            var testCaseNames = new Dictionary<long, string>();
            var testCaseTestIds = new Dictionary<long, string>();
            if (dependencyResult.Dependencies != null)
            {
                foreach (var depInfo in dependencyResult.Dependencies)
                {
                    // 只处理用户勾选的测试用例
                    if (!selectedTestCaseIds.Any() || selectedTestCaseIds.Contains(depInfo.TestCaseId))
                    {
                        testCaseNames[depInfo.TestCaseId] = depInfo.TestCaseName;
                        testCaseTestIds[depInfo.TestCaseId] = depInfo.TestId;
                    }
                }
            }

            // 过滤执行顺序，只保留用户勾选的测试用例
            var filteredExecutionOrder = new List<long>();
            if (selectedTestCaseIds.Any())
            {
                filteredExecutionOrder = dependencyResult.ExecutionOrder.Where(testCaseId => selectedTestCaseIds.Contains(testCaseId)).ToList();
            }
            else
            {
                filteredExecutionOrder = dependencyResult.ExecutionOrder;
            }

            // 将过滤后的执行顺序ID列表转换为测试用例信息列表（打平的结构）
            foreach (var testCaseId in filteredExecutionOrder)
            {

                // 获取当前测试用例的依赖关系，并过滤掉不在用户勾选列表中的依赖项
                var dependencies = new List<object>();
                if (dependencyDict.ContainsKey(testCaseId))
                {
                    // 过滤依赖项，只保留用户勾选的测试用例
                    if (selectedTestCaseIds.Any())
                    {
                        foreach (var depItem in dependencyDict[testCaseId])
                        {
                            var item = depItem as DependencyItem;
                            if (item != null && selectedTestCaseIds.Contains(item.TestCaseId))
                            {
                                dependencies.Add(item);
                            }
                        }
                    }
                    else
                    {
                        // 如果没有用户勾选的测试用例，保留所有依赖项
                        dependencies = dependencyDict[testCaseId];
                    }
                }

                // 获取测试用例信息
                string testCaseName = testCaseNames.ContainsKey(testCaseId) ? testCaseNames[testCaseId] : string.Empty;
                string testId = testCaseTestIds.ContainsKey(testCaseId) ? testCaseTestIds[testCaseId] : string.Empty;

                plan.ExecutionOrder.Add(new TestCaseInfo
                {
                    TestCaseId = testCaseId,
                    TestCaseName = testCaseName,
                    TestId = testId,
                    Dependencies = dependencies
                });
            }

            // 获取suite中的Out变量和In变量
            
            // 获取Out变量
            var outVariables = await _testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out);
            foreach (var variable in outVariables)
            {
                // 如果有用户勾选的测试用例，只包含勾选的测试用例的变量
                if (selectedTestCaseIds.Any() && !selectedTestCaseIds.Contains(variable.TestCaseId))
                {
                    continue;
                }
                
                string testCaseName = testCaseNames.ContainsKey(variable.TestCaseId) ? testCaseNames[variable.TestCaseId] : string.Empty;
                string variableValue = !string.IsNullOrEmpty(variable.ResolvedValue) ? variable.ResolvedValue : variable.OriginalValue;
                string variableState = variable.VariableState.HasValue ? variable.VariableState.Value.ToString() : string.Empty;
                
                plan.OutVariables.Add(new VariableInfo
                {
                    VariableName = variable.UserVarName,
                    Value = variableValue,
                    OriginalValue = variable.OriginalValue,
                    ResolvedValue = variable.ResolvedValue,
                    Source = variable.Source.HasValue ? (int)variable.Source.Value : 0,
                    TestCaseId = variable.TestCaseId,
                    TestCaseName = testCaseName,
                    VariableState = variableState
                });
            }
            
            // 获取In变量
            var inVariables = await _testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.In);
            // 获取Out变量的最新ResolvedValue作为全局变量字典
            var outVariablesForGlobal = await _testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out);
            var globalVariableDict = outVariablesForGlobal
                .Where(v => !string.IsNullOrEmpty(v.UserVarName) && !string.IsNullOrEmpty(v.ResolvedValue))
                .ToDictionary(v => v.UserVarName, v => v.ResolvedValue);
            
            foreach (var variable in inVariables)
            {
                // 如果有用户勾选的测试用例，只包含勾选的测试用例的变量
                if (selectedTestCaseIds.Any() && !selectedTestCaseIds.Contains(variable.TestCaseId))
                {
                    continue;
                }
                
                string testCaseName = testCaseNames.ContainsKey(variable.TestCaseId) ? testCaseNames[variable.TestCaseId] : string.Empty;
                // 对于In变量，优先从全局变量中获取值
                string variableValue = !string.IsNullOrEmpty(variable.ResolvedValue) ? variable.ResolvedValue : variable.OriginalValue;
                string resolvedValue = variable.ResolvedValue;
                if (!string.IsNullOrEmpty(variable.UserVarName) && globalVariableDict.ContainsKey(variable.UserVarName))
                {
                    variableValue = globalVariableDict[variable.UserVarName];
                    resolvedValue = globalVariableDict[variable.UserVarName];
                }
                string variableState = variable.VariableState.HasValue ? variable.VariableState.Value.ToString() : string.Empty;
                
                plan.InVariables.Add(new VariableInfo
                {
                    VariableName = variable.UserVarName,
                    Value = variableValue,
                    OriginalValue = variable.OriginalValue,
                    ResolvedValue = resolvedValue,
                    Source = variable.Source.HasValue ? (int)variable.Source.Value : 0,
                    TestCaseId = variable.TestCaseId,
                    TestCaseName = testCaseName,
                    VariableState = variableState
                });
            }

            return plan;
        }

        /// <summary>
        /// 执行测试用例
        /// </summary>
        /// <param name="testCase">测试用例</param>
        /// <returns>执行结果</returns>
        /// <remarks>
        /// 功能说明：执行指定的测试用例，处理输入变量和输出变量
        /// 实现步骤：
        /// 1. 从变量池获取输入变量
        /// 2. 执行测试用例
        /// 3. 将输出变量写入变量池
        /// 输入：
        /// - testCase：测试用例对象
        /// 输出：
        /// - ExecutionResult对象：包含执行结果、测试用例ID和输出变量
        /// </remarks>
        public async Task<ExecutionResult> ExecuteTestCase(TestCaseEntity testCase, long suiteId = 0)
        {
            // 执行前调用UpdateExecutionPlan，确保输入变量获取到最新值
            if (suiteId > 0)
            {
                await UpdateExecutionPlan(suiteId, testCase.Id.Value, null, true);
            }

            // 从TestCaseVariableEntity中获取In参数，从变量池获取对应的值
            Dictionary<string, string> inputVariables = new Dictionary<string, string>();
            var variables = await _testCaseVariableService.GetByTestCaseId(testCase.Id.Value, suiteId);
            if (variables != null)
            {
                foreach (var variable in variables)
                {
                    if (variable.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(variable.UserVarName))
                    {
                        string value = !string.IsNullOrEmpty(variable.ResolvedValue) ? variable.ResolvedValue : variable.OriginalValue;
                        if (!string.IsNullOrEmpty(value))
                        {
                            inputVariables[variable.UserVarName] = value;
                        }
                    }
                }
            }

            // 执行测试用例
            // 这里需要实现测试用例的执行逻辑
            // 假设测试用例执行后会生成输出变量
            // 实际实现需要根据具体的测试用例类型进行调整
            bool success = true;
            string message = "执行成功";
            Dictionary<string, string> outputVariables = new Dictionary<string, string>();
            
            // 模拟执行测试用例，生成输出变量
            // 实际实现需要调用具体的测试用例执行逻辑
            // 示例：假设测试用例执行后生成了一些输出变量
            // 这里应该调用具体的测试用例执行逻辑，例如通过MCP工具执行测试用例
            // 为了演示，我们模拟生成一些输出变量
            if (variables != null)
            {
                foreach (var variable in variables)
                {
                    if (variable.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(variable.UserVarName))
                    {
                        // 天宁帮忙看看生成输出变量值 是否可以，是否需要从dify 拿出来值
                        outputVariables[variable.UserVarName] = $"value_{variable.UserVarName}_{DateTime.Now.Ticks}";
                    }
                }
            }

            // 执行后调用UpdateExecutionPlan，更新输出变量状态
            if (suiteId > 0 && outputVariables.Count > 0)
            {
                await UpdateExecutionPlan(suiteId, testCase.Id.Value, outputVariables, false);
            }

            return new ExecutionResult
            {
                TestCaseId = testCase.Id.Value,
                Success = success,
                Message = message,
                OutputVariables = outputVariables
            };
        }

        /// <summary>
        /// 获取变量池状态
        /// </summary>
        /// <returns>变量状态</returns>
        /// <remarks>
        /// 功能说明：获取当前变量状态，包括所有变量及其值
        /// 实现步骤：
        /// 1. 从数据库获取所有Out变量
        /// 2. 构建变量状态对象
        /// 输出：
        /// - VariableStatus对象：包含变量列表和变量数量
        /// </remarks>
        public VariableStatus GetVariableStatus(long suiteId)
        {
            var variables = new Dictionary<string, string>();
            try
            {
                var outVars = _testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out).GetAwaiter().GetResult();
                if (outVars != null)
                {
                    foreach (var v in outVars.Where(v => !string.IsNullOrEmpty(v.UserVarName)))
                    {
                        variables[v.UserVarName] = v.ResolvedValue ?? v.OriginalValue ?? string.Empty;
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"GetVariableStatus failed, SuiteId: {suiteId}", ex);
            }
            return new VariableStatus
            {
                Variables = variables,
                VariableCount = variables.Count
            };
        }

        

        

        /// <summary>
        /// 从Suite的TestCaseIds中获取全局变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>全局变量列表</returns>
        /// <remarks>
        /// 功能说明：从Suite的TestCaseIds中获取所有Out参数，作为全局变量
        /// 实现步骤：
        /// 1. 调用变量池服务获取全局变量
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - 全局变量列表，包含用户变量名、值和来源
        /// 缓存处理：
        /// - 变量池服务会自动处理缓存，返回缓存的或最新的变量值
        /// </remarks>
        public async Task<List<GlobalVariableInfo>> GetGlobalVariables(long suiteId)
        {
            var result = new List<GlobalVariableInfo>();
            try
            {
                var variables = await _testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out);
                if (variables != null)
                {
                    var testCaseIds = variables
                        .Where(v => v.TestCaseId > 0)
                        .Select(v => v.TestCaseId.ToString())
                        .Distinct()
                        .ToList();
                    var testCaseNameMap = new Dictionary<long, string>();
                    if (testCaseIds.Any())
                    {
                        var testCases = await _testCaseService.GetList(new TestCaseListParam { TestCaseIds = testCaseIds });
                        testCaseNameMap = testCases
                            .Where(t => t.Id.HasValue)
                            .GroupBy(t => t.Id.Value)
                            .ToDictionary(g => g.Key, g => g.First().TestName);
                    }

                    foreach (var v in variables.Where(v => !string.IsNullOrEmpty(v.UserVarName)))
                    {
                        testCaseNameMap.TryGetValue(v.TestCaseId, out var testCaseName);
                        result.Add(new GlobalVariableInfo
                        {
                            UserVarName = v.UserVarName,
                            Value = v.ResolvedValue ?? v.OriginalValue,
                            OriginalValue = v.OriginalValue,
                            Source = v.Source.HasValue ? (int)v.Source.Value : (int)VariableSourceEnum.TestCaseOut,
                            TestCaseId = v.TestCaseId,
                            TestCaseName = testCaseName,
                            StepNo = v.step_no,
                            ResolvedValue = v.ResolvedValue
                        });
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"GetGlobalVariables failed, SuiteId: {suiteId}", ex);
            }
            return result;
        }

        

        

        

        /// <summary>
        /// 检查是否有已设定的变量
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>是否有已设定的变量</returns>
        /// <remarks>
        /// 功能说明：检查指定套件是否有已设定的变量（包括用户临时添加的变量和测试用例的Out参数）
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - 布尔值，表示是否有已设定的变量
        /// 场景：
        /// - 前端点击Run from Start按钮前，检查是否有已设定的变量
        /// - 当用户已经设定了变量，Run from Start会覆盖这些变量，需要给出提醒
        /// </remarks>
        public async Task<bool> HasSetVariables(long suiteId)
        {
            try
            {
                var variables = await _testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out);
                return variables != null && variables.Any(v => !string.IsNullOrEmpty(v.ResolvedValue));
            }
            catch (Exception ex)
            {
                LogHelper.Error($"HasSetVariables failed, SuiteId: {suiteId}", ex);
                return false;
            }
        }

        /// <summary>
        /// 批量处理时的变量替换算法
        /// </summary>
        /// <param name="genPhaseScript">生成阶段的脚本（包含用户变量名）</param>
        /// <param name="variables">变量字典，包含变量名和值</param>
        /// <returns>替换后的执行脚本</returns>
        /// <remarks>
        /// 功能说明：批量处理时，将生成阶段脚本中的用户变量名替换为实际值，生成最终的执行脚本
        /// 实现步骤：
        /// 1. 比较GenPhase_TestStepComplete和TestStepComplete字段，确定需要替换的位置
        /// 2. 使用用户变量的值替换GenPhase_TestStepComplete中的变量名
        /// 3. 将替换后的结果存储到TestStepComplete字段
        /// 输入：
        /// - genPhaseScript：生成阶段的脚本（包含用户变量名）
        /// - variables：变量字典，包含变量名和值
        /// 输出：
        /// - 替换后的执行脚本（包含实际值）
        /// 场景：
        /// - Suite批量处理：批量执行测试用例时，处理变量替换
        /// - 执行阶段：将生成阶段的脚本转换为可执行的脚本
        /// 注意：
        /// - 变量值为空或null时，使用空字符串替换
        /// - 变量不存在时，保持原变量名不变
        /// - 支持嵌套变量和复杂变量名
        /// </remarks>
        public string ReplaceVariablesForBatchProcessing(string genPhaseScript, Dictionary<string, string> variables)
        {
            return VariableReplacementHelper.ReplaceVariables(genPhaseScript, variables);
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
        /// 实现步骤：
        /// 1. 执行后调用：如果有输出变量，将其写入变量池
        /// 2. 执行前调用：检查当前测试用例是否有输入参数需求
        /// 3. 重新生成执行计划，包含更新后的变量值
        /// 输入：
        /// - suiteId：Suite的ID
        /// - testCaseId：测试用例ID
        /// - outputVariables：测试用例执行后的输出变量（执行后调用时传入）
        /// - isPreExecution：是否为执行前调用
        /// 输出：
        /// - 更新后的执行计划，包含最新的变量值
        /// </remarks>
        public async Task<ExecutionPlan> UpdateExecutionPlan(long suiteId, long testCaseId, Dictionary<string, string> outputVariables, bool isPreExecution = false)
        {
            try
            {
                // 执行前调用：检查当前测试用例是否有输入参数需求
                if (isPreExecution)
                {
                    var variables = await _testCaseVariableService.GetByTestCaseId(testCaseId, suiteId);
                    bool hasInVariables = variables != null && variables.Any(v => v.ContractType == VariableContractTypeEnum.In);
                    
                    // 如果有输入参数需求，确保变量池中的值是最新的，并更新变量状态为自动分配
                    if (hasInVariables && variables != null)
                    {
                        foreach (var variable in variables.Where(v => v.ContractType == VariableContractTypeEnum.In))
                        {
                            string value = !string.IsNullOrEmpty(variable.ResolvedValue) ? variable.ResolvedValue : variable.OriginalValue;
                            if (!string.IsNullOrEmpty(value))
                            {
                                // 更新变量状态为自动分配
                                variable.VariableState = YiSha.Enum.AIMCPPlaywright.VariableStateEnum.AutoAssigned;
                                await _testCaseVariableService.SaveForm(variable);
                            }
                            else
                            {
                                // 如果没有值，设置状态为等待输入
                                variable.VariableState = YiSha.Enum.AIMCPPlaywright.VariableStateEnum.WaitingForInput;
                                await _testCaseVariableService.SaveForm(variable);
                            }
                        }
                    }
                }
                
                // 重新生成执行计划，包含更新后的变量值
                // 这样可以确保OutVariables和InVariables都能获取到最新的变量值
                return await GenerateExecutionPlan(suiteId);
            }
            catch (Exception ex)
            {
                // 记录错误日志
                LogHelper.Error("更新执行计划失败", ex);
                // 返回空的执行计划，避免影响整体流程
                return new ExecutionPlan
                {
                    SuiteId = suiteId,
                    ExecutionOrder = new List<TestCaseInfo>(),
                    OutVariables = new List<VariableInfo>(),
                    InVariables = new List<VariableInfo>()
                };
            }
        }
    }



    /// <summary>
    /// 测试用例信息
    /// </summary>
    public class TestCaseInfo
    {
        /// <summary>
        /// 测试用例ID（数值类型，用于数据库操作）
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        
        /// <summary>
        /// 测试用例名称
        /// </summary>
        public string TestCaseName { get; set; }
        
        /// <summary>
        /// 测试用例编号（字符串类型，如 TC001，用于显示）
        /// </summary>
        public string TestId { get; set; }
        
        /// <summary>
        /// Number of test steps in this test case
        /// </summary>
        public int StepCount { get; set; }
        
        /// <summary>
        /// 依赖的测试用例列表（打平的依赖关系）
        /// </summary>
        public List<object> Dependencies { get; set; }
    }



    /// <summary>
    /// 执行计划
    /// </summary>
    public class ExecutionPlan
    {
        /// <summary>
        /// Suite ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
        
        /// <summary>
        /// 执行顺序，按依赖关系排序的测试用例信息列表（打平的结构）
        /// </summary>
        public List<TestCaseInfo> ExecutionOrder { get; set; }
        
        /// <summary>
        /// 输出变量列表，只包含suite中case的out部分
        /// </summary>
        public List<VariableInfo> OutVariables { get; set; }
        
        /// <summary>
        /// 输入变量列表，只包含suite中case的in部分
        /// </summary>
        public List<VariableInfo> InVariables { get; set; }
        
        /// <summary>
        /// 是否存在依赖错误
        /// </summary>
        public bool HasDependencyErrors { get; set; }
        
        /// <summary>
        /// 依赖错误消息
        /// </summary>
        public List<string> DependencyErrorMessages { get; set; }

        /// <summary>
        /// 级联扩展后的测试用例ID列表（包含原始选择的 + 自动引入的依赖）
        /// </summary>
        public List<long> ExpandedCaseIds { get; set; }
    }
    
    /// <summary>
    /// 变量信息
    /// </summary>
    public class VariableInfo
    {
        /// <summary>
        /// 变量名
        /// </summary>
        public string VariableName { get; set; }
        
        /// <summary>
        /// 变量值
        /// </summary>
        public string Value { get; set; }
        
        /// <summary>
        /// 原始值
        /// </summary>
        public string OriginalValue { get; set; }
        
        /// <summary>
        /// 解析后的值
        /// </summary>
        public string ResolvedValue { get; set; }
        
        /// <summary>
        /// 变量来源
        /// </summary>
        public int Source { get; set; }
        
        /// <summary>
        /// 变量来源测试用例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        
        /// <summary>
        /// 变量来源测试用例名称
        /// </summary>
        public string TestCaseName { get; set; }
        
        /// <summary>
        /// 变量状态
        /// </summary>
        public string VariableState { get; set; }
    }

    /// <summary>
    /// 执行结果
    /// </summary>
    public class ExecutionResult
    {
        /// <summary>
        /// 测试用例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        
        /// <summary>
        /// 执行是否成功
        /// </summary>
        public bool Success { get; set; }
        
        /// <summary>
        /// 执行消息
        /// </summary>
        public string Message { get; set; }
        
        /// <summary>
        /// 输出变量列表
        /// </summary>
        public Dictionary<string, string> OutputVariables { get; set; }
    }

    /// <summary>
    /// 全局变量信息
    /// </summary>
    public class GlobalVariableInfo
    {
        public string UserVarName { get; set; }
        public string Value { get; set; }
        public string OriginalValue { get; set; }
        public int Source { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }
        public string TestCaseName { get; set; }
        public int? StepNo { get; set; }
        public string ResolvedValue { get; set; }
    }

    /// <summary>
    /// 变量状态
    /// </summary>
    public class VariableStatus
    {
        /// <summary>
        /// 变量列表，包含所有变量及其值
        /// </summary>
        public Dictionary<string, string> Variables { get; set; }
        
        /// <summary>
        /// 变量数量
        /// </summary>
        public int VariableCount { get; set; }
    }
}