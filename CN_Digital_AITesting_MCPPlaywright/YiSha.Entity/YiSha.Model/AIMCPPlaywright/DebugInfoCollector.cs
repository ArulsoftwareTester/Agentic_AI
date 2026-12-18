using System;
using System.Collections.Generic;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Entity.AIMCPPlaywright
{
    public static class DebugInfoCollector
    {
        public static DebugInfoEntry VariableNotResolved(
            string variableName,
            string reason,
            string expectedValue = null,
            string actualValue = null,
            long? testCaseId = null,
            string testCaseName = null,
            int? stepNo = null,
            string providerTestCaseName = null,
            int? providerStepNo = null,
            string suggestion = null,
            string phase = null,
            string executionSource = null,
            string action = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                StepNo = stepNo,
                Category = DebugInfoCategory.Variable.ToString(),
                Severity = (int)DebugInfoSeverity.Error,
                Message = $"Variable '{variableName}' not resolved: {reason}",
                Detail = reason,
                ExpectedValue = expectedValue,
                ActualValue = actualValue ?? "(unresolved)",
                ProviderTestCaseName = providerTestCaseName,
                ProviderStepNo = providerStepNo,
                Suggestion = suggestion ?? DebugInfoSuggestionEngine.GenerateSuggestion(
                    errorMessage: reason,
                    category: "Variable",
                    phase: phase,
                    executionSource: executionSource,
                    action: action,
                    variableName: variableName,
                    providerCase: providerTestCaseName)
                    ?? $"Set the value for '{variableName}' manually in Global Variable, or ensure the provider case runs first."
            };
        }

        public static DebugInfoEntry DependencyMissing(
            string variableName,
            long? consumerTestCaseId = null,
            string consumerTestCaseName = null,
            int? consumerStepNo = null,
            string providerTestCaseName = null,
            int? providerStepNo = null,
            string suggestion = null,
            string phase = null,
            string executionSource = null,
            string action = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = consumerTestCaseId,
                TestCaseName = consumerTestCaseName,
                StepNo = consumerStepNo,
                Category = DebugInfoCategory.Dependency.ToString(),
                Severity = (int)DebugInfoSeverity.Error,
                Message = $"In parameter '{variableName}' has no provider",
                Detail = $"Test case '{consumerTestCaseName}' requires variable '{variableName}' but no provider case supplies it.",
                ProviderTestCaseName = providerTestCaseName,
                ProviderStepNo = providerStepNo,
                Suggestion = suggestion ?? DebugInfoSuggestionEngine.GenerateSuggestion(
                    errorMessage: $"no provider for variable '{variableName}'",
                    category: "Dependency",
                    phase: phase,
                    executionSource: executionSource,
                    action: action,
                    variableName: variableName,
                    providerCase: providerTestCaseName)
                    ?? $"Add a provider case for variable '{variableName}', or select the provider case for batch run."
            };
        }

        public static DebugInfoEntry CircularDependency(
            string cyclePath,
            long? testCaseId = null,
            string testCaseName = null,
            string suggestion = null,
            string phase = null,
            string executionSource = null,
            string action = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                Category = DebugInfoCategory.Dependency.ToString(),
                Severity = (int)DebugInfoSeverity.Warn,
                Message = $"Circular dependency detected: {cyclePath}",
                Detail = $"The dependency chain forms a cycle: {cyclePath}. This prevents execution order resolution.",
                Suggestion = suggestion ?? DebugInfoSuggestionEngine.GenerateSuggestion(
                    errorMessage: cyclePath,
                    category: "Dependency",
                    phase: phase,
                    executionSource: executionSource,
                    action: action)
                    ?? "Remove one of the variable dependencies in the cycle to break the circular reference."
            };
        }

        public static DebugInfoEntry ExecutionFailed(
            string reason,
            long? testCaseId = null,
            string testCaseName = null,
            int? stepNo = null,
            string expectedValue = null,
            string actualValue = null,
            string suggestion = null,
            string phase = null,
            string executionSource = null,
            string action = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                StepNo = stepNo,
                Category = DebugInfoCategory.Execution.ToString(),
                Severity = (int)DebugInfoSeverity.Error,
                Message = reason,
                Detail = reason,
                ExpectedValue = expectedValue,
                ActualValue = actualValue,
                Suggestion = suggestion ?? DebugInfoSuggestionEngine.GenerateSuggestion(
                    errorMessage: reason,
                    category: "Execution",
                    phase: phase,
                    executionSource: executionSource,
                    action: action)
                    ?? "Check the test case configuration and try again."
            };
        }

        public static DebugInfoEntry Validation(
            string message,
            string detail = null,
            long? testCaseId = null,
            string testCaseName = null,
            int? stepNo = null,
            string suggestion = null,
            string phase = null,
            string executionSource = null,
            string action = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                StepNo = stepNo,
                Category = DebugInfoCategory.Validation.ToString(),
                Severity = (int)DebugInfoSeverity.Warn,
                Message = message,
                Detail = detail ?? message,
                Suggestion = suggestion ?? DebugInfoSuggestionEngine.GenerateSuggestion(
                    errorMessage: message,
                    category: "Validation",
                    phase: phase,
                    executionSource: executionSource,
                    action: action)
            };
        }

        public static DebugInfoEntry System(
            Exception ex,
            string context = null,
            long? testCaseId = null,
            string testCaseName = null,
            int? stepNo = null,
            string suggestion = null,
            string phase = null,
            string executionSource = null,
            string action = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                StepNo = stepNo,
                Category = DebugInfoCategory.System.ToString(),
                Severity = (int)DebugInfoSeverity.Error,
                Message = ex?.Message ?? "Unknown system error",
                Detail = context != null ? $"Context: {context}. Error: {ex?.Message}" : ex?.Message,
                StackTrace = ex?.StackTrace,
                Suggestion = suggestion ?? DebugInfoSuggestionEngine.GenerateSuggestion(
                    errorMessage: ex?.Message,
                    category: "System",
                    phase: phase,
                    executionSource: executionSource,
                    action: action)
                    ?? "Check the system logs for more details. Contact administrator if the issue persists."
            };
        }

        /// <summary>
        /// 基础设施崩溃事件 — MCP Server / 后端 / 浏览器进程崩溃时记录。
        /// 严重级别始终为 Error，置顶显示。
        /// </summary>
        public static DebugInfoEntry InfrastructureCrash(
            string crashType,
            string message,
            string detail = null,
            long? testCaseId = null,
            string testCaseName = null,
            int? stepNo = null,
            string runGuid = null,
            string suggestion = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                StepNo = stepNo,
                RunGuid = runGuid,
                Category = DebugInfoCategory.System.ToString(),
                Severity = (int)DebugInfoSeverity.Error,
                Message = $"[{crashType}] {message}",
                Detail = detail ?? message,
                Suggestion = suggestion ?? "Check server logs and restart the affected service. " +
                             "If the crash recurs, investigate memory usage, thread leaks, or external process termination."
            };
        }

        public static DebugInfoEntry ContainerLifecycle(
            string message,
            string detail = null,
            long? testCaseId = null,
            string testCaseName = null,
            string expectedValue = null,
            string actualValue = null,
            string suggestion = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                Category = DebugInfoCategory.Container.ToString(),
                Severity = (int)DebugInfoSeverity.Info,
                Message = message,
                Detail = detail ?? message,
                ExpectedValue = expectedValue,
                ActualValue = actualValue,
                Suggestion = suggestion
            };
        }

        public static DebugInfoEntry BrowserLifecycle(
            string message,
            string detail = null,
            long? testCaseId = null,
            string testCaseName = null,
            string suggestion = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                Category = DebugInfoCategory.Container.ToString(),
                Severity = (int)DebugInfoSeverity.Info,
                Message = message,
                Detail = detail ?? message,
                Suggestion = suggestion
            };
        }

        public static DebugInfoEntry StepExecution(
            string message,
            string detail = null,
            long? testCaseId = null,
            string testCaseName = null,
            int? stepNo = null,
            string expectedValue = null,
            string actualValue = null,
            string suggestion = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                TestCaseName = testCaseName,
                StepNo = stepNo,
                Category = DebugInfoCategory.Execution.ToString(),
                Severity = (int)DebugInfoSeverity.Info,
                Message = message,
                Detail = detail ?? message,
                ExpectedValue = expectedValue,
                ActualValue = actualValue,
                Suggestion = suggestion
            };
        }

        public static TData ErrorWithDebugInfo(string message, string messageCode, DebugInfoEntry entry)
        {
            var tdata = new TData
            {
                Tag = 0,
                Message = message,
                MessageCode = messageCode,
                DebugInfo = entry != null ? new List<DebugInfoEntry> { entry } : null
            };
            return tdata;
        }

        public static TData ErrorWithDebugInfo(string message, string messageCode, List<DebugInfoEntry> entries)
        {
            var tdata = new TData
            {
                Tag = 0,
                Message = message,
                MessageCode = messageCode,
                DebugInfo = entries
            };
            return tdata;
        }

        public static TData<T> ErrorWithDebugInfo<T>(string message, string messageCode, DebugInfoEntry entry)
        {
            var tdata = new TData<T>
            {
                Tag = 0,
                Message = message,
                MessageCode = messageCode,
                DebugInfo = entry != null ? new List<DebugInfoEntry> { entry } : null
            };
            return tdata;
        }

        #region 自愈雷达 (HealSignal / HealRouter / EAD / CapabilityGap / StepSummary)

        /// <summary>
        /// HealSignal — 步骤执行前/失败时采集的 DOM 信号快照（modals/dropdowns/skeleton/spinner 等）。
        /// 对应 L1 健壮性层：executor 失败时由 collect_heal_signal 采集。
        /// </summary>
        public static DebugInfoEntry HealSignal(
            string signalSummary,
            string stepAction = null,
            long? testCaseId = null,
            int? stepNo = null,
            string diagJson = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                StepNo = stepNo,
                Category = DebugInfoCategory.HealSignal.ToString(),
                Severity = (int)DebugInfoSeverity.Info,
                Message = Truncate(signalSummary, 500),
                Detail = BuildDetail("HealSignal", stepAction, signalSummary, diagJson),
                ActualValue = Truncate(diagJson, 500)
            };
        }

        /// <summary>
        /// HealRouter — 自愈决策（strategy + reason + signal + intent）。
        /// 对应 L2 结构化决策层：HealRouter.Classify 输出。
        /// </summary>
        public static DebugInfoEntry HealRouter(
            string strategy,
            string reason,
            string stepAction = null,
            long? testCaseId = null,
            int? stepNo = null,
            string rootCauseCode = null,
            string intentHint = null,
            string signalDiag = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                StepNo = stepNo,
                Category = DebugInfoCategory.HealRouter.ToString(),
                Severity = (int)DebugInfoSeverity.Info,
                Message = $"strategy={strategy} | reason={Truncate(reason, 200)}",
                Detail = BuildDetail("HealRouter", stepAction,
                    $"Strategy: {strategy}\nReason: {reason}\nRootCauseCode: {rootCauseCode ?? "(none)"}",
                    $"IntentHint: {intentHint ?? "(none)"}\nSignal: {signalDiag ?? "(none)"}"),
                ExpectedValue = strategy,
                ActualValue = Truncate(reason, 500)
            };
        }

        /// <summary>
        /// EAD — ElementAliasDictionary 命中/未命中/硬覆盖。
        /// 对应 L1 健壮性层：executor 在路由前查询 EAD。
        /// </summary>
        public static DebugInfoEntry EADEvent(
            string eventType,
            string alias = null,
            string resolvedSelector = null,
            long? testCaseId = null,
            int? stepNo = null,
            string suggestion = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                StepNo = stepNo,
                Category = DebugInfoCategory.EAD.ToString(),
                Severity = (int)DebugInfoSeverity.Info,
                Message = $"EAD {eventType}: alias='{Truncate(alias, 100)}'",
                Detail = BuildDetail("EAD", null,
                    $"Event: {eventType}\nAlias: {alias ?? "(none)"}\nResolved: {resolvedSelector ?? "(none)"}",
                    null),
                Suggestion = suggestion
            };
        }

        /// <summary>
        /// CapabilityGap — 能力缺口（无 builder / builder 失败聚合）。
        /// 对应 L3 雷达可观测性层：聚合 N 次同类失败触发能力缺口告警。
        /// </summary>
        public static DebugInfoEntry CapabilityGap(
            string gapType,
            string pattern,
            int occurrenceCount,
            long? testCaseId = null,
            string sampleError = null,
            string suggestedAction = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                Category = DebugInfoCategory.CapabilityGap.ToString(),
                Severity = occurrenceCount >= 3 ? (int)DebugInfoSeverity.Warn : (int)DebugInfoSeverity.Info,
                Message = $"CapabilityGap: {gapType} | pattern='{Truncate(pattern, 100)}' | count={occurrenceCount}",
                Detail = BuildDetail("CapabilityGap", null,
                    $"GapType: {gapType}\nPattern: {pattern}\nOccurrences: {occurrenceCount}\nSampleError: {Truncate(sampleError, 300) ?? "(none)"}",
                    $"SuggestedAction: {suggestedAction ?? "(none)"}"),
                Suggestion = suggestedAction
            };
        }

        /// <summary>
        /// StepSummary — 步骤摘要（路由结果 + 自愈触发 + 最终 pass/fail + rootCause）。
        /// 对应 L3 雷达可观测性层：每个步骤结束时的统一摘要。
        /// </summary>
        public static DebugInfoEntry StepSummary(
            int stepNo,
            string action,
            string finalStatus,
            string routedTool = null,
            string healStrategy = null,
            string rootCauseCode = null,
            long? testCaseId = null,
            string executionSource = null)
        {
            return new DebugInfoEntry
            {
                Timestamp = DateTime.Now.ToString("O"),
                TestCaseId = testCaseId,
                StepNo = stepNo,
                Category = DebugInfoCategory.StepSummary.ToString(),
                Severity = finalStatus == "passed" ? (int)DebugInfoSeverity.Info : (int)DebugInfoSeverity.Warn,
                Message = $"Step{stepNo} {finalStatus} | rootCause={rootCauseCode ?? "(none)"} | heal={healStrategy ?? "(none)"}",
                Detail = BuildDetail("StepSummary", action,
                    $"StepNo: {stepNo}\nFinalStatus: {finalStatus}\nRoutedTool: {routedTool ?? "(none)"}\n" +
                    $"HealStrategy: {healStrategy ?? "(none)"}\nRootCauseCode: {rootCauseCode ?? "(none)"}\n" +
                    $"ExecutionSource: {executionSource ?? "(none)"}",
                    null)
            };
        }

        private static string BuildDetail(string tag, string action, string body, string extra)
        {
            var parts = new List<string> { $"[{tag}]" };
            if (!string.IsNullOrEmpty(action))
                parts.Add($"Action: {action}");
            parts.Add(body);
            if (!string.IsNullOrEmpty(extra))
                parts.Add(extra);
            return Truncate(string.Join("\n", parts), 2000);
        }

        private static string Truncate(string s, int max)
        {
            if (string.IsNullOrEmpty(s) || s.Length <= max) return s;
            return s.Substring(0, max) + "...";
        }

        #endregion
    }
}
