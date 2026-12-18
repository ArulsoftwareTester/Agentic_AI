using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Reverse processor for the "GenPhase" scenario.
    /// Restores variable placeholders in Python test scripts (GenPhase_TestScript) after execution,
    /// so that the script template can be reused in future runs.
    /// 
    /// <para><b>Scenario:</b> After a test case is executed, the GenPhase_TestScript (Python) contains
    /// resolved runtime values. Before storing the script as a reusable template, these runtime values
    /// must be restored to their placeholder form so that the script can be executed again with
    /// different variable values in subsequent runs.</para>
    /// 
    /// <para><b>Content Format:</b></para>
    /// <list type="bullet">
    ///   <item>Input: Python script text with resolved runtime values.</item>
    ///   <item>Output: Python script text with variable placeholders restored.</item>
    /// </list>
    /// 
    /// <para><b>Two-Phase Reverse Pipeline:</b></para>
    /// <list type="number">
    ///   <item><b>ReverseUserVariables:</b> Single-phase OriginalValue-based replacement using
    ///   <see cref="VariableReplacementHelper.EnhancedVariableReplacement"/>. Groups variables by step
    ///   and replaces OriginalValue occurrences with {UserVarName} placeholders.</item>
    ///   <item><b>ReverseBuiltinVariables:</b> Replace resolved deterministic values with builtin placeholders.
    ///   Uses contract-existence validation (at least one variable contract must contain the builtin
    ///   placeholder) to prevent false positives on date/GUID literals that are not variables.
    ///   No step scoping is applied (scripts are processed as a whole).</item>
    /// </list>
    /// 
    /// <para><b>Key Difference from WriteBackProcessor:</b></para>
    /// <list type="bullet">
    ///   <item>No ResolvedValue-based replacement (only OriginalValue-based).</item>
    ///   <item>Contract-existence validation for builtin variables (not step-scoped like WriteBack).</item>
    ///   <item>No integrity validation (no double-brace or empty-brace cleanup).</item>
    ///   <item>Provides <see cref="GenerateGenPhaseTestScript"/> for full script processing with
    ///   additional SmartReplace fallback for unmatched OriginalValues.</item>
    /// </list>
    /// </summary>
    public class GenPhaseProcessor : ReverseProcessorBase, IScriptReverseProcessor
    {
        /// <summary>
        /// Returns "GenPhaseProcessor" for logging and debugging.
        /// </summary>
        protected override string GetProcessorName() => "GenPhaseProcessor";

        /// <summary>
        /// Replaces runtime user variable values with {UserVarName} placeholders using OriginalValue-based replacement.
        /// Groups variables by step number and uses <see cref="VariableReplacementHelper.EnhancedVariableReplacement"/>
        /// to replace OriginalValue occurrences with {UserVarName} placeholders.
        /// 
        /// <para><b>Difference from WriteBackProcessor:</b></para>
        /// Does not perform the second-phase ResolvedValue replacement. This is because GenPhase scripts
        /// are Python code where variable values are typically simple strings without composite patterns.
        /// </summary>
        /// <param name="content">The Python script text containing runtime user variable values.</param>
        /// <param name="variables">The variable contracts with OriginalValue for reverse mapping.</param>
        /// <param name="builtinManager">The builtin variable manager (not used in this implementation but required by base class contract).</param>
        /// <returns>The Python script text with OriginalValue occurrences replaced by {UserVarName} placeholders.</returns>
        protected override string ReverseUserVariables(string content, List<TestCaseVariableEntity> variables, BuiltinVariableManager builtinManager)
        {
            if (string.IsNullOrEmpty(content) || variables == null || !variables.Any())
                return content ?? string.Empty;

            var strategy = new CompositeReverseResolutionStrategy(builtinManager);
            return strategy.ReverseUserVariables(content, variables, includeResolvedPhase: false, useOriginalValueAsPlaceholder: true);
        }

        /// <summary>
        /// Replaces resolved deterministic variable values with builtin placeholders ({datetime}, {guid}, {uuid}).
        /// 
        /// <para><b>Contract-Based Validation (No Step Scoping):</b></para>
        /// Unlike the previous unscoped implementation, this method now validates that at least one
        /// variable contract contains the builtin placeholder before replacing detected values.
        /// This prevents false positives where date/GUID literals in Python scripts that are NOT
        /// variables get incorrectly replaced with builtin placeholders.
        /// 
        /// <para><b>Difference from WriteBackProcessor:</b></para>
        /// WriteBackProcessor uses step-scoped contract matching (same step_no required).
        /// This method uses contract-existence validation only (no step scoping), because
        /// Python scripts are processed as a whole rather than per-step.
        /// </summary>
        /// <param name="content">The Python script text with resolved deterministic values.</param>
        /// <param name="variables">The variable contracts used to validate replacement eligibility.</param>
        /// <param name="builtinManager">The builtin variable manager for detection and restoration.</param>
        /// <param name="stepNo">Ignored — no step scoping is applied.</param>
        /// <returns>The Python script text with deterministic values replaced by builtin placeholders where contracts exist.</returns>
        protected override string ReverseBuiltinVariables(string content, List<TestCaseVariableEntity> variables, BuiltinVariableManager builtinManager, int? stepNo)
        {
            if (string.IsNullOrEmpty(content))
                return content ?? string.Empty;

            var strategy = new CompositeReverseResolutionStrategy(builtinManager);
            return strategy.ReverseBuiltinVariables(content, variables, stepNo, useStepScoping: false);
        }

        /// <summary>
        /// Generates a GenPhase test script with all variable placeholders restored.
        /// This is the primary entry point for GenPhase script template generation.
        /// 
        /// <para><b>Processing Pipeline:</b></para>
        /// <list type="number">
        ///   <item>Reverse user variables using OriginalValue-based EnhancedVariableReplacement.</item>
        ///   <item>SmartReplace fallback: For each variable with an OriginalValue, if the {UserVarName}
        ///   placeholder is not yet present in the result, use <see cref="VariableReplacementHelper.SmartReplaceWithCache"/>
        ///   to find and replace any remaining OriginalValue occurrences with the placeholder.</item>
        ///   <item>Reverse builtin variables: Replace all detected deterministic values with builtin placeholders.</item>
        /// </list>
        /// 
        /// <para><b>SmartReplace Fallback:</b></para>
        /// The fallback step handles cases where EnhancedVariableReplacement missed some OriginalValue
        /// occurrences (e.g., when the value appears in a different context or format within the script).
        /// This ensures maximum placeholder restoration coverage.
        /// </summary>
        /// <param name="testScript">The Python test script with resolved runtime values.</param>
        /// <param name="variables">The variable contracts with OriginalValue for reverse mapping.</param>
        /// <returns>The Python test script with all variable and builtin placeholders restored.</returns>
        public string GenerateGenPhaseTestScript(string testScript, List<TestCaseVariableEntity> variables)
        {
            if (string.IsNullOrEmpty(testScript))
                return testScript;

            LogHelper.Info($"[GenPhase] === GenerateGenPhaseTestScript START ===");
            LogHelper.Info($"[GenPhase] Input testScript length={testScript.Length}, first 200: {testScript.Substring(0, Math.Min(200, testScript.Length))}");
            if (testScript.Length > 200)
                LogHelper.Info($"[GenPhase] Input testScript last 300: ...{testScript.Substring(Math.Max(0, testScript.Length - 300))}");
            // Diagnostic: find and log lines containing variable-related keywords
            foreach (var v in (variables ?? new List<TestCaseVariableEntity>()).Where(v => !string.IsNullOrEmpty(v.ResolvedValue)))
            {
                string coreVal = ExtractCoreValue(v.ResolvedValue);
                if (!string.IsNullOrEmpty(coreVal))
                {
                    int idx = testScript.IndexOf(coreVal);
                    if (idx >= 0)
                    {
                        int start = Math.Max(0, idx - 50);
                        int len = Math.Min(coreVal.Length + 100, testScript.Length - start);
                        LogHelper.Info($"[GenPhase] Found coreVal=[{coreVal}] at index={idx}, context: ...{testScript.Substring(start, len)}...");
                    }
                    else
                    {
                        LogHelper.Info($"[GenPhase] coreVal=[{coreVal}] NOT found in script");
                    }
                }
            }
            foreach (var v in (variables ?? new List<TestCaseVariableEntity>()).Where(v => !string.IsNullOrEmpty(v.OriginalValue)))
            {
                LogHelper.Info($"[GenPhase] Variable: UserVarName={v.UserVarName}, OriginalValue=[{v.OriginalValue}], ResolvedValue=[{v.ResolvedValue}], step_no={v.step_no}");
            }

            // GenPhase_TestScript is a template, not executable Python.
            // Replace ResolvedValue → OriginalValue directly.
            // Python allows both ' and " for string literals, so when direct match fails,
            // try the quote-variant (swap ' ↔ ") to handle this difference.
            // IMPORTANT: Always replace with the original OriginalValue — GenPhase is a template,
            // it does not need to be executable Python, so we preserve OriginalValue exactly.
            string result = testScript;
            if (variables != null)
            {
                // Sort variables by ResolvedValue length descending — longer values first to prevent
                // partial replacement (e.g., "prefix_value_suffix" should be replaced before "value")
                var sortedVariables = variables
                    .Where(v => !string.IsNullOrEmpty(v.OriginalValue) && !string.IsNullOrEmpty(v.ResolvedValue))
                    .OrderByDescending(v => v.ResolvedValue.Length)
                    .ToList();

                foreach (var variable in sortedVariables)
                {
                    string resolvedValue = variable.ResolvedValue;
                    string originalValue = variable.OriginalValue;

                    // Strategy 1: Direct match
                    if (result.Contains(resolvedValue))
                    {
                        result = result.Replace(resolvedValue, originalValue);
                        LogHelper.Info($"[GenPhase] Replaced (direct): ResolvedValue=[{resolvedValue}] → OriginalValue=[{originalValue}]");
                        continue;
                    }

                    // Strategy 2: Quote-variant match (Python ' vs " string literals)
                    // e.g., ResolvedValue='foo' but script has "foo" → replace "foo" with OriginalValue
                    string altResolved = SwapOuterQuotes(resolvedValue);
                    if (altResolved != null && altResolved != resolvedValue && result.Contains(altResolved))
                    {
                        result = result.Replace(altResolved, originalValue);
                        LogHelper.Info($"[GenPhase] Replaced (quote-variant): AltResolved=[{altResolved}] → OriginalValue=[{originalValue}]");
                        continue;
                    }

                    // Strategy 3: Bare value match (strip outer quotes from ResolvedValue)
                    // e.g., ResolvedValue='foo' but script has bare foo → replace foo with OriginalValue
                    // P-Fix-BareOriginal: OriginalValue 原样使用，不 strip 引号。
                    // 原因：OriginalValue 可能是 {'foo'-{timestamp}} 形式，外层 {} 是占位符边界，
                    // 内层 ' 是数据的一部分。StripOuterQuotes 会把 {'foo'-{timestamp}} 错误 strip 成 {foo-{timestamp}}。
                    string bareResolved = StripOuterQuotes(resolvedValue);
                    if (bareResolved != resolvedValue && result.Contains(bareResolved))
                    {
                        result = result.Replace(bareResolved, originalValue);
                        LogHelper.Info($"[GenPhase] Replaced (bare): BareResolved=[{bareResolved}] → OriginalValue=[{originalValue}]");
                        continue;
                    }

                    // Strategy 4: Core value match (strip ALL leading/trailing quote chars from ResolvedValue)
                    // Handles cases like ResolvedValue="AutoTest-1781301563'" where only trailing quote exists,
                    // or ResolvedValue="'AutoTest-1781301563'" where paired quotes exist but script uses different quotes.
                    // Extract the core content between any quote boundaries.
                    string coreResolved = ExtractCoreValue(resolvedValue);
                    if (coreResolved != resolvedValue && !string.IsNullOrEmpty(coreResolved) && result.Contains(coreResolved))
                    {
                        // P-Fix-BareOriginal: OriginalValue 原样使用，不 strip 引号（同 Strategy 3）
                        result = result.Replace(coreResolved, originalValue);
                        LogHelper.Info($"[GenPhase] Replaced (core): CoreResolved=[{coreResolved}] → OriginalValue=[{originalValue}]");
                        continue;
                    }

                    // Strategy 5: Backslash-escaped quote match (P-Fix-EscapeQuote)
                    // 场景：脚本里 JSON/Python 字符串字面量用反斜杠转义引号，如 \'foo\'-123
                    // 此时脚本文本里是 \'foo\'-123，但 ResolvedValue 是 'foo'-123（不带反斜杠）
                    // 修复：把 ResolvedValue 里的 ' 和 " 替换为 \\' 和 \\"，再尝试匹配
                    // 替换原则（P-Fix-OriginalAsIs）：OriginalValue 原样替换，不加转义。
                    // 理由：OriginalValue 是变量占位符模板（如 {'HQ Job'-{timestamp}}），不是 Python 字符串字面量；
                    //       引号转义应在执行层（LockVariableReplacementService 替换 {timestamp} 后）处理，不在模板阶段。
                    string escapedResolved = resolvedValue.Replace("'", "\\'").Replace("\"", "\\\"");
                    if (escapedResolved != resolvedValue && result.Contains(escapedResolved))
                    {
                        result = result.Replace(escapedResolved, originalValue);
                        LogHelper.Info($"[GenPhase] Replaced (escaped): EscapedResolved=[{escapedResolved}] → OriginalValue=[{originalValue}]");
                        continue;
                    }

                    // Strategy 6: Partial-escape match (P-Fix-PartialEscape)
                    // 场景：LLM 把 ResolvedValue='foo'-123 的左引号吃了 → 脚本 value=foo'-123
                    // 脚本生成时单引号包裹：'foo\'-123'，脚本文本是 foo\'-123（只有右引号转义）
                    // Strategy 5 双边转义 \'foo\'-123 匹配不到，需要单边转义组合
                    // 修复：对 ResolvedValue 的每个引号字符，尝试转义/不转义的所有组合
                    // 替换原则：同 Strategy 5，OriginalValue 原样替换（无转义）
                    var partialEscapedVariants = GeneratePartialEscapeVariants(resolvedValue);
                    bool matchedPartial = false;
                    foreach (var (mask, variant) in partialEscapedVariants)
                    {
                        if (variant != resolvedValue && variant != escapedResolved && result.Contains(variant))
                        {
                            result = result.Replace(variant, originalValue);
                            LogHelper.Info($"[GenPhase] Replaced (partial-escape): Mask={mask}, PartialEscaped=[{variant}] → OriginalValue=[{originalValue}]");
                            matchedPartial = true;
                            break;
                        }
                    }
                    if (matchedPartial) continue;

                    // Strategy 7: Core partial-escape match
                    // 场景：LLM 吃掉左引号 → core value 也需要部分转义匹配
                    // 替换原则：用 coreOriginal（OriginalValue 去掉外层引号）原样替换，不加转义
                    if (!string.IsNullOrEmpty(coreResolved))
                    {
                        var coreEscapedVariants = GeneratePartialEscapeVariants(coreResolved);
                        bool matchedCorePartial = false;
                        foreach (var (mask, variant) in coreEscapedVariants)
                        {
                            if (variant != coreResolved && result.Contains(variant))
                            {
                                string coreOriginal = ExtractCoreValue(originalValue);
                                result = result.Replace(variant, coreOriginal);
                                LogHelper.Info($"[GenPhase] Replaced (core-partial-escape): Mask={mask}, CorePartialEscaped=[{variant}] → CoreOriginal=[{coreOriginal}]");
                                matchedCorePartial = true;
                                break;
                            }
                        }
                        if (matchedCorePartial) continue;
                    }

                    // Diagnostic: log what we tried and what's in the script
                    string coreContent = ExtractCoreValue(resolvedValue);
                    bool containsCore = !string.IsNullOrEmpty(coreContent) && result.Contains(coreContent);
                    LogHelper.Info($"[GenPhase] Skipped: ResolvedValue=[{resolvedValue}] not found (tried direct, quote-variant=[{altResolved}], bare=[{bareResolved}], core=[{coreResolved}], escaped=[{escapedResolved}]). CoreContent=[{coreContent}] in script={containsCore}");
                }
            }

            LogHelper.Info($"[GenPhase] After replacement: length={result.Length}, first 200: {result.Substring(0, Math.Min(200, result.Length))}");
            LogHelper.Info($"[GenPhase] === GenerateGenPhaseTestScript END ===");

            return result;
        }

        /// <summary>
        /// Swaps outermost single quotes to double quotes and vice versa.
        /// Handles values like 'foo' → "foo", "foo" → 'foo', {'foo'} → {"foo"}, etc.
        /// Returns null if the value is too short to have quote pairs.
        /// </summary>
        private static string SwapOuterQuotes(string value)
        {
            if (string.IsNullOrEmpty(value) || value.Length < 2)
                return null;

            var chars = value.ToCharArray();
            bool changed = false;

            // Scan from left: swap the first ' or "
            for (int i = 0; i < chars.Length; i++)
            {
                if (chars[i] == '\'') { chars[i] = '"'; changed = true; break; }
                if (chars[i] == '"') { chars[i] = '\''; changed = true; break; }
            }

            // Scan from right: swap the last ' or "
            for (int i = chars.Length - 1; i >= 0; i--)
            {
                if (chars[i] == '\'') { chars[i] = '"'; changed = true; break; }
                if (chars[i] == '"') { chars[i] = '\''; changed = true; break; }
            }

            return changed ? new string(chars) : null;
        }

        /// <summary>
        /// Strips the outermost matching quote pair from a value.
        /// 'foo' → foo, "foo" → foo, {'foo'} → {foo}, etc.
        /// Returns the original value if no outer quote pair is found.
        /// </summary>
        private static string StripOuterQuotes(string value)
        {
            if (string.IsNullOrEmpty(value) || value.Length < 2)
                return value;

            // Find first quote
            int firstIdx = -1;
            char firstQuote = '\0';
            for (int i = 0; i < value.Length; i++)
            {
                if (value[i] == '\'' || value[i] == '"')
                {
                    firstIdx = i;
                    firstQuote = value[i];
                    break;
                }
            }

            if (firstIdx < 0) return value;

            // Find last matching quote
            int lastIdx = -1;
            for (int i = value.Length - 1; i > firstIdx; i--)
            {
                if (value[i] == firstQuote)
                {
                    lastIdx = i;
                    break;
                }
            }

            if (lastIdx < 0) return value;

            // Remove the quote characters at firstIdx and lastIdx
            return value.Substring(0, firstIdx) + value.Substring(firstIdx + 1, lastIdx - firstIdx - 1) + value.Substring(lastIdx + 1);
        }

        /// <summary>
        /// Extracts the core value by stripping all leading and trailing quote characters (' and ").
        /// Unlike StripOuterQuotes which requires matching paired quotes, this method strips
        /// any quote characters at the boundaries.
        /// Examples: 'foo' → foo, "foo" → foo, AutoTest-1781301563' → AutoTest-1781301563,
        /// {'foo'} → {foo}, {AutoTest-{timestamp}'} → {AutoTest-{timestamp}}
        /// </summary>
        private static string ExtractCoreValue(string value)
        {
            if (string.IsNullOrEmpty(value))
                return value;

            int start = 0;
            int end = value.Length - 1;

            // Strip leading quotes
            while (start <= end && (value[start] == '\'' || value[start] == '"'))
                start++;

            // Strip trailing quotes
            while (end >= start && (value[end] == '\'' || value[end] == '"'))
                end--;

            if (start > end)
                return string.Empty;

            return value.Substring(start, end - start + 1);
        }

        /// <summary>
        /// P-Fix-PartialEscape: 生成 value 的所有部分转义变体。
        ///
        /// 场景：LLM 把 'foo'-123 的左引号吃了 → 脚本 value=foo'-123
        /// 脚本生成时单引号包裹：'foo\'-123'，脚本文本是 foo\'-123（只有右引号转义）
        /// Strategy 5 双边转义匹配不到，需要尝试每个引号单独转义的组合。
        ///
        /// 算法：找出 value 里所有 ' 和 " 的位置，对每个引号生成"转义/不转义"两种选择，
        /// 组合成所有可能的变体（排除原始 value 和全转义 value，因为已被 Strategy 1/5 试过）。
        ///
        /// 限制：引号数 ≤ 6，避免组合爆炸（最多 2^6=64 种）。
        ///
        /// 返回：List&lt;(int mask, string variant)&gt;，mask 的第 i 位=1 表示第 i 个引号被转义。
        /// </summary>
        private static List<(int Mask, string Variant)> GeneratePartialEscapeVariants(string value)
        {
            var result = new List<(int Mask, string Variant)>();
            if (string.IsNullOrEmpty(value))
                return result;

            // 找出所有引号位置
            var quoteIndices = new List<int>();
            for (int i = 0; i < value.Length; i++)
            {
                if (value[i] == '\'' || value[i] == '"')
                    quoteIndices.Add(i);
            }

            // 没有引号或引号太多（避免组合爆炸）
            if (quoteIndices.Count == 0 || quoteIndices.Count > 6)
                return result;

            int combinations = 1 << quoteIndices.Count;
            // 生成所有 mask（包括全 0=原始 和 全 1=全转义），由调用方用 != 判断去重。
            // 注意：不能跳过全 1，因为 Strategy 7（core）的全转义没被 Strategy 5（完整 resolvedValue）试过。
            for (int mask = 0; mask < combinations; mask++)
            {
                var sb = new StringBuilder(value.Length + quoteIndices.Count);
                int lastEnd = 0;
                for (int i = 0; i < quoteIndices.Count; i++)
                {
                    int qi = quoteIndices[i];
                    sb.Append(value, lastEnd, qi - lastEnd);
                    if ((mask & (1 << i)) != 0)
                        sb.Append('\\');
                    sb.Append(value[qi]);
                    lastEnd = qi + 1;
                }
                sb.Append(value, lastEnd, value.Length - lastEnd);
                result.Add((mask, sb.ToString()));
            }

            return result;
        }

        /// <summary>
        /// P-Fix-PartialEscape: 按 mask 生成 OriginalValue 的对应 variant。
        /// 如果 OriginalValue 与 ResolvedValue 的引号数相同，按相同 mask 生成；
        /// 否则返回 null（调用方需 fallback 到 OriginalValue 原样）。
        /// </summary>
        private static string GenerateVariantByMask(string value, int mask)
        {
            if (string.IsNullOrEmpty(value))
                return value;

            var quoteIndices = new List<int>();
            for (int i = 0; i < value.Length; i++)
            {
                if (value[i] == '\'' || value[i] == '"')
                    quoteIndices.Add(i);
            }

            if (quoteIndices.Count == 0 || quoteIndices.Count > 6)
                return value;

            // mask 位数与引号数不匹配，无法对应
            if (mask >= (1 << quoteIndices.Count))
                return value;

            var sb = new StringBuilder(value.Length + quoteIndices.Count);
            int lastEnd = 0;
            for (int i = 0; i < quoteIndices.Count; i++)
            {
                int qi = quoteIndices[i];
                sb.Append(value, lastEnd, qi - lastEnd);
                if ((mask & (1 << i)) != 0)
                    sb.Append('\\');
                sb.Append(value[qi]);
                lastEnd = qi + 1;
            }
            sb.Append(value, lastEnd, value.Length - lastEnd);
            return sb.ToString();
        }
    }
}
