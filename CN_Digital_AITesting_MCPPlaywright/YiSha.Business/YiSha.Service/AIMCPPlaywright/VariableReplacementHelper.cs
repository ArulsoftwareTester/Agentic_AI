using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System;
using System.Text;
using YiSha.Util;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 变量替换助手类
    /// </summary>
    public class VariableReplacementHelper
    {
        /// <summary>
        /// 替换变量占位符
        /// </summary>
        /// <param name="content">要替换的内容</param>
        /// <param name="variables">变量字典，key为变量名，value为变量值</param>
        /// <param name="keepBraces">是否保持大括号格式</param>
        /// <returns>替换后的内容</returns>
        public static string ReplaceVariables(string content, Dictionary<string, string> variables, bool keepBraces = false)
        {
            if (string.IsNullOrEmpty(content) || variables == null || !variables.Any())
            {
                return content;
            }

            try
            {
                string result = content;
                foreach (var kvp in variables)
                {
                    string variableName = kvp.Key;
                    string variableValue = kvp.Value ?? string.Empty;
                    string placeholder = $"{{{variableName}}}";
                    
                    if (result.Contains(placeholder))
                    {
                        string replacement = keepBraces ? $"{{{variableValue}}}" : variableValue;
                        result = result.Replace(placeholder, replacement);
                    }
                    else
                    {
                        string fuzzyPrefix = $"{{{variableName} ";
                        int fuzzyIdx = result.IndexOf(fuzzyPrefix, StringComparison.OrdinalIgnoreCase);
                        while (fuzzyIdx >= 0)
                        {
                            int closeIdx = result.IndexOf('}', fuzzyIdx + fuzzyPrefix.Length);
                            if (closeIdx >= 0)
                            {
                                string fuzzyPlaceholder = result.Substring(fuzzyIdx, closeIdx - fuzzyIdx + 1);
                                string replacement = keepBraces ? $"{{{variableValue}}}" : variableValue;
                                result = result.Replace(fuzzyPlaceholder, replacement);
                                LogHelper.Info($"Fuzzy matched placeholder '{fuzzyPlaceholder}' to variable '{variableName}'");
                                // 自引用保护：替换值重新包含模糊前缀时会导致死循环（例如 keepBraces=true 且变量值
                                // 以 "变量名 " 开头时，replacement 会重新引入 {varName ...} 占位符），此时跳出
                                if (replacement.IndexOf(fuzzyPrefix, StringComparison.OrdinalIgnoreCase) >= 0)
                                {
                                    break;
                                }
                                fuzzyIdx = result.IndexOf(fuzzyPrefix, StringComparison.OrdinalIgnoreCase);
                            }
                            else
                            {
                                break;
                            }
                        }
                    }
                }
                return result;
            }
            catch (System.Exception ex)
            {
                LogHelper.Error("变量替换失败", ex);
                return content;
            }
        }

        /// <summary>
        /// 替换所有 {xxx} 格式的占位符
        /// </summary>
        /// <param name="content">要替换的内容</param>
        /// <param name="replacementValue">替换值</param>
        /// <returns>替换后的内容</returns>
        public static string ReplaceAllPlaceholders(string content, string replacementValue)
        {
            if (string.IsNullOrEmpty(content))
            {
                return content;
            }

            try
            {
                // 匹配所有 {xxx} 格式的占位符
                string pattern = @"\{[^{}\s][^{}]*\}";
                return System.Text.RegularExpressions.Regex.Replace(content, pattern, replacementValue);
            }
            catch (System.Exception ex)
            {
                LogHelper.Error("替换所有占位符失败", ex);
                return content;
            }
        }

        /// <summary>
        /// 替换 JSON 中的变量占位符
        /// </summary>
        /// <param name="jsonContent">JSON 内容</param>
        /// <param name="variables">变量字典</param>
        /// <returns>替换后的 JSON 内容</returns>
        public static string ReplaceVariablesInJson(string jsonContent, Dictionary<string, string> variables)
        {
            if (string.IsNullOrEmpty(jsonContent) || variables == null || !variables.Any())
            {
                return jsonContent;
            }

            try
            {
                // 尝试解析为 JSON 对象
                dynamic jsonObj = Newtonsoft.Json.JsonConvert.DeserializeObject<dynamic>(jsonContent);
                if (jsonObj != null)
                {
                    // 递归替换所有字段中的变量
                    ReplaceVariablesInObject(jsonObj, variables);
                    // 重新序列化
                    return Newtonsoft.Json.JsonConvert.SerializeObject(jsonObj);
                }
                else
                {
                    // 如果解析失败，尝试直接在字符串中替换
                    return ReplaceVariables(jsonContent, variables);
                }
            }
            catch (System.Exception ex)
            {
                LogHelper.Error("替换 JSON 中的变量失败", ex);
                // 失败时尝试直接在字符串中替换
                return ReplaceVariables(jsonContent, variables);
            }
        }

        /// <summary>
        /// 递归替换对象中的变量占位符
        /// 
        /// 【场景说明】
        /// - Test Case Detail 页面：
        ///   * Run from Standard：替换 testStepComplete 中的所有变量占位符
        ///   * Run from Start：替换 testCaseDetail 中的所有变量占位符
        /// 
        /// - Suite Batch Run：
        ///   * Run from Standard：替换 testStepComplete 中的所有变量占位符
        ///   * Run from Start：替换 testCaseDetail 中的所有变量占位符
        /// 
        /// 【处理逻辑】
        /// 1. 遍历 JSON 对象的所有属性和元素
        /// 2. 对于字符串类型的值，执行变量替换
        /// 3. 对于复杂类型，递归处理
        /// 4. 确保所有位置的变量占位符都能被正确替换
        /// </summary>
        /// <param name="obj">要处理的对象</param>
        /// <param name="variables">变量字典</param>
        private static void ReplaceVariablesInObject(dynamic obj, Dictionary<string, string> variables)
        {
            if (obj == null || variables == null || !variables.Any())
                return;

            Newtonsoft.Json.Linq.JContainer container = obj as Newtonsoft.Json.Linq.JContainer;
            if (container != null)
            {
                // 遍历所有属性或元素
                foreach (var item in container)
                {
                    if (item is Newtonsoft.Json.Linq.JProperty property)
                    {
                        // 处理属性值
                        if (property.Value is Newtonsoft.Json.Linq.JValue value && value.Type == Newtonsoft.Json.Linq.JTokenType.String)
                        {
                            string stringValue = value.ToString();
                            string replacedValue = ReplaceVariables(stringValue, variables);
                            if (replacedValue != stringValue)
                            {
                                property.Value = replacedValue;
                            }
                        }
                        else
                        {
                            // 递归处理复杂类型
                            ReplaceVariablesInObject(item, variables);
                        }
                    }
                    else if (item is Newtonsoft.Json.Linq.JValue value && value.Type == Newtonsoft.Json.Linq.JTokenType.String)
                    {
                        // 处理数组中的字符串元素
                        string stringValue = value.ToString();
                        string replacedValue = ReplaceVariables(stringValue, variables);
                        if (replacedValue != stringValue)
                        {
                            // 由于 JValue 是不可变的，需要通过父容器替换
                            if (container is Newtonsoft.Json.Linq.JArray array)
                            {
                                int index = array.IndexOf(item);
                                if (index >= 0)
                                {
                                    array[index] = replacedValue;
                                }
                            }
                        }
                    }
                    else
                    {
                        // 递归处理其他类型
                        ReplaceVariablesInObject(item, variables);
                    }
                }
            }
        }

        /// <summary>
        /// 执行类型枚举
        /// </summary>
        public enum TestCaseExecutionType
        {
            RunFromStandard = 1,
            Lock = 2,
            /// <summary>
            /// Preserve template step text without variable replacement.
            /// Used by Controller layer to store template steps in runHistory.TestStepComplete.
            /// Variable replacement is deferred to Job layer PreExec_ReplaceVariables.
            /// </summary>
            TemplatePreserve = 3
        }

        /// <summary>
        /// 统一处理测试用例变量替换（适用于所有执行模式）
        /// 
        /// 【核心设计原则】
        /// Run From Start = 标准化 + Run From Standard
        /// 不管从哪里启动（Suite Batch Run 或 Detail 页面），Run From Start 都会先把 Case 标准化，
        /// 然后执行 Run From Standard。因此本方法只需要处理2种执行模式：
        /// - RunFromStandard: 使用 TestStepComplete（标准化后的步骤）
        /// - Lock: 使用 GenPhaseScript（生成阶段脚本，包含 {uservarname} 占位符）
        /// 
        /// 【执行模式数据源】
        /// - Lock 模式：使用 GenPhase_TestScript（Python 脚本模板，包含 {uservarname} 占位符）
        /// - RunFromStandard 模式：使用 TestStepComplete（JSON 格式的步骤列表）
        /// 
        /// 【执行模式替换策略】
        /// - Lock 模式：ReplaceVariables 替换 {uservarname} 占位符
        ///   原因：GenPhase_TestScript 是模板，需要用最新变量值替换占位符生成可执行脚本
        /// - RunFromStandard 模式：ReplaceVariablesInJson 替换 JSON 中的变量值
        ///   原因：用户可能在界面修改变量值，TestStepComplete 中的值不会自动更新，需要用最新值替换
        /// 
        /// 【GenPhase_TestScript vs TestStepComplete】
        /// - GenPhase_TestScript：每个步骤的 Python 脚本模板（by step），包含 {uservarname} 占位符
        /// - TestStepComplete：标准化后的步骤列表（JSON 格式），包含自然语言描述
        /// - 两者是不同层级的数据，不能混用
        /// 
        /// 【场景说明】
        /// - Suite Batch Run - Locked Case：Lock 模式，从 LockTestCaseQuery 获取 genPhaseScript
        /// - Suite Batch Run - Run From Standard：RunFromStandard 模式，使用 TestCaseEntity.TestStepComplete
        /// - Suite Batch Run - Run From Start：先标准化 → 变为 Run From Standard
        /// - Detail 页面 - Run From Standard：RunFromStandard 模式，使用 TestCaseEntity.TestStepComplete
        /// - Detail 页面 - Run From Start：先标准化 → 变为 Run From Standard
        /// </summary>
        public static async Task<(string ProcessedContent, Dictionary<string, string> DeterministicMapping)> ProcessTestCaseVariables(
            TestCaseExecutionType executionType,
            long testCaseId,
            long suiteId,
            bool isLockQuery,
            string testStepComplete,
            string testCaseDetail,
            string genPhaseScript = null,
            IConfiguration configuration = null)
        {
            try
            {
                LogHelper.Info($"[C-4] [ProcessTestCaseVariables] testCaseId={testCaseId}, isLockQuery={isLockQuery}, testStepCompleteLength={testStepComplete?.Length ?? 0}");

                VariableReplacement.ProcessingScenario scenario;

                if (isLockQuery)
                {
                    scenario = VariableReplacement.ProcessingScenario.Lock;
                    LogHelper.Info($"[VariableReplacement] Using Lock scenario based on isLockQuery=true");
                }
                else
                {
                    scenario = VariableReplacement.ProcessingScenario.RunFromStandard;
                    LogHelper.Info($"[VariableReplacement] Using RunFromStandard scenario based on isLockQuery=false");
                }

                var processor = VariableReplacement.VariableProcessorFactory.Create(scenario);

                var context = new VariableReplacement.VariableProcessingContext
                {
                    TestCaseId = testCaseId,
                    SuiteId = suiteId,
                    IsLockQuery = isLockQuery,
                    Content = testStepComplete,
                    TestCaseDetail = testCaseDetail,
                    GenPhaseScript = genPhaseScript
                };

                var result = await processor.ProcessAsync(context);

                if (!result.Success)
                {
                    LogHelper.Error($"ProcessTestCaseVariables delegated failed: {result.ErrorMessage}");
                    return (Base64Encode(testCaseDetail ?? string.Empty), new Dictionary<string, string>());
                }

                return (result.ProcessedContent, result.DeterministicMapping ?? new Dictionary<string, string>());
            }
            catch (System.Exception ex)
            {
                LogHelper.Error("ProcessTestCaseVariables failed", ex);
                return (Base64Encode(testCaseDetail ?? string.Empty), new Dictionary<string, string>());
            }
        }

        /// <summary>
        /// Detect runtime values of deterministic/builtin variables in text
        /// </summary>
        /// <param name="text">Text to search</param>
        /// <param name="variableName">Builtin variable name (datetime, guid, etc.)</param>
        /// <returns>List of detected runtime values</returns>
        public static List<string> DetectBuiltinVariableValues(string text, string variableName)
        {
            var detectedValues = new List<string>();

            if (string.IsNullOrEmpty(text))
            {
                return detectedValues;
            }

            try
            {
                var pattern = (GlobalContext.ServiceProvider?.GetService<BuiltinVariableManager>() ?? BuiltinVariableManager.Instance).GetDetectionPattern(variableName);

                if (!string.IsNullOrEmpty(pattern))
                {
                    var regex = new Regex(pattern, RegexOptions.IgnoreCase);
                    var matches = regex.Matches(text);

                    foreach (Match match in matches)
                    {
                        if (!detectedValues.Contains(match.Value))
                        {
                            detectedValues.Add(match.Value);
                        }
                    }
                }
            }
            catch (System.Exception ex)
            {
                LogHelper.Error($"Detect builtin variable values failed: VariableName={variableName}", ex);
            }

            return detectedValues;
        }

        /// <summary>
        /// Enhanced variable replacement with regex cache optimization
        /// Replaces OriginalValue with {UserVarName} in text, handling composite variables
        /// </summary>
        /// <param name="text">Text to process</param>
        /// <param name="variablesByStep">Variables grouped by step number</param>
        /// <returns>Text with variables replaced by placeholders</returns>
        public static string EnhancedVariableReplacement(string text, IEnumerable<IGrouping<int, TestCaseVariableEntity>> variablesByStep, bool useOriginalValueAsPlaceholder = false)
        {
            var result = text;
            var smartReplaceRegexCache = new Dictionary<string, Regex>();
            var builtinManager = GlobalContext.ServiceProvider?.GetService<BuiltinVariableManager>() ?? BuiltinVariableManager.Instance;

            var allVariables = variablesByStep.SelectMany(g => g).ToList();
            var ovCount = allVariables
                .Where(v => !string.IsNullOrEmpty(v.OriginalValue))
                .GroupBy(v => v.OriginalValue)
                .ToDictionary(g => g.Key, g => g.Count());

            foreach (var stepVariables in variablesByStep)
            {
                foreach (var variable in stepVariables)
                {
                    if (!string.IsNullOrEmpty(variable.OriginalValue) && !string.IsNullOrEmpty(variable.ResolvedValue))
                    {
                        string placeholder = useOriginalValueAsPlaceholder
                            ? variable.OriginalValue
                            : $"{{{variable.UserVarName}}}";
                        if (!result.Contains(placeholder))
                        {
                            int maxReplacements = ovCount.ContainsKey(variable.OriginalValue) && ovCount[variable.OriginalValue] > 1 ? 1 : 0;

                            LogHelper.Info($"[EnhancedVR] Processing: ResolvedValue=[{variable.ResolvedValue}], placeholder=[{placeholder}], useOriginalValueAsPlaceholder={useOriginalValueAsPlaceholder}");

                            // Strategy 1: Direct replacement — ResolvedValue may already include Python string quotes
                            string beforeReplace = result;
                            if (result.Contains(variable.ResolvedValue))
                            {
                                result = maxReplacements > 0
                                    ? ReplaceFirst(result, variable.ResolvedValue, placeholder)
                                    : result.Replace(variable.ResolvedValue, placeholder);
                            }
                            bool directChanged = result != beforeReplace;
                            LogHelper.Info($"[EnhancedVR] DirectReplace result: changed={directChanged}, ResolvedValue=[{variable.ResolvedValue}] → placeholder=[{placeholder}]");

                            // Strategy 2: If direct replacement failed, strip quotes and use SmartReplace
                            if (!directChanged)
                            {
                                string resolvedForMatch = variable.ResolvedValue;
                                if ((resolvedForMatch.StartsWith("'") && resolvedForMatch.EndsWith("'")) ||
                                    (resolvedForMatch.StartsWith("\"") && resolvedForMatch.EndsWith("\"")))
                                {
                                    resolvedForMatch = resolvedForMatch.Substring(1, resolvedForMatch.Length - 2);
                                }

                                beforeReplace = result;
                                result = SmartReplaceWithCache(result, resolvedForMatch, placeholder, smartReplaceRegexCache, maxReplacements);
                                bool smartChanged = result != beforeReplace;
                                LogHelper.Info($"[EnhancedVR] SmartReplace result: changed={smartChanged}, resolvedForMatch=[{resolvedForMatch}] → placeholder=[{placeholder}]");

                                // Clean up extra Python string quotes wrapped around placeholder
                                if (smartChanged)
                                {
                                    result = result.Replace("\"" + placeholder + "\"", placeholder);
                                    result = result.Replace("'" + placeholder + "'", placeholder);
                                }
                            }
                        }
                    }
                }
            }

            return result;
        }

        /// <summary>
        /// Replace composite variable (OriginalValue contains deterministic variable placeholders)
        /// Converts OriginalValue to regex pattern, matches in text, replaces with placeholder
        /// </summary>
        public static string ReplaceCompositeVariable(
            string text,
            string originalValue,
            string placeholder,
            BuiltinVariableManager builtinManager,
            Dictionary<string, Regex> regexCache,
            int maxReplacements = 0)
        {
            if (string.IsNullOrEmpty(text) || string.IsNullOrEmpty(originalValue))
                return text;

            string pattern = originalValue;

            var builtinVarNames = builtinManager.DetectBuiltinVariables(originalValue);
            if (builtinVarNames == null || !builtinVarNames.Any())
                return text;

            LogHelper.Info($"[ReplaceComposite] originalValue=[{originalValue}], placeholder={placeholder}, builtinVars=[{string.Join(",", builtinVarNames)}]");

            var sortedVarNames = builtinVarNames.OrderByDescending(v => v.Length).ToList();
            var segments = new List<string> { pattern };

            foreach (var varName in sortedVarNames)
            {
                string varPlaceholder = $"{{{varName}}}";
                string regexPattern = builtinManager.GetDetectionPattern(varName);
                if (string.IsNullOrEmpty(regexPattern))
                    continue;

                var newSegments = new List<string>();
                foreach (var seg in segments)
                {
                    if (seg.StartsWith("__BUILTIN__"))
                    {
                        newSegments.Add(seg);
                        continue;
                    }

                    var parts = seg.Split(new[] { varPlaceholder }, StringSplitOptions.None);
                    for (int i = 0; i < parts.Length; i++)
                    {
                        newSegments.Add(parts[i]);
                        if (i < parts.Length - 1)
                        {
                            newSegments.Add($"__BUILTIN__{regexPattern}__");
                        }
                    }
                }
                segments = newSegments;
            }

            pattern = string.Join("", segments.Select(s =>
            {
                if (s.StartsWith("__BUILTIN__"))
                {
                    return s.Substring("__BUILTIN__".Length, s.Length - "__BUILTIN__".Length - 2);
                }
                string escaped = Regex.Escape(s);
                // 如果 segment 以引号开头或结尾，归一化为支持单/双引号两种形式
                // Python 字符串字面量可能是 "value" 也可能是 'value'
                // 先处理结尾引号 \'x → \'x["\']? (如 '}') → }['"]?
                escaped = System.Text.RegularExpressions.Regex.Replace(escaped, @"\\'([^\w])", @"\""?'$1");
                // 再处理中间引号 \'x → ["\']?x (如 'AutoProject_Name)
                escaped = System.Text.RegularExpressions.Regex.Replace(escaped, @"\\'([\w])", @"\""?'$1");
                return escaped;
            }));

            LogHelper.Info($"[ReplaceComposite] Built regex pattern=[{pattern}]");

            try
            {
                string cacheKey = $"composite_{pattern}";
                Regex regex;
                if (!regexCache.TryGetValue(cacheKey, out regex))
                {
                    regex = new Regex(pattern, RegexOptions.IgnoreCase);
                    regexCache[cacheKey] = regex;
                }

                string newResult = regex.Replace(text, placeholder, maxReplacements > 0 ? maxReplacements : -1);
                if (newResult != text)
                {
                    LogHelper.Info($"Composite variable regex replacement succeeded: pattern={pattern}, placeholder={placeholder}");
                }
                return newResult;
            }
            catch (System.Exception ex)
            {
                LogHelper.Error($"Composite variable regex replacement failed: pattern={pattern}", ex);
                return text;
            }
        }

        /// <summary>
        /// Smart replacement with regex cache, handles 4 quote contexts
        /// </summary>
        public static string SmartReplaceWithCache(string text, string oldValue, string newValue, Dictionary<string, Regex> regexCache, int maxReplacements = 0)
        {
            if (string.IsNullOrEmpty(text) || string.IsNullOrEmpty(oldValue))
                return text;

            string result = text;

            string escapedOldValue = Regex.Escape(oldValue);

            string doubleQuotePattern = "\"" + escapedOldValue + "\"";
            if (!regexCache.ContainsKey(doubleQuotePattern))
            {
                regexCache[doubleQuotePattern] = new Regex(doubleQuotePattern, RegexOptions.IgnoreCase);
            }
            result = regexCache[doubleQuotePattern].Replace(result, "\"" + newValue + "\"", maxReplacements > 0 ? maxReplacements : -1);

            string singleQuotePattern = "'" + escapedOldValue + "'";
            if (!regexCache.ContainsKey(singleQuotePattern))
            {
                regexCache[singleQuotePattern] = new Regex(singleQuotePattern, RegexOptions.IgnoreCase);
            }
            result = regexCache[singleQuotePattern].Replace(result, "'" + newValue + "'", maxReplacements > 0 ? maxReplacements : -1);

            string doubleSingleQuotePattern = "''" + escapedOldValue + "''";
            if (!regexCache.ContainsKey(doubleSingleQuotePattern))
            {
                regexCache[doubleSingleQuotePattern] = new Regex(doubleSingleQuotePattern, RegexOptions.IgnoreCase);
            }
            result = regexCache[doubleSingleQuotePattern].Replace(result, "''" + newValue + "''", maxReplacements > 0 ? maxReplacements : -1);

            // P-Fix-EscapeQuote: 处理 JSON 字符串字面量里的反斜杠转义引号
            // 场景：脚本里 _json.loads('{"value": "\'foo\'-123"}')，oldValue='foo'-123 在脚本里是 \'foo\'-123
            // 修复：用 \\'oldValue\\' 和 \\"oldValue\\" 模式匹配，替换为转义形式的 newValue
            string escapedSingleQuotePattern = "\\'" + escapedOldValue + "\\'";
            if (!regexCache.ContainsKey(escapedSingleQuotePattern))
            {
                regexCache[escapedSingleQuotePattern] = new Regex(escapedSingleQuotePattern, RegexOptions.IgnoreCase);
            }
            string escapedNewValueSingle = newValue.Replace("'", "\\'");
            result = regexCache[escapedSingleQuotePattern].Replace(result, "\\'" + escapedNewValueSingle + "\\'", maxReplacements > 0 ? maxReplacements : -1);

            string escapedDoubleQuotePattern = "\\\"" + escapedOldValue + "\\\"";
            if (!regexCache.ContainsKey(escapedDoubleQuotePattern))
            {
                regexCache[escapedDoubleQuotePattern] = new Regex(escapedDoubleQuotePattern, RegexOptions.IgnoreCase);
            }
            string escapedNewValueDouble = newValue.Replace("\"", "\\\"");
            result = regexCache[escapedDoubleQuotePattern].Replace(result, "\\\"" + escapedNewValueDouble + "\\\"", maxReplacements > 0 ? maxReplacements : -1);

            string directPattern = "(?<!['\"{])" + escapedOldValue + "(?!['\"}])";
            if (!regexCache.ContainsKey(directPattern))
            {
                regexCache[directPattern] = new Regex(directPattern, RegexOptions.IgnoreCase);
            }
            result = regexCache[directPattern].Replace(result, newValue, maxReplacements > 0 ? maxReplacements : -1);

            return result;
        }

        /// <summary>
        /// Find matching variable for a given value using 3-tier matching
        /// </summary>
        public static TestCaseVariableEntity FindMatchingVariable(string value, List<TestCaseVariableEntity> variables)
        {
            if (string.IsNullOrEmpty(value) || variables == null || variables.Count == 0)
            {
                return null;
            }

            var exactMatch = variables.FirstOrDefault(v =>
                !string.IsNullOrEmpty(v.OriginalValue) &&
                v.OriginalValue.Equals(value, StringComparison.OrdinalIgnoreCase));
            if (exactMatch != null)
            {
                return exactMatch;
            }

            var partialMatch = variables.FirstOrDefault(v =>
                !string.IsNullOrEmpty(v.OriginalValue) &&
                (value.Contains(v.OriginalValue, StringComparison.OrdinalIgnoreCase) ||
                 v.OriginalValue.Contains(value, StringComparison.OrdinalIgnoreCase)));
            if (partialMatch != null)
            {
                return partialMatch;
            }

            return variables.FirstOrDefault(v => !string.IsNullOrEmpty(v.OriginalValue));
        }

        /// <summary>
        /// Base64 encode
        /// </summary>
        public static string Base64Encode(string plainText)
        {
            return SecurityHelper.Base64Encoded(plainText);
        }

        private static string ReplaceFirst(string text, string oldValue, string newValue)
        {
            int pos = text.IndexOf(oldValue, StringComparison.Ordinal);
            if (pos < 0) return text;
            return text.Substring(0, pos) + newValue + text.Substring(pos + oldValue.Length);
        }
    }
}