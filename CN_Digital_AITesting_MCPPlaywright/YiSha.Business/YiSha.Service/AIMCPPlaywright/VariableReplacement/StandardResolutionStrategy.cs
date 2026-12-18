using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    public class StandardResolutionStrategy : IVariableResolutionStrategy
    {
        private readonly Func<string, Dictionary<string, string>, string> _replaceUserVars;

        public StandardResolutionStrategy(Func<string, Dictionary<string, string>, string> replaceUserVars)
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
                var mapping = new Dictionary<string, string>();
                string result;

                if (order == ReplacementOrder.UserFirstThenBuiltin)
                {
                    result = _replaceUserVars(content, userVariables);
                    result = builtinManager.ReplaceDeterministicVariablesAndRecordMapping(result, mapping);
                }
                else
                {
                    string processed = builtinManager.ReplaceDeterministicVariablesAndRecordMapping(content, mapping);
                    result = _replaceUserVars(processed, userVariables);
                }

                return Task.FromResult(VariableResolutionResult.Ok(result, mapping));
            }
            catch (Exception ex)
            {
                LogHelper.Error($"StandardResolutionStrategy failed: {ex.Message}", ex);
                return Task.FromResult(VariableResolutionResult.Fail(ex.Message));
            }
        }

        public ReplacementOrder DetermineOrder(
            Dictionary<string, string> userVariables,
            BuiltinVariableManager builtinManager)
        {
            if (userVariables == null || !userVariables.Any())
                return ReplacementOrder.BuiltinFirstThenUser;

            foreach (var kvp in userVariables)
            {
                if (!string.IsNullOrEmpty(kvp.Value))
                {
                    var detected = builtinManager.DetectBuiltinVariables(kvp.Value);
                    if (detected != null && detected.Any())
                        return ReplacementOrder.UserFirstThenBuiltin;
                }
            }

            return ReplacementOrder.BuiltinFirstThenUser;
        }
    }
}
