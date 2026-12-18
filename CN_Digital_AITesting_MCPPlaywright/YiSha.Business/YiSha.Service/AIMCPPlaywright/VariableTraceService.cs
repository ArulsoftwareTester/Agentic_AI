using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright
{
    public class VariableTraceInfo
    {
        public string VariableName { get; set; }
        public VariableTraceProducer Producer { get; set; }
        public List<VariableTraceConsumer> Consumers { get; set; } = new List<VariableTraceConsumer>();
    }

    public class VariableTraceProducer
    {
        public long TestCaseId { get; set; }
        public string TestCaseName { get; set; }
        public int StepNo { get; set; }
        public string McpParamName { get; set; }
    }

    public class VariableTraceConsumer
    {
        public long TestCaseId { get; set; }
        public string TestCaseName { get; set; }
        public int StepNo { get; set; }
        public string McpParamName { get; set; }
    }

    public class VariableTraceService
    {
        private readonly TestCaseVariableService _testCaseVariableService;
        private readonly DependencyResolverService _dependencyResolverService;
        private readonly TestCaseService _testCaseService;

        public VariableTraceService()
        {
            _testCaseVariableService = new TestCaseVariableService();
            _dependencyResolverService = new DependencyResolverService(_testCaseVariableService);
            _testCaseService = new TestCaseService();
        }

        public async Task<List<VariableTraceInfo>> GetVariableTraceAsync(long suiteId)
        {
            try
            {
                var variables = await _testCaseVariableService.GetBySuiteId(suiteId);

                if (variables == null || variables.Count == 0)
                {
                    return new List<VariableTraceInfo>();
                }

                var outVariables = variables
                    .Where(v => v.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(v.UserVarName))
                    .ToList();
                var inVariables = variables
                    .Where(v => v.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(v.UserVarName))
                    .ToList();

                var testCaseOutputs = new Dictionary<long, List<string>>();
                foreach (var outVar in outVariables)
                {
                    if (!testCaseOutputs.ContainsKey(outVar.TestCaseId))
                    {
                        testCaseOutputs[outVar.TestCaseId] = new List<string>();
                    }
                    testCaseOutputs[outVar.TestCaseId].Add(outVar.UserVarName);
                }

                var variableToTestCasesMap = _dependencyResolverService.BuildVariableToTestCasesMap(testCaseOutputs);

                var testCaseCache = new Dictionary<long, TestCaseEntity>();
                var result = new List<VariableTraceInfo>();

                foreach (var kvp in variableToTestCasesMap)
                {
                    var variableName = kvp.Key;

                    var traceInfo = new VariableTraceInfo
                    {
                        VariableName = variableName
                    };

                    var producerVar = outVariables.FirstOrDefault(v => v.UserVarName == variableName);
                    if (producerVar != null)
                    {
                        var testCase = await GetTestCaseAsync(testCaseCache, producerVar.TestCaseId);
                        traceInfo.Producer = new VariableTraceProducer
                        {
                            TestCaseId = producerVar.TestCaseId,
                            TestCaseName = testCase?.TestName ?? string.Empty,
                            StepNo = producerVar.step_no ?? 0,
                            McpParamName = producerVar.McpParamName ?? string.Empty
                        };
                    }

                    var consumerVars = inVariables.Where(v => v.UserVarName == variableName).ToList();
                    foreach (var consumerVar in consumerVars)
                    {
                        var testCase = await GetTestCaseAsync(testCaseCache, consumerVar.TestCaseId);
                        traceInfo.Consumers.Add(new VariableTraceConsumer
                        {
                            TestCaseId = consumerVar.TestCaseId,
                            TestCaseName = testCase?.TestName ?? string.Empty,
                            StepNo = consumerVar.step_no ?? 0,
                            McpParamName = consumerVar.McpParamName ?? string.Empty
                        });
                    }

                    result.Add(traceInfo);
                }

                var mappedVariableNames = new HashSet<string>(variableToTestCasesMap.Keys, StringComparer.OrdinalIgnoreCase);
                var orphanInVariables = inVariables.Where(v => !mappedVariableNames.Contains(v.UserVarName)).ToList();

                foreach (var group in orphanInVariables.GroupBy(v => v.UserVarName))
                {
                    var traceInfo = new VariableTraceInfo
                    {
                        VariableName = group.Key
                    };

                    foreach (var consumerVar in group)
                    {
                        var testCase = await GetTestCaseAsync(testCaseCache, consumerVar.TestCaseId);
                        traceInfo.Consumers.Add(new VariableTraceConsumer
                        {
                            TestCaseId = consumerVar.TestCaseId,
                            TestCaseName = testCase?.TestName ?? string.Empty,
                            StepNo = consumerVar.step_no ?? 0,
                            McpParamName = consumerVar.McpParamName ?? string.Empty
                        });
                    }

                    result.Add(traceInfo);
                }

                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"GetVariableTraceAsync failed, SuiteId: {suiteId}", ex);
                throw;
            }
        }

        private async Task<TestCaseEntity> GetTestCaseAsync(Dictionary<long, TestCaseEntity> cache, long testCaseId)
        {
            if (cache.TryGetValue(testCaseId, out var cached))
            {
                return cached;
            }

            var testCase = await _testCaseService.GetEntity(testCaseId);
            cache[testCaseId] = testCase;
            return testCase;
        }
    }
}
