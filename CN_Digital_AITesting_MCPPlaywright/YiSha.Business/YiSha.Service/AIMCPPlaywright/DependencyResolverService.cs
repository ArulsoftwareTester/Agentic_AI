using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;
using Newtonsoft.Json;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 依赖解析结果
    /// </summary>
    public class DependencyResolveResult
    {
        public List<long> ExecutionOrder { get; set; }
        
        public List<DependencyInfo> Dependencies { get; set; }

        public bool HasCircularDependency { get; set; }

        public string CyclePath { get; set; }
    }

    /// <summary>
    /// 依赖关系信息
    /// </summary>
    public class DependencyInfo
    {
        /// <summary>
        /// 当前测试用例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        
        /// <summary>
        /// 当前测试用例名称
        /// </summary>
        public string TestCaseName { get; set; }
        
        /// <summary>
        /// 当前测试用例编号
        /// </summary>
        public string TestId { get; set; }
        
        /// <summary>
        /// 依赖的测试用例列表（谁依赖谁）
        /// </summary>
        public List<DependencyItem> Dependencies { get; set; }
    }

    /// <summary>
    /// 依赖项
    /// </summary>
    public class DependencyItem
    {
        /// <summary>
        /// 依赖的测试用例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        
        /// <summary>
        /// 依赖的测试用例名称
        /// </summary>
        public string TestCaseName { get; set; }
        
        /// <summary>
        /// 依赖的测试用例编号
        /// </summary>
        public string TestId { get; set; }
        
        /// <summary>
        /// 依赖的变量名
        /// </summary>
        public string VariableName { get; set; }
    }

    /// <summary>
    /// 依赖解析服务
    /// </summary>
    public class DependencyResolverService
    {
        private readonly TestCaseVariableService _testCaseVariableService;
        private static readonly ConcurrentDictionary<long, DependencyResolveResult> _cache = new ConcurrentDictionary<long, DependencyResolveResult>();
        private static readonly ConcurrentDictionary<long, DateTime> _cacheTimestamps = new ConcurrentDictionary<long, DateTime>();
        private static readonly ConcurrentQueue<long> _insertionOrder = new ConcurrentQueue<long>();
        private const int MAX_CACHE_SIZE = 100;
        private static readonly TimeSpan CACHE_EXPIRATION = TimeSpan.FromMinutes(30);

        /// <summary>
        /// 构造函数
        /// </summary>
        public DependencyResolverService(TestCaseVariableService testCaseVariableService)
        {
            _testCaseVariableService = testCaseVariableService ?? throw new ArgumentNullException(nameof(testCaseVariableService));
        }

        /// <summary>
        /// 解析依赖并生成执行顺序
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>依赖解析结果</returns>
        /// <remarks>
        /// 功能说明：根据测试用例之间的变量依赖关系，生成最优执行顺序和依赖关系
        /// 实现步骤：
        /// 1. 构建依赖图和入度表
        /// 2. 分析每个测试用例的输入参数，查找依赖关系
        /// 3. 使用拓扑排序算法生成执行顺序
        /// 4. 检查是否存在循环依赖
        /// 输入：
        /// - suiteId：Suite的ID
        /// 输出：
        /// - DependencyResolveResult对象，包含执行顺序和依赖关系
        /// 异常：
        /// - 存在循环依赖时，抛出异常
        /// </remarks>
        public async Task<DependencyResolveResult> ResolveDependencies(long suiteId)
        {
            try
            {
                // 检查缓存
                if (_cache.TryGetValue(suiteId, out var cachedResult) && _cacheTimestamps.TryGetValue(suiteId, out var cacheTime))
                {
                    if (DateTime.UtcNow - cacheTime < CACHE_EXPIRATION)
                    {
                        return cachedResult;
                    }
                    _cache.TryRemove(suiteId, out _);
                    _cacheTimestamps.TryRemove(suiteId, out _);
                }

                // 构建依赖图
                var (dependencyGraph, inDegree, testCaseOutputs, testCaseIds, variables) = await BuildDependencyGraph(suiteId);

                // 构建变量到测试用例的反向映射，提高查找效率
                var variableToTestCasesMap = BuildVariableToTestCasesMap(testCaseOutputs);

                // 存储依赖关系详情：TestCaseId -> 依赖的测试用例及其变量
                var dependencyDetails = InitializeDependencyDetails(testCaseIds);

                // 分析依赖关系
                await AnalyzeDependencies(testCaseIds, variables, variableToTestCasesMap, dependencyGraph, inDegree, dependencyDetails);

                var (executionOrder, hasCircular, cyclePath) = PerformTopologicalSort(suiteId, dependencyGraph, inDegree, testCaseIds);

                var dependencyList = BuildDependencyList(testCaseIds, dependencyDetails);

                var result = new DependencyResolveResult
                {
                    ExecutionOrder = executionOrder,
                    Dependencies = dependencyList,
                    HasCircularDependency = hasCircular,
                    CyclePath = cyclePath
                };

                // 缓存结果
                _cache[suiteId] = result;
                _cacheTimestamps[suiteId] = DateTime.UtcNow;
                _insertionOrder.Enqueue(suiteId);

                if (_cache.Count > MAX_CACHE_SIZE)
                {
                    while (_cache.Count > MAX_CACHE_SIZE && _insertionOrder.TryDequeue(out var oldestKey))
                    {
                        _cache.TryRemove(oldestKey, out _);
                        _cacheTimestamps.TryRemove(oldestKey, out _);
                    }
                }

                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"解析依赖失败，SuiteId: {suiteId}", ex);
                throw;
            }
        }

        /// <summary>
        /// 构建依赖图
        /// </summary>
        /// <param name="suiteId">Suite ID</param>
        /// <returns>依赖图、入度表、测试用例输出参数、测试用例ID列表、变量列表</returns>
        private async Task<(Dictionary<long, List<long>>, Dictionary<long, int>, Dictionary<long, List<string>>, List<long>, List<TestCaseVariableEntity>)> BuildDependencyGraph(long suiteId)
        {
            var dependencyGraph = new Dictionary<long, List<long>>();
            var inDegree = new Dictionary<long, int>();
            var testCaseOutputs = new Dictionary<long, List<string>>();

            // 从TestCaseVariableEntity中获取所有变量
            var variables = await _testCaseVariableService.GetBySuiteId(suiteId);
            
            LogHelper.Info($"[DependencyResolver] SuiteId={suiteId}, total variables loaded: {variables.Count}");

            // 初始化依赖图和Out参数映射
            var testCaseIds = variables.Select(v => v.TestCaseId).Distinct().ToList();
            foreach (var testCaseId in testCaseIds)
            {
                dependencyGraph[testCaseId] = new List<long>();
                inDegree[testCaseId] = 0;
                testCaseOutputs[testCaseId] = new List<string>();
            }

            // 收集每个测试用例的Out参数
            foreach (var variable in variables)
            {
                if (variable.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(variable.UserVarName))
                {
                    testCaseOutputs[variable.TestCaseId].Add(variable.UserVarName);
                    LogHelper.Info($"[DependencyResolver] Out param: TestCaseId={variable.TestCaseId}, UserVarName='{variable.UserVarName}'");
                }
            }

            foreach (var kvp in testCaseOutputs)
            {
                LogHelper.Info($"[DependencyResolver] TestCaseId={kvp.Key} has {kvp.Value.Count} Out params: [{string.Join(", ", kvp.Value)}]");
            }

            return (dependencyGraph, inDegree, testCaseOutputs, testCaseIds, variables);
        }

        /// <summary>
        /// 构建变量到测试用例的反向映射
        /// </summary>
        /// <param name="testCaseOutputs">测试用例输出参数</param>
        /// <returns>变量到测试用例的映射</returns>
        public Dictionary<string, List<long>> BuildVariableToTestCasesMap(Dictionary<long, List<string>> testCaseOutputs)
        {
            var variableToTestCasesMap = new Dictionary<string, List<long>>();

            foreach (var kvp in testCaseOutputs)
            {
                long testCaseId = kvp.Key;
                foreach (var variableName in kvp.Value)
                {
                    if (!variableToTestCasesMap.ContainsKey(variableName))
                    {
                        variableToTestCasesMap[variableName] = new List<long>();
                    }
                    variableToTestCasesMap[variableName].Add(testCaseId);
                }
            }

            return variableToTestCasesMap;
        }

        /// <summary>
        /// 初始化依赖详情
        /// </summary>
        /// <param name="testCaseIds">测试用例ID列表</param>
        /// <returns>依赖详情字典</returns>
        private Dictionary<long, List<DependencyItem>> InitializeDependencyDetails(List<long> testCaseIds)
        {
            var dependencyDetails = new Dictionary<long, List<DependencyItem>>();
            foreach (var testCaseId in testCaseIds)
            {
                dependencyDetails[testCaseId] = new List<DependencyItem>();
            }
            return dependencyDetails;
        }

        /// <summary>
        /// 分析依赖关系
        /// </summary>
        /// <param name="testCaseIds">测试用例ID列表</param>
        /// <param name="variables">变量列表</param>
        /// <param name="variableToTestCasesMap">变量到测试用例的映射</param>
        /// <param name="dependencyGraph">依赖图</param>
        /// <param name="inDegree">入度表</param>
        /// <param name="dependencyDetails">依赖详情</param>
        private async Task AnalyzeDependencies(
            List<long> testCaseIds,
            List<TestCaseVariableEntity> variables,
            Dictionary<string, List<long>> variableToTestCasesMap,
            Dictionary<long, List<long>> dependencyGraph,
            Dictionary<long, int> inDegree,
            Dictionary<long, List<DependencyItem>> dependencyDetails)
        {
            // 记录变量到测试用例的映射
            LogHelper.Info($"[DependencyResolver] variableToTestCasesMap entries: {variableToTestCasesMap.Count}");
            foreach (var kvp in variableToTestCasesMap)
            {
                LogHelper.Info($"[DependencyResolver] Variable '{kvp.Key}' provided by TestCaseIds: [{string.Join(", ", kvp.Value)}]");
            }

            foreach (var testCaseId in testCaseIds)
            {
                var inVariables = variables.Where(v => v.TestCaseId == testCaseId && v.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(v.OriginalValue)).ToList();

                LogHelper.Info($"[DependencyResolver] TestCaseId={testCaseId} has {inVariables.Count} In variables with OriginalValue");

                var dependencies = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var inVar in inVariables)
                {
                    if (!string.IsNullOrEmpty(inVar.UserVarName))
                    {
                        dependencies.Add(inVar.UserVarName);
                        LogHelper.Info($"[DependencyResolver] TestCaseId={testCaseId} In param: UserVarName='{inVar.UserVarName}', OriginalValue='{inVar.OriginalValue}'");
                    }

                    string originalValue = inVar.OriginalValue ?? string.Empty;
                    originalValue = originalValue.Replace("{{", "").Replace("}}", "");
                    var matches = Regex.Matches(originalValue, @"\{([^}]+)\}");
                    foreach (Match match in matches)
                    {
                        dependencies.Add(match.Groups[1].Value);
                        LogHelper.Info($"[DependencyResolver] TestCaseId={testCaseId} extracted variable ref from OriginalValue: '{match.Groups[1].Value}'");
                    }
                }
                
                LogHelper.Info($"[DependencyResolver] TestCaseId={testCaseId} resolved dependencies: [{string.Join(", ", dependencies)}]");

                foreach (var dependency in dependencies)
                {
                    if (variableToTestCasesMap.TryGetValue(dependency, out var providerTestCases))
                    {
                        foreach (var providerTestCaseId in providerTestCases)
                        {
                            if (providerTestCaseId != testCaseId)
                            {
                                if (!dependencyGraph[providerTestCaseId].Contains(testCaseId))
                                {
                                    dependencyGraph[providerTestCaseId].Add(testCaseId);
                                    inDegree[testCaseId]++;
                                }
                                
                                dependencyDetails[testCaseId].Add(new DependencyItem
                                {
                                    TestCaseId = providerTestCaseId,
                                    TestCaseName = string.Empty,
                                    TestId = string.Empty,
                                    VariableName = dependency
                                });

                                LogHelper.Info($"[DependencyResolver] Dependency found: TestCaseId={testCaseId} depends on TestCaseId={providerTestCaseId} via variable '{dependency}'");
                            }
                        }
                    }
                    else
                    {
                        LogHelper.Warn($"[DependencyResolver] TestCaseId={testCaseId} references variable '{dependency}' but NO provider found in Out params!");
                    }
                }
            }
        }

        /// <summary>
        /// 执行拓扑排序
        /// </summary>
        /// <param name="dependencyGraph">依赖图</param>
        /// <param name="inDegree">入度表</param>
        /// <param name="testCaseIds">测试用例ID列表</param>
        /// <returns>执行顺序</returns>
        private (List<long> ExecutionOrder, bool HasCircular, string CyclePath) PerformTopologicalSort(long suiteId, Dictionary<long, List<long>> dependencyGraph, Dictionary<long, int> inDegree, List<long> testCaseIds)
        {
            var executionOrder = new List<long>();
            var queue = new Queue<long>();

            foreach (var node in inDegree)
            {
                if (node.Value == 0)
                {
                    queue.Enqueue(node.Key);
                }
            }

            while (queue.Count > 0)
            {
                long current = queue.Dequeue();
                executionOrder.Add(current);

                if (dependencyGraph.ContainsKey(current))
                {
                    foreach (long neighbor in dependencyGraph[current])
                    {
                        inDegree[neighbor]--;
                        if (inDegree[neighbor] == 0)
                        {
                            queue.Enqueue(neighbor);
                        }
                    }
                }
            }

            bool hasCircular = false;
            string cyclePath = null;

            if (executionOrder.Count != testCaseIds.Count)
            {
                hasCircular = true;
                var unprocessed = testCaseIds.Where(id => !executionOrder.Contains(id)).ToList();
                cyclePath = string.Join(" -> ", unprocessed.Select(id => id.ToString()));
                int cycleBreakCount = 0;

                while (executionOrder.Count < testCaseIds.Count && unprocessed.Count > 0)
                {
                    var minInDegreeNode = unprocessed.OrderBy(id => inDegree[id]).First();

                    foreach (var entry in dependencyGraph.ToList())
                    {
                        if (entry.Value.Contains(minInDegreeNode))
                        {
                            dependencyGraph[entry.Key].Remove(minInDegreeNode);
                            inDegree[minInDegreeNode]--;
                            break;
                        }
                    }

                    if (inDegree[minInDegreeNode] == 0)
                    {
                        queue.Enqueue(minInDegreeNode);
                        while (queue.Count > 0)
                        {
                            long current = queue.Dequeue();
                            if (executionOrder.Contains(current)) continue;
                            executionOrder.Add(current);
                            unprocessed.Remove(current);
                            if (dependencyGraph.ContainsKey(current))
                            {
                                foreach (long neighbor in dependencyGraph[current])
                                {
                                    inDegree[neighbor]--;
                                    if (inDegree[neighbor] == 0 && !executionOrder.Contains(neighbor))
                                    {
                                        queue.Enqueue(neighbor);
                                    }
                                }
                            }
                        }
                    }

                    cycleBreakCount++;
                    if (cycleBreakCount > unprocessed.Count + 1)
                    {
                        LogHelper.Error($"Failed to resolve circular dependency after {cycleBreakCount} attempts");
                        break;
                    }
                }

                LogHelper.Warn($"Circular dependency detected in suite, broke {cycleBreakCount} cycle edge(s) to continue execution");

                var debugEntry = YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.CircularDependency(
                    cyclePath: cyclePath,
                    suggestion: "Remove one of the variable dependencies in the cycle to break the circular reference."
                );
                var categoryInt = int.TryParse(debugEntry.Category, out int catVal)
                    ? catVal
                    : (int)System.Enum.Parse<YiSha.Enum.AIMCPPlaywright.DebugInfoCategory>(debugEntry.Category);
                var capturedSuiteId = suiteId;
                _ = System.Threading.Tasks.Task.Run(async () =>
                {
                    try 
                    { 
                        var debugEntity = new YiSha.Entity.AIMCPPlaywright.DebugInfoEntity
                        {
                            SuiteId = capturedSuiteId,
                            TestCaseId = debugEntry.TestCaseId,
                            TestCaseName = debugEntry.TestCaseName,
                            StepNo = debugEntry.StepNo,
                            Category = categoryInt,
                            Message = debugEntry.Message,
                            Detail = debugEntry.Detail,
                            ExpectedValue = debugEntry.ExpectedValue,
                            ActualValue = debugEntry.ActualValue,
                            ProviderTestCaseName = debugEntry.ProviderTestCaseName,
                            ProviderStepNo = debugEntry.ProviderStepNo,
                            Suggestion = debugEntry.Suggestion,
                            StackTrace = debugEntry.StackTrace,
                            RunGuid = null,
                            IsRead = false
                        };
                        await debugEntity.Create();
                        await new DebugInfoService().SaveForm(debugEntity);
                    }
                    catch (System.Exception ex) { LogHelper.Error($"DebugInfo save failed for circular dependency: SuiteId={capturedSuiteId}, Error={ex.Message}"); }
                });
            }

            return (executionOrder, hasCircular, cyclePath);
        }

        /// <summary>
        /// 构建依赖关系列表
        /// </summary>
        /// <param name="testCaseIds">测试用例ID列表</param>
        /// <param name="dependencyDetails">依赖详情</param>
        /// <returns>依赖关系列表</returns>
        private List<DependencyInfo> BuildDependencyList(List<long> testCaseIds, Dictionary<long, List<DependencyItem>> dependencyDetails)
        {
            var dependencyList = new List<DependencyInfo>();
            foreach (var testCaseId in testCaseIds)
            {
                dependencyList.Add(new DependencyInfo
                {
                    TestCaseId = testCaseId,
                    TestCaseName = string.Empty, // 名称将在Controller层通过测试用例服务获取
                    TestId = string.Empty, // 测试用例编号将在Controller层通过测试用例服务获取
                    Dependencies = dependencyDetails[testCaseId]
                });
            }
            return dependencyList;
        }

        /// <summary>
        /// 清除缓存
        /// </summary>
        /// <param name="suiteId">Suite ID，为null时清除所有缓存</param>
        public void ClearCache(long? suiteId = null)
        {
            if (suiteId.HasValue)
            {
                _cache.TryRemove(suiteId.Value, out _);
                _cacheTimestamps.TryRemove(suiteId.Value, out _);
            }
            else
            {
                _cache.Clear();
                _cacheTimestamps.Clear();
                while (_insertionOrder.TryDequeue(out _)) { }
            }
        }

        public async Task<(bool HasCircular, string CyclePath)> DetectCircularDependencyAsync(long suiteId)
        {
            var result = await ResolveDependencies(suiteId);
            return (result.HasCircularDependency, result.CyclePath);
        }

        /// <summary>
        /// 分析测试用例的变量依赖
        /// </summary>
        /// <param name="testCase">测试用例</param>
        /// <returns>依赖的变量列表</returns>
        /// <remarks>
        /// 功能说明：分析测试用例的输入参数，识别其依赖的变量
        /// 实现步骤：
        /// 1. 解析测试用例的输入参数
        /// 2. 识别参数中的变量引用
        /// 3. 收集所有依赖的变量名
        /// 输入：
        /// - testCase：测试用例对象
        /// 输出：
        /// - 依赖的变量列表，包含所有被引用的变量名
        /// </remarks>
        public async Task<List<string>> AnalyzeVariableDependencies(TestCaseEntity testCase)
        {
            try
            {
                List<string> dependencies = new List<string>();
                
                // 从TestCaseVariableEntity中获取In参数，作为依赖
                var variables = await _testCaseVariableService.GetByTestCaseId(testCase.Id.Value);
                if (variables != null)
                {
                    foreach (var variable in variables)
                    {
                        if (variable.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(variable.UserVarName))
                        {
                            dependencies.Add(variable.UserVarName);
                        }
                    }
                }
                
                return dependencies;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"分析测试用例变量依赖失败，TestCaseId: {testCase.Id}", ex);
                return new List<string>();
            }
        }
    }
}