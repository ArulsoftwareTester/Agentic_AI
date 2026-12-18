using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;

namespace YiSha.Service.AIMCPPlaywright
{
    public class VariableDependencyGraphService : RepositoryFactory
    {
        public async Task<VariableDependencyGraphDTO> GetDependencyGraphAsync(long suiteId)
        {
            var result = new VariableDependencyGraphDTO();

            var allVariables = await this.BaseRepository().FindList<TestCaseVariableEntity>(
                v => v.SuiteId == suiteId);
            var variableList = allVariables?.ToList() ?? new List<TestCaseVariableEntity>();

            if (!variableList.Any())
            {
                return result;
            }

            var testCaseIds = variableList
                .Select(v => v.TestCaseId)
                .Distinct()
                .ToList();

            var testCaseNames = await LoadTestCaseNamesAsync(testCaseIds);

            var outVariables = variableList
                .Where(v => v.ContractType == VariableContractTypeEnum.Out)
                .ToList();

            var inVariables = variableList
                .Where(v => v.ContractType == VariableContractTypeEnum.In)
                .ToList();

            var outVarLookup = outVariables
                .GroupBy(v => v.UserVarName, StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g => g.Key, g => g.First(), StringComparer.OrdinalIgnoreCase);

            var inVarGroups = inVariables
                .GroupBy(v => v.UserVarName, StringComparer.OrdinalIgnoreCase);

            var consumedByLookup = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
            foreach (var inGroup in inVarGroups)
            {
                var varName = inGroup.Key;
                if (outVarLookup.TryGetValue(varName, out var outVar))
                {
                    var producerId = outVar.TestCaseId.ToString();
                    if (!consumedByLookup.ContainsKey(producerId))
                    {
                        consumedByLookup[producerId] = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    }
                    foreach (var inVar in inGroup)
                    {
                        consumedByLookup[producerId].Add(inVar.TestCaseId.ToString());
                    }
                }
            }

            var dependsOnLookup = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
            foreach (var inVar in inVariables)
            {
                if (outVarLookup.TryGetValue(inVar.UserVarName, out var outVar))
                {
                    var consumerId = inVar.TestCaseId.ToString();
                    if (!dependsOnLookup.ContainsKey(consumerId))
                    {
                        dependsOnLookup[consumerId] = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    }
                    dependsOnLookup[consumerId].Add(outVar.TestCaseId.ToString());
                }
            }

            foreach (var testCaseId in testCaseIds)
            {
                var tcIdStr = testCaseId.ToString();
                var node = new TestCaseDependencyNode
                {
                    TestCaseId = tcIdStr,
                    TestCaseName = testCaseNames.TryGetValue(tcIdStr, out var name) ? name : string.Empty,
                    OutVariables = BuildVariableEdges(outVariables.Where(v => v.TestCaseId == testCaseId), outVarLookup),
                    InVariables = BuildInVariableEdges(inVariables.Where(v => v.TestCaseId == testCaseId), outVarLookup),
                    DependsOn = dependsOnLookup.TryGetValue(tcIdStr, out var deps)
                        ? deps.ToList()
                        : new List<string>(),
                    ConsumedBy = consumedByLookup.TryGetValue(tcIdStr, out var consumers)
                        ? consumers.ToList()
                        : new List<string>()
                };

                result.TestCases.Add(node);
            }

            return result;
        }

        private List<VariableEdgeInfo> BuildVariableEdges(
            IEnumerable<TestCaseVariableEntity> variables,
            Dictionary<string, TestCaseVariableEntity> outVarLookup)
        {
            return variables.Select(v => new VariableEdgeInfo
            {
                UserVarName = v.UserVarName,
                ResolvedValue = v.ResolvedValue,
                SourceTestCaseId = v.TestCaseId.ToString()
            }).ToList();
        }

        private List<VariableEdgeInfo> BuildInVariableEdges(
            IEnumerable<TestCaseVariableEntity> variables,
            Dictionary<string, TestCaseVariableEntity> outVarLookup)
        {
            return variables.Select(v =>
            {
                string sourceTestCaseId = null;
                if (outVarLookup.TryGetValue(v.UserVarName, out var outVar))
                {
                    sourceTestCaseId = outVar.TestCaseId.ToString();
                }
                return new VariableEdgeInfo
                {
                    UserVarName = v.UserVarName,
                    ResolvedValue = v.ResolvedValue,
                    SourceTestCaseId = sourceTestCaseId
                };
            }).ToList();
        }

        private async Task<Dictionary<string, string>> LoadTestCaseNamesAsync(List<long> testCaseIds)
        {
            var names = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (var id in testCaseIds)
            {
                var entity = await this.BaseRepository().FindEntity<TestCaseEntity>(id);
                if (entity != null)
                {
                    names[id.ToString()] = entity.TestName ?? string.Empty;
                }
            }
            return names;
        }
    }
}
