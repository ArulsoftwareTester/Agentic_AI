using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    public class CompositeResolutionStrategy : IVariableResolutionStrategy
    {
        private readonly Func<string, Dictionary<string, string>, string> _replaceUserVars;

        public CompositeResolutionStrategy(Func<string, Dictionary<string, string>, string> replaceUserVars)
        {
            _replaceUserVars = replaceUserVars;
        }

        public Task<VariableResolutionResult> ResolveAsync(
            string content,
            Dictionary<string, string> userVariables,
            BuiltinVariableManager builtinManager,
            ReplacementOrder order)
        {
            try
            {
                if (order != ReplacementOrder.UserFirstThenBuiltin)
                {
                    LogHelper.Info($"[WARN] CompositeResolutionStrategy ignores order={order}, always uses UserFirstThenBuiltin for composite variables");
                }

                var mapping = new Dictionary<string, string>();
                string result = _replaceUserVars(content, userVariables);
                result = builtinManager.ReplaceDeterministicVariablesAndRecordMapping(result, mapping);

                return Task.FromResult(VariableResolutionResult.Ok(result, mapping));
            }
            catch (Exception ex)
            {
                LogHelper.Error($"CompositeResolutionStrategy failed: {ex.Message}", ex);
                return Task.FromResult(VariableResolutionResult.Fail(ex.Message));
            }
        }

        public ReplacementOrder DetermineOrder(
            Dictionary<string, string> userVariables,
            BuiltinVariableManager builtinManager)
        {
            return ReplacementOrder.UserFirstThenBuiltin;
        }

        public static string ReplaceCompositeInSteps(
            string content,
            List<TestCaseVariableEntity> variables,
            BuiltinVariableManager builtinManager,
            Dictionary<string, System.Text.RegularExpressions.Regex> regexCache)
        {
            if (string.IsNullOrEmpty(content) || variables == null || !variables.Any())
                return content;

            var result = content;
            var allVariables = variables;
            var ovCount = allVariables
                .Where(v => !string.IsNullOrEmpty(v.OriginalValue))
                .GroupBy(v => v.OriginalValue)
                .ToDictionary(g => g.Key, g => g.Count());

            foreach (var variable in allVariables.Where(v => !string.IsNullOrEmpty(v.OriginalValue)))
            {
                string placeholder = $"{{{variable.UserVarName}}}";
                if (!result.Contains(placeholder))
                {
                    var detectedBuiltinVars = builtinManager.DetectBuiltinVariables(variable.OriginalValue);
                    int maxReplacements = ovCount.ContainsKey(variable.OriginalValue) && ovCount[variable.OriginalValue] > 1 ? 1 : 0;

                    if (detectedBuiltinVars != null && detectedBuiltinVars.Any())
                    {
                        result = VariableReplacementHelper.ReplaceCompositeVariable(
                            result, variable.OriginalValue, placeholder, builtinManager, regexCache, maxReplacements);
                    }
                    else
                    {
                        result = VariableReplacementHelper.SmartReplaceWithCache(
                            result, variable.OriginalValue, placeholder, regexCache, maxReplacements);
                    }
                }
            }

            return result;
        }
    }
}
