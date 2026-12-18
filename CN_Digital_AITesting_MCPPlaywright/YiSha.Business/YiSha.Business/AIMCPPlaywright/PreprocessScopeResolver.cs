using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    public class CascadeStep
    {
        public int Iteration { get; set; }
        public long TriggerCaseId { get; set; }
        public string TriggerVarName { get; set; }
        public string RequiredVarName { get; set; }
        public long AddedCaseId { get; set; }
        public string Reason { get; set; }
    }

    public class PreprocessScopeResult
    {
        public List<long> ResolvedScope { get; set; } = new List<long>();
        public List<long> InitialCaseIds { get; set; } = new List<long>();
        public List<CascadeStep> CascadeChain { get; set; } = new List<CascadeStep>();
        public List<UnresolvedVariable> UnresolvedInVariables { get; set; } = new List<UnresolvedVariable>();
        public bool HasUnresolved { get; set; }
        public int TotalCasesInScope { get; set; }
        public int AddedByCascade { get; set; }
        public List<TestCaseVariableEntity> AllVariables { get; set; } = new List<TestCaseVariableEntity>();
    }

    public class PreprocessScopeResolver
    {
        private readonly TestCaseVariableService _variableService;
        private readonly BuiltinVariableManager _builtinManager;

        public PreprocessScopeResolver(TestCaseVariableService variableService, BuiltinVariableManager builtinManager)
        {
            _variableService = variableService ?? throw new ArgumentNullException(nameof(variableService));
            _builtinManager = builtinManager ?? throw new ArgumentNullException(nameof(builtinManager));
        }

        public async Task<PreprocessScopeResult> ResolvePreprocessScopeAsync(
            List<long> initialTestCaseIds, long suiteId)
        {
            if (suiteId <= 0)
            {
                LogHelper.Warn($"[PreprocessScopeResolver] Invalid SuiteId={suiteId}, returning empty scope.");
                return new PreprocessScopeResult
                {
                    ResolvedScope = new List<long>(initialTestCaseIds),
                    AllVariables = new List<TestCaseVariableEntity>(),
                    CascadeChain = new List<CascadeStep>(),
                    AddedByCascade = 0
                };
            }

            var scope = new HashSet<long>(initialTestCaseIds);
            var cascadeChain = new List<CascadeStep>();
            var unresolvedInVars = new List<UnresolvedVariable>();

            var allVariables = await _variableService.GetBySuiteId(suiteId);

            var outVarToCase = allVariables
                .Where(v => v.ContractType == VariableContractTypeEnum.Out && !string.IsNullOrEmpty(v.UserVarName))
                .GroupBy(v => v.UserVarName, StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g => g.Key, g => g.Select(v => v.TestCaseId).Distinct().ToList(), StringComparer.OrdinalIgnoreCase);

            bool expanded;
            int iteration = 0;
            const int MAX_ITERATIONS = 20;
            do
            {
                expanded = false;
                iteration++;

                if (iteration > MAX_ITERATIONS)
                {
                    LogHelper.Warn($"[PreprocessScopeResolver] Max iterations ({MAX_ITERATIONS}) reached, " +
                                   $"possible circular dependency. SuiteId={suiteId}");
                    break;
                }

                var inVars = allVariables
                    .Where(v => scope.Contains(v.TestCaseId)
                             && v.ContractType == VariableContractTypeEnum.In
                             && !string.IsNullOrEmpty(v.OriginalValue))
                    .ToList();

                foreach (var inVar in inVars)
                {
                    var lookupNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

                    if (!string.IsNullOrEmpty(inVar.UserVarName))
                    {
                        lookupNames.Add(inVar.UserVarName);
                    }

                    string originalValue = inVar.OriginalValue ?? string.Empty;
                    originalValue = VariablePlaceholderConstants.EscapeDoubleBraces(originalValue);
                    var matches = Regex.Matches(originalValue, @"\{([^}]+)\}");
                    foreach (Match match in matches)
                    {
                        string varName = match.Groups[1].Value;
                        if (!_builtinManager.IsBuiltinVariable(varName))
                        {
                            lookupNames.Add(varName);
                        }
                    }

                    foreach (string varName in lookupNames)
                    {
                        if (outVarToCase.TryGetValue(varName, out var providerCaseIds))
                        {
                            foreach (var providerCaseId in providerCaseIds)
                            {
                                if (!scope.Contains(providerCaseId))
                                {
                                    scope.Add(providerCaseId);
                                    expanded = true;
                                    cascadeChain.Add(new CascadeStep
                                    {
                                        Iteration = iteration,
                                        TriggerCaseId = inVar.TestCaseId,
                                        TriggerVarName = inVar.UserVarName,
                                        RequiredVarName = varName,
                                        AddedCaseId = providerCaseId,
                                        Reason = $"In variable '{{{varName}}}' requires Out from Case {providerCaseId}"
                                    });
                                    LogHelper.Info($"[PreprocessScopeResolver] Cascade: Case {inVar.TestCaseId} " +
                                                   $"In variable '{{{varName}}}' → added Case {providerCaseId} (iteration {iteration})");
                                }
                            }
                        }
                        else
                        {
                            if (!unresolvedInVars.Any(u =>
                                u.TestCaseId == inVar.TestCaseId && u.RequiredVarName == varName))
                            {
                                unresolvedInVars.Add(new UnresolvedVariable
                                {
                                    TestCaseId = inVar.TestCaseId,
                                    UserVarName = inVar.UserVarName,
                                    RequiredVarName = varName,
                                    Reason = $"No Out variable '{{{varName}}}' found in Suite {suiteId}"
                                });
                                LogHelper.Warn($"[PreprocessScopeResolver] Unresolved: Case {inVar.TestCaseId} " +
                                               $"In variable '{{{varName}}}' has no Out provider in Suite {suiteId}");
                            }
                        }
                    }
                }
            } while (expanded);

            var result = new PreprocessScopeResult
            {
                ResolvedScope = scope.ToList(),
                InitialCaseIds = initialTestCaseIds.ToList(),
                CascadeChain = cascadeChain,
                UnresolvedInVariables = unresolvedInVars,
                HasUnresolved = unresolvedInVars.Any(),
                TotalCasesInScope = scope.Count,
                AddedByCascade = scope.Count - initialTestCaseIds.Count,
                AllVariables = allVariables
            };

            LogHelper.Info($"[PreprocessScopeResolver] Result: Initial={initialTestCaseIds.Count}, " +
                           $"Total={result.TotalCasesInScope}, AddedByCascade={result.AddedByCascade}, " +
                           $"Unresolved={unresolvedInVars.Count}");

            return result;
        }
    }
}
