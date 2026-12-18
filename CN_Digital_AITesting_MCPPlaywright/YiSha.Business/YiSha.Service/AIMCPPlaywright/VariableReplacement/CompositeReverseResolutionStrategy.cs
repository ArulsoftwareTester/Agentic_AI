using System;
using System.Collections.Generic;
using System.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    public class CompositeReverseResolutionStrategy
    {
        private readonly BuiltinVariableManager _builtinManager;

        public CompositeReverseResolutionStrategy(BuiltinVariableManager builtinManager)
        {
            _builtinManager = builtinManager;
        }

        public string ReverseUserVariables(string content, List<TestCaseVariableEntity> variables, bool includeResolvedPhase, bool useOriginalValueAsPlaceholder = false)
        {
            if (string.IsNullOrEmpty(content) || variables == null || !variables.Any())
                return content ?? string.Empty;

            var validVariables = variables.Where(v => !string.IsNullOrEmpty(v.UserVarName)).ToList();
            var regexCache = new Dictionary<string, System.Text.RegularExpressions.Regex>();

            var variablesByStep = validVariables
                .Where(v => !string.IsNullOrEmpty(v.OriginalValue))
                .GroupBy(v => v.step_no ?? 0)
                .OrderBy(g => g.Key);

            string result = VariableReplacementHelper.EnhancedVariableReplacement(content, variablesByStep, useOriginalValueAsPlaceholder);

            if (includeResolvedPhase)
            {
                var resolvedVariables = validVariables
                    .Where(v => !string.IsNullOrEmpty(v.OriginalValue)
                             && !string.IsNullOrEmpty(v.ResolvedValue)
                             && v.ResolvedValue != v.OriginalValue)
                    .OrderByDescending(v => v.ResolvedValue.Length)
                    .ToList();

                var usedResolvedValues = new HashSet<string>();
                foreach (var variable in resolvedVariables)
                {
                    string placeholder = $"{{{variable.UserVarName}}}";
                    if (result.Contains(placeholder))
                        continue;
                    if (usedResolvedValues.Contains(variable.ResolvedValue))
                        continue;

                    if (result.Contains(variable.ResolvedValue))
                    {
                        var detectedBuiltinInResolved = _builtinManager.DetectBuiltinVariables(variable.ResolvedValue);
                        if (detectedBuiltinInResolved != null && detectedBuiltinInResolved.Any())
                        {
                            result = VariableReplacementHelper.ReplaceCompositeVariable(
                                result, variable.ResolvedValue, placeholder, _builtinManager, regexCache);
                        }
                        else
                        {
                            result = VariableReplacementHelper.SmartReplaceWithCache(
                                result, variable.ResolvedValue, placeholder, regexCache);
                        }
                        usedResolvedValues.Add(variable.ResolvedValue);
                    }
                }
            }

            return result;
        }

        public string ReverseBuiltinVariables(string content, List<TestCaseVariableEntity> variables, int? stepNo, bool useStepScoping)
        {
            if (string.IsNullOrEmpty(content))
                return content ?? string.Empty;

            var deterministicValueToNameMapping = new Dictionary<string, string>();
            var builtinVarNamesHandledByComposite = new HashSet<string>();
            var regexCache = new Dictionary<string, System.Text.RegularExpressions.Regex>();

            foreach (var builtinVar in _builtinManager.GetAllBuiltinVariables()
                .OrderByDescending(v => v.Name.Length))
            {
                var detectedValues = VariableReplacementHelper.DetectBuiltinVariableValues(content, builtinVar.Name);
                foreach (var detectedValue in detectedValues)
                {
                    bool hasMatchingContract;
                    if (useStepScoping)
                    {
                        hasMatchingContract = variables != null && variables.Any(v =>
                            !string.IsNullOrEmpty(v.OriginalValue) &&
                            v.OriginalValue.Contains($"{{{builtinVar.Name}}}") &&
                            (!stepNo.HasValue || !v.step_no.HasValue || v.step_no.Value == stepNo.Value));
                    }
                    else
                    {
                        hasMatchingContract = variables != null && variables.Any(v =>
                            !string.IsNullOrEmpty(v.OriginalValue) &&
                            v.OriginalValue.Contains($"{{{builtinVar.Name}}}"));
                    }

                    if (hasMatchingContract)
                    {
                        // 两种情况需要跳过 detectedValue：
                        // 1. content 中包含 OriginalValue（ResolvedValue 已被占位符包装），由 ReplaceCompositeVariable 处理
                        // 2. content 中包含 ResolvedValue（ResolvedValue 还没被替换），也需要 ReplaceCompositeVariable 处理
                        bool isPartOfComposite = variables.Any(v =>
                            !string.IsNullOrEmpty(v.OriginalValue) &&
                            v.OriginalValue.Contains($"{{{builtinVar.Name}}}") &&
                            (content.Contains(v.OriginalValue) ||
                             (!string.IsNullOrEmpty(v.ResolvedValue) && content.Contains(v.ResolvedValue))));

                        if (isPartOfComposite && !builtinVarNamesHandledByComposite.Contains(builtinVar.Name))
                        {
                            var compositeVar = variables.First(v =>
                                !string.IsNullOrEmpty(v.OriginalValue) &&
                                v.OriginalValue.Contains($"{{{builtinVar.Name}}}") &&
                                (content.Contains(v.OriginalValue) ||
                                 (!string.IsNullOrEmpty(v.ResolvedValue) && content.Contains(v.ResolvedValue))));

                            string placeholder = $"{{{compositeVar.UserVarName}}}";
                            content = VariableReplacementHelper.ReplaceCompositeVariable(
                                content, compositeVar.OriginalValue, placeholder, _builtinManager, regexCache);
                            builtinVarNamesHandledByComposite.Add(builtinVar.Name);
                            // 不加入 mapping，由 ReplaceCompositeVariable 处理
                            continue;
                        }

                        if (!deterministicValueToNameMapping.ContainsKey(detectedValue))
                        {
                            deterministicValueToNameMapping[detectedValue] = builtinVar.Name;
                        }
                    }
                }
            }

            if (deterministicValueToNameMapping.Any())
            {
                content = _builtinManager.RestoreDeterministicVariablePlaceholders(content, deterministicValueToNameMapping);
            }

            return content;
        }
    }
}
