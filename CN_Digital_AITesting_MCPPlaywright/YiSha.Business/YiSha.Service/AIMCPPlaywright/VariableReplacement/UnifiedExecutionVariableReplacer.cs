using System;
using System.Collections.Generic;
using System.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    public class UnifiedExecutionVariableReplacer
    {
        private readonly BuiltinVariableManager _builtinManager;

        public UnifiedExecutionVariableReplacer()
        {
            _builtinManager = BuiltinVariableManager.Instance;
        }

        public UnifiedExecutionVariableReplacer(BuiltinVariableManager builtinManager)
        {
            _builtinManager = builtinManager ?? BuiltinVariableManager.Instance;
        }

        public string ReplaceAll(string content, List<TestCaseVariableEntity> variables, string runBatchGuid)
        {
            if (string.IsNullOrEmpty(content))
                return content;

            if (variables == null || !variables.Any())
                return _builtinManager.ReplaceBuiltinVariables(content);

            string result = content;

            var unifiedMap = BuildUnifiedVariableMap(variables, runBatchGuid);

            foreach (var kv in unifiedMap.OrderByDescending(x => x.Key.Length))
            {
                if (result.Contains(kv.Key))
                    result = result.Replace(kv.Key, kv.Value ?? string.Empty);
            }

            // P-Fix-EscapeQuote: 处理 GenPhase Strategy 5 留下的反斜杠转义占位符
            // 场景：GenPhase_TestScript 里 JSON 字符串字面量用反斜杠转义引号，
            // 如 _json.loads('{"value": "\'{timestamp}\'-xxx"}')，OriginalValue 里的 ' 被转义为 \'
            // 此时 OriginalValue={'HQ Job'-{timestamp}} 在脚本里是 \'HQ Job\'-{timestamp}
            // 修复：用转义形式的 key 再扫一遍
            foreach (var kv in unifiedMap.OrderByDescending(x => x.Key.Length))
            {
                string escapedKey = kv.Key.Replace("'", "\\'").Replace("\"", "\\\"");
                if (escapedKey != kv.Key && result.Contains(escapedKey))
                {
                    string escapedValue = (kv.Value ?? string.Empty).Replace("'", "\\'").Replace("\"", "\\\"");
                    result = result.Replace(escapedKey, escapedValue);
                    LogHelper.Info($"[UnifiedReplacer] Escaped-replace: '{TruncateLog(escapedKey)}' → '{TruncateLog(escapedValue)}'");
                }
            }

            result = _builtinManager.ReplaceBuiltinVariables(result);

            return result;
        }

        private Dictionary<string, string> BuildUnifiedVariableMap(
            List<TestCaseVariableEntity> variables, string runBatchGuid)
        {
            var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

            foreach (var variable in variables.Where(v => !string.IsNullOrEmpty(v.UserVarName)))
            {
                string key = GetOriginalPatternKey(variable);
                if (string.IsNullOrEmpty(key)) continue;

                string value = ResolveEffectiveValue(variable, runBatchGuid);
                if (string.IsNullOrEmpty(value)) continue;

                if (!map.ContainsKey(key))
                {
                    map[key] = value;
                    LogHelper.Info($"[UnifiedReplacer] Map: [{variable.ContractType}] '{key}' → '{TruncateLog(value)}' (UserVarName={variable.UserVarName})");
                }
            }

            return map;
        }

        private string ResolveEffectiveValue(TestCaseVariableEntity variable, string runBatchGuid)
        {
            bool batchMatch = string.IsNullOrEmpty(runBatchGuid)
                || string.IsNullOrEmpty(variable.LastRunBatchGuid)
                || variable.LastRunBatchGuid == runBatchGuid;

            if (!string.IsNullOrEmpty(variable.ResolvedValue) && batchMatch)
            {
                if (variable.ContractType == VariableContractTypeEnum.In)
                {
                    return variable.ResolvedValue;
                }

                if (variable.ResolvedValue != $"{{{variable.UserVarName}}}")
                {
                    return variable.ResolvedValue;
                }
            }

            if (variable.ContractType == VariableContractTypeEnum.Out
                && !string.IsNullOrEmpty(variable.OriginalValue))
            {
                string resolved = _builtinManager.ReplaceBuiltinVariables(variable.OriginalValue);

                if (resolved.StartsWith("{") && resolved.EndsWith("}"))
                {
                    string inner = resolved.Substring(1, resolved.Length - 2);
                    if (!inner.Contains("{") && !inner.Contains("}"))
                    {
                        LogHelper.Info($"[UnifiedReplacer] Fallback: [{variable.ContractType}] '{variable.OriginalValue}' → builtin-resolved → '{TruncateLog(inner)}' (UserVarName={variable.UserVarName})");
                        return inner;
                    }
                }
            }

            return null;
        }

        private static string GetOriginalPatternKey(TestCaseVariableEntity variable)
        {
            if (!string.IsNullOrEmpty(variable.OriginalValue))
                return variable.OriginalValue;

            return $"{{{variable.UserVarName}}}";
        }

        private static string TruncateLog(string value)
        {
            if (string.IsNullOrEmpty(value)) return "(empty)";
            return value.Length > 80 ? value.Substring(0, 80) + "..." : value;
        }
    }
}