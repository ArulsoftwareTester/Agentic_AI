using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public class FailureAnalysisBLL
    {
        private readonly FailureAnalysisService _failureAnalysisService = new FailureAnalysisService();
        private readonly TestCaseRunHistoryEntityService _runHistoryService = new TestCaseRunHistoryEntityService();
        private readonly DebugInfoBLL _debugInfoBll = new DebugInfoBLL();
        private readonly ExecutionTraceService _traceService = new ExecutionTraceService();
        // Used to resolve ProjectId -> project slug when locating the harness notes directory.
        private readonly ProjectBLL _projectBll = new ProjectBLL();
        // Phase 4 (Plugin L6): LLM diagnosis fallback client. Default instance reads
        // AZURE_OPENAI_* env vars; tests inject a mock via the overload constructor.
        private readonly ILlmDiagnosisClient _llmDiagnosisClient;

        public FailureAnalysisBLL() : this(new LlmDiagnosisClient())
        {
        }

        public FailureAnalysisBLL(ILlmDiagnosisClient llmDiagnosisClient)
        {
            _llmDiagnosisClient = llmDiagnosisClient ?? new LlmDiagnosisClient();
        }

        public virtual async Task<TData<AiAnalysisResult>> GetAiSuggestionAsync(long testCaseId, long suiteId)
        {
            TData<AiAnalysisResult> obj = new TData<AiAnalysisResult>();

            var runHistory = await _runHistoryService.GetLatestByTestCaseAndSuite(testCaseId, suiteId);
            if (runHistory == null)
            {
                obj.Tag = 0;
                obj.Message = "No run history found for this test case";
                return obj;
            }

            // P-Skill-AutoTrigger (2026-09-03): decode-first failure triage
            // (skill batch-run-failure-triage) runs for EVERY failed case —
            // unconditional, independent of the diagnostic closed-loop flag.
            // It decodes the base64 TestScript, cross-checks the failed
            // step's IntentHint label and ranks root-cause hypotheses; the
            // result rides on AiAnalysisResult.Triage and is rendered in the
            // frontend AI Analysis modal. Never throws — triage failure
            // leaves Triage null and the diagnosis completes unchanged.
            FailureTriageReport triage = null;
            try
            {
                triage = await new Diagnosis.FailureTriageService()
                    .TriageAsync(testCaseId, runHistory.RunGuid);
            }
            catch (Exception triageEx)
            {
                LogHelper.Warn(
                    $"[FailureTriage] attach failed for TestCaseId={testCaseId}: {triageEx.Message}");
            }

            // Priority 1: Try DebugInfo-based analysis (our own rule engine)
            // Always rebuild from DebugInfo to get full 3-segment data (RootCause + EvidenceChain + Fix)
            var debugResult = await GetDebugAnalysisAsync(testCaseId, suiteId, runHistory);
            if (debugResult != null)
            {
                // Spec B2: bridge harness-time failure classification to runtime diagnosis.
                // Enriches (never replaces) the DebugInfo-based 3-section analysis with the
                // harness pipeline's offline classification. If the report is missing or no
                // entry matches, the existing analysis is returned unchanged.
                await EnrichWithHarnessClassificationAsync(debugResult, runHistory);

                // Write back IssueSummary/AiSuggestion to DB for list-view quick display
                await WriteAnalysisToDbAsync(runHistory, debugResult);

                // Phase 4 (Plugin L6): if rule-based diagnosis is empty/low-confidence
                // (no QuickFix AND no WhyItFailed), try LLM fallback before returning.
                // LLM is invoked only when configured and the rule-based result has no
                // actionable content. Graceful fallback: if LLM fails or returns null,
                // the existing rule-based result is returned unchanged (spec §4 Principle 1).
                if (IsLowConfidence(debugResult))
                {
                    var llmResult = await TryLlmFallbackAsync(debugResult.CopyForAiText, runHistory);
                    if (llmResult != null)
                    {
                        debugResult.WhatFailed = llmResult.WhatFailed ?? debugResult.WhatFailed;
                        debugResult.WhyItFailed = llmResult.WhyItFailed ?? debugResult.WhyItFailed;
                        debugResult.QuickFix = llmResult.QuickFix ?? debugResult.QuickFix;
                        debugResult.Source = "llm";
                        debugResult.Confidence = llmResult.Confidence;
                        // Refresh DB cache so subsequent reads surface the LLM diagnosis.
                        await WriteAnalysisToDbAsync(runHistory, debugResult);
                    }
                }

                obj.Data = debugResult;
                obj.Data.Triage = triage;
                obj.Tag = 1;
                return obj;
            }

            // Priority 2: DB cache — only IssueSummary/AiSuggestion (no 3-segment data)
            // Hit when DebugInfo has been cleaned up or runGuid is missing
            if (!string.IsNullOrEmpty(runHistory.AiSuggestion) || !string.IsNullOrEmpty(runHistory.IssueSummary))
            {
                obj.Data = new AiAnalysisResult
                {
                    IssueSummary = runHistory.IssueSummary ?? string.Empty,
                    AiSuggestion = runHistory.AiSuggestion ?? string.Empty,
                    Triage = triage
                };
                obj.Tag = 1;
                return obj;
            }

            // Phase 4 (Plugin L6): No rule-based data at all — try LLM fallback as a
            // last resort. Without DebugInfo we cannot build the full CopyForAiText
            // prompt, so pass a minimal prompt derived from runHistory metadata.
            // This branch is rarely hit (DebugInfo is the primary source), but keeps
            // the L6 plugin available as a safety net.
            var lastResortLlm = await TryLlmFallbackAsync(BuildMinimalPrompt(runHistory), runHistory);
            if (lastResortLlm != null)
            {
                obj.Data = new AiAnalysisResult
                {
                    WhatFailed = lastResortLlm.WhatFailed,
                    WhyItFailed = lastResortLlm.WhyItFailed,
                    QuickFix = lastResortLlm.QuickFix,
                    IssueSummary = lastResortLlm.WhatFailed ?? string.Empty,
                    AiSuggestion = lastResortLlm.QuickFix ?? lastResortLlm.WhyItFailed ?? string.Empty,
                    Source = "llm",
                    Confidence = lastResortLlm.Confidence,
                    Triage = triage
                };
                obj.Tag = 1;
                return obj;
            }

            // No DebugInfo data, no cached analysis, and LLM unavailable/failed
            obj.Tag = 0;
            obj.Message = "No analysis data available. Ensure DebugInfo is being collected for this run.";
            return obj;
        }

        /// <summary>
        /// Phase 4 (Plugin L6): Determine whether the rule-based diagnosis is
        /// "low-confidence" — defined as having no actionable QuickFix AND no
        /// WhyItFailed narrative. When true, the LLM fallback is invoked.
        /// </summary>
        private static bool IsLowConfidence(AiAnalysisResult result)
        {
            if (result == null) return true;
            bool hasQuickFix = !string.IsNullOrWhiteSpace(result.QuickFix);
            bool hasWhyItFailed = !string.IsNullOrWhiteSpace(result.WhyItFailed);
            return !hasQuickFix && !hasWhyItFailed;
        }

        /// <summary>
        /// Phase 4 (Plugin L6): Invoke the LLM diagnosis client with a structured
        /// prompt. Returns null if the LLM is not configured, times out, or
        /// returns an unparseable response — the caller falls back to the
        /// rule-based result as-is (spec §4 Principle 1, 6).
        ///
        /// Never throws: all exceptions are caught and logged.
        /// </summary>
        private async Task<LlmDiagnosisResult> TryLlmFallbackAsync(
            string structuredPrompt, TestCaseRunHistoryEntity runHistory)
        {
            if (_llmDiagnosisClient == null || !_llmDiagnosisClient.IsConfigured)
            {
                LogHelper.Info("[FailureAnalysisBLL] LLM fallback skipped — AZURE_OPENAI_* env vars not configured");
                return null;
            }

            if (string.IsNullOrWhiteSpace(structuredPrompt))
            {
                LogHelper.Info("[FailureAnalysisBLL] LLM fallback skipped — structured prompt is empty");
                return null;
            }

            LogHelper.Info($"[FailureAnalysisBLL] Rule-based QuickFix empty — invoking LLM fallback (RunHistoryId={runHistory?.Id})");

            try
            {
                var llmResult = await _llmDiagnosisClient.DiagnoseAsync(structuredPrompt);
                if (llmResult == null)
                {
                    LogHelper.Info($"[FailureAnalysisBLL] LLM fallback returned null — using rule-based result as-is (RunHistoryId={runHistory?.Id})");
                    return null;
                }

                LogHelper.Info($"[FailureAnalysisBLL] LLM fallback succeeded — confidence={llmResult.Confidence:F2} (RunHistoryId={runHistory?.Id})");
                return llmResult;
            }
            catch (Exception ex)
            {
                // Graceful fallback: LLM failure must never break the analysis flow.
                LogHelper.Warn($"[FailureAnalysisBLL] LLM fallback failed for RunHistoryId={runHistory?.Id}: {ex.Message} (non-critical, rule-based result returned)");
                return null;
            }
        }

        /// <summary>
        /// Phase 4 (Plugin L6): Build a minimal prompt from runHistory metadata
        /// when DebugInfo is unavailable. Used only in the last-resort branch
        /// where no DebugInfo data exists but an LLM diagnosis is still attempted.
        /// </summary>
        private static string BuildMinimalPrompt(TestCaseRunHistoryEntity runHistory)
        {
            if (runHistory == null) return string.Empty;
            var sb = new StringBuilder();
            sb.AppendLine("## Task");
            sb.AppendLine("Analyze the following test execution failure and suggest a fix.");
            sb.AppendLine();
            sb.AppendLine("## Meta");
            sb.AppendLine($"- TestCase: {runHistory.TestName ?? "(unknown)"}");
            sb.AppendLine($"- RunGuid: {runHistory.RunGuid ?? "(unknown)"}");
            sb.AppendLine();
            sb.AppendLine("## Note");
            sb.AppendLine("No DebugInfo entries were captured for this run. Diagnose based on the test name and any available context.");
            return sb.ToString();
        }

        /// <summary>
        /// P-Fix-StaleFailureAnalysis: clear failure-diagnosis fields on a run
        /// finalized as Success. Mid-run transient step failures (e.g. verify
        /// mismatch before StepVariables resolution, retry then passes) already
        /// wrote IssueSummary/AiSuggestion via WriteAnalysisToDbAsync; a Success
        /// row must not keep them (DB evidence: batch 2026-08-30 16:26 — 3 Success
        /// rows carrying "I found the problem — Step 4 failed: Value mismatch").
        /// Pure static so both success writers (OrchestratorResultService +
        /// UpdateTestCaseRunResultToBatchDetailJob) share one unit-testable path.
        /// </summary>
        public static void ClearStaleFailureAnalysis(TestCaseRunHistoryEntity entity)
        {
            if (entity == null) return;
            entity.IssueSummary = null;
            entity.AiSuggestion = null;
            entity.FailureCategory = null;
            entity.ProblemCategory = null;
        }

        /// <summary>
        /// Write DebugInfo analysis result back to TestCaseRunHistory DB fields.
        /// This cuts the Dify dependency — next read comes from DB cache.
        /// </summary>
        private async Task WriteAnalysisToDbAsync(TestCaseRunHistoryEntity runHistory, AiAnalysisResult result)
        {
            try
            {
                if (runHistory.Id == null) return;

                var entity = await _runHistoryService.GetEntity(runHistory.Id.Value);
                if (entity == null) return;

                // P-Fix-StaleFailureAnalysis write guard: failure analysis must never
                // pollute a row already finalized as Success/Cancelled. The mid-run
                // auto-invoke path (InvokeAutoAiSuggestionAsync on transient step
                // failure) can race with finalization — if the retry passed and the
                // run was finalized Success before this write lands, skip it.
                // (Success finalization also clears residual fields, this guard closes
                // the reverse race: analysis landing AFTER the success write.)
                if (entity.RunResult == TestCaseRunResult.Success
                    || entity.RunResult == TestCaseRunResult.Cancelled)
                {
                    LogHelper.Info(
                        $"WriteAnalysisToDb: RunHistoryId={runHistory.Id} skipped — RunResult={entity.RunResult} is not Failure");
                    return;
                }

                // DebugInfo rule engine always overwrites (supersedes old Dify results)
                entity.IssueSummary = result.WhyItFailed ?? result.WhatFailed ?? entity.IssueSummary;
                entity.AiSuggestion = result.QuickFix ?? result.WhyItFailed ?? entity.AiSuggestion;

                await _runHistoryService.SaveForm(entity);
                LogHelper.Info($"WriteAnalysisToDb: RunHistoryId={runHistory.Id} — IssueSummary/AiSuggestion written from DebugInfo");

                // P1: RootCause 跨 case 复用 — upsert CapabilityGap 表（GapType=0, AutoHealPattern）
                // 用途：下次同项目/同 ErrorPattern 的 case 生成脚本时，可从 Gap 表查到历史失败教训
                await UpsertRootCauseToGapTableAsync(runHistory, result);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"WriteAnalysisToDb failed for RunHistoryId={runHistory.Id}: {ex.Message} (non-critical, analysis still returned to client)");
            }
        }

        /// <summary>
        /// P1: 将 RootCause 写入 CapabilityGap 表（GapType=0, AutoHealPattern），实现跨 case 复用。
        ///
        /// 聚合 key：(Project, ErrorPattern)
        /// - Project: 从 runHistory.ProjectId 解析为项目名（如 "oneforma"/"flow"）
        /// - ErrorPattern: 从 result.WhatFailed 提取（首行 Step 信息），用于聚合同类失败
        /// - Context: 留空（跨上下文聚合）
        /// - Action: 留空（跨 action 聚合）
        ///
        /// 这样下次同项目同错误模式的 case 生成脚本时，可通过 GetAuditClueForPromptAsync 查到。
        /// </summary>
        private async Task UpsertRootCauseToGapTableAsync(
            TestCaseRunHistoryEntity runHistory, AiAnalysisResult result)
        {
            try
            {
                if (runHistory == null || runHistory.ProjectId <= 0)
                    return;

                string whyItFailed = result?.WhyItFailed;
                string whatFailed = result?.WhatFailed;
                if (string.IsNullOrWhiteSpace(whyItFailed) && string.IsNullOrWhiteSpace(whatFailed))
                    return;

                /* 解析项目名（CapabilityGapBLL 内部会 normalize） */
                string projectKey = $"pid_{runHistory.ProjectId}";

                /* ErrorPattern：从 WhatFailed 首行提取关键信息，截断 256 字符 */
                string errorPattern = ExtractErrorPattern(whatFailed) ?? ExtractErrorPattern(whyItFailed) ?? "UNKNOWN";
                if (errorPattern.Length > 256)
                    errorPattern = errorPattern.Substring(0, 253) + "...";

                /* RootCauseCode：截断 WhyItFailed 前 64 字符作为根因码 */
                string rootCauseCode = !string.IsNullOrEmpty(whyItFailed) && whyItFailed.Length > 64
                    ? whyItFailed.Substring(0, 64)
                    : (whyItFailed ?? "UNKNOWN");

                var gapEntity = new CapabilityGapEntity
                {
                    Project = projectKey,
                    Context = "", /* 跨上下文聚合 */
                    Action = "",  /* 跨 action 聚合 */
                    GapType = 0,  /* AutoHealPattern，与 1=NoBuilder / 2=BuilderFailure 区分 */
                    ErrorPattern = errorPattern,
                    RootCauseCode = rootCauseCode,
                    RunGuid = runHistory.RunGuid,
                    IntentSnippet = whyItFailed ?? whatFailed,
                    Status = "open"
                };

                var gapBll = new CapabilityGapBLL();
                await gapBll.UpsertAsync(gapEntity);
                LogHelper.Info(
                    $"[FailureAnalysis-RootCauseUpsert] project={projectKey}, errorPattern='{errorPattern}', " +
                    $"runHistoryId={runHistory.Id} → CapabilityGap table upserted");
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[FailureAnalysis-RootCauseUpsert] failed for RunHistoryId={runHistory.Id}: {ex.Message}");
                /* 不影响主流程 */
            }
        }

        /// <summary>
        /// 从 WhatFailed 提取 ErrorPattern（取首行作为错误模式签名）。
        /// 例如 "[Step 3] [Locator] Element not visible" → "Element not visible"
        /// </summary>
        private static string ExtractErrorPattern(string whatFailed)
        {
            if (string.IsNullOrWhiteSpace(whatFailed))
                return null;
            /* 取首行 */
            var firstLine = whatFailed.Split('\n').FirstOrDefault(l => !string.IsNullOrWhiteSpace(l));
            if (string.IsNullOrWhiteSpace(firstLine))
                return null;
            /* 移除 [Step N] [Category] 前缀，保留核心错误信息 */
            var cleaned = System.Text.RegularExpressions.Regex.Replace(
                firstLine, @"^\[Step\s*\d+\]\s*\[[^\]]+\]\s*", "", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            return string.IsNullOrWhiteSpace(cleaned) ? firstLine.Trim() : cleaned.Trim();
        }

        /// <summary>
        /// Build structured analysis from DebugInfo entries.
        /// Returns null if no DebugInfo data available.
        /// </summary>
        private async Task<AiAnalysisResult> GetDebugAnalysisAsync(
            long testCaseId, long suiteId,
            TestCaseRunHistoryEntity runHistory)
        {
            if (string.IsNullOrEmpty(runHistory.RunGuid))
            {
                LogHelper.Debug($"GetDebugAnalysisAsync: RunHistoryId={runHistory.Id} has no RunGuid, skipping");
                return null;
            }

            var debugResult = await _debugInfoBll.GetRunDebugInfoByGuidAsync(runHistory.RunGuid);
            if (debugResult?.Data == null || !debugResult.Data.Any())
            {
                LogHelper.Debug($"GetDebugAnalysisAsync: no DebugInfo entries for RunGuid={runHistory.RunGuid}");
                return null;
            }

            var allEntries = debugResult.Data;
            var errorEntries = allEntries.Where(e => e.Severity >= (int)DebugInfoSeverity.Error).ToList();

            if (!errorEntries.Any())
            {
                LogHelper.Debug($"GetDebugAnalysisAsync: {allEntries.Count} DebugInfo entries but 0 errors for RunGuid={runHistory.RunGuid}");
                return null;
            }

            LogHelper.Info($"GetDebugAnalysisAsync: RunGuid={runHistory.RunGuid}, TotalEntries={allEntries.Count}, ErrorEntries={errorEntries.Count}, TestCaseId={testCaseId}, SuiteId={suiteId}");

            // Build structured error items
            var errorItems = errorEntries.Select(e => new DebugInfoErrorItem
            {
                StepNo = e.StepNo ?? 0,
                Category = e.Category,
                Severity = e.Severity >= (int)DebugInfoSeverity.Error ? "Error" : "Warn",
                Message = e.Message,
                Detail = e.Detail,
                Suggestion = e.Suggestion,
                ExpectedValue = e.ExpectedValue,
                ActualValue = e.ActualValue,
                ExecutionSource = e.ProviderTestCaseName,
                Phase = null,
                StackTrace = e.StackTrace,
                RunGuid = e.RunGuid ?? runHistory.RunGuid
            }).ToList();

            // WhatFailed: aggregate error messages (only real step errors, not Info-level noise)
            var stepLevelErrors = errorEntries
                .Where(e => e.StepNo.HasValue && e.StepNo.Value > 0)
                .OrderBy(e => e.StepNo.Value)
                .ToList();

            var whatFailed = new StringBuilder();
            if (stepLevelErrors.Any())
            {
                foreach (var error in stepLevelErrors)
                {
                    var detail = error.ActualValue ?? error.Message ?? "";
                    whatFailed.AppendLine($"[Step {error.StepNo}] [{error.Category}] {detail}");
                }
            }
            else
            {
                // Fallback: use all error entries
                foreach (var error in errorEntries)
                {
                    var stepLabel = error.StepNo.HasValue ? $"[Step {error.StepNo}] " : "";
                    whatFailed.AppendLine($"{stepLabel}[{error.Category}] {error.Message}");
                }
            }

            // WhyItFailed: causal chain analysis
            var whyItFailed = BuildCausalChain(errorEntries, allEntries);

            // QuickFix: aggregate suggestions (only from Error/Warn entries with StepNo > 0)
            var quickFix = new StringBuilder();
            var fixEntries = allEntries
                .Where(e => !string.IsNullOrEmpty(e.Suggestion)
                         && e.Severity >= (int)DebugInfoSeverity.Warn
                         && e.StepNo.HasValue && e.StepNo.Value > 0)
                .OrderBy(e => e.StepNo.Value)
                .ToList();

            foreach (var entry in fixEntries)
            {
                quickFix.AppendLine($"- Step {entry.StepNo}: {entry.Suggestion}");
            }

            // If no step-level suggestions, try error entries
            if (quickFix.Length == 0)
            {
                foreach (var entry in errorEntries.Where(e => !string.IsNullOrEmpty(e.Suggestion)))
                {
                    var stepLabel = entry.StepNo.HasValue ? $"Step {entry.StepNo}: " : "";
                    quickFix.AppendLine($"- {stepLabel}{entry.Suggestion}");
                }
            }

            // CopyForAiText: prompt template (with ExecutionTrace timeline)
            List<ExecutionTraceEntity> traces = null;
            try
            {
                traces = await _traceService.GetByRunGuid(runHistory.RunGuid);
            }
            catch (Exception traceEx)
            {
                LogHelper.Warn($"GetDebugAnalysisAsync: failed to load ExecutionTrace: {traceEx.Message}");
            }

            // Historical pattern: check if this step failed in previous runs
            string historicalPattern = null;
            try
            {
                historicalPattern = await BuildHistoricalPatternAsync(testCaseId, suiteId, stepLevelErrors);
            }
            catch (Exception histEx)
            {
                LogHelper.Warn($"GetDebugAnalysisAsync: historical pattern check failed: {histEx.Message}");
            }

            var copyForAiText = BuildCopyForAiPrompt(
                runHistory.TestName ?? "",
                suiteId,
                runHistory.RunGuid,
                errorItems,
                allEntries.Select(e => new DebugInfoErrorItem
                {
                    StepNo = e.StepNo ?? 0,
                    Category = e.Category,
                    Severity = e.Severity >= (int)DebugInfoSeverity.Error ? "Error" : "Warn",
                    Message = e.Message,
                    Detail = e.Detail,
                    Suggestion = e.Suggestion,
                    ExpectedValue = e.ExpectedValue,
                    ActualValue = e.ActualValue,
                    ExecutionSource = e.ProviderTestCaseName,
                    Phase = null,
                    StackTrace = e.StackTrace,
                    RunGuid = e.RunGuid ?? runHistory.RunGuid
                }).ToList(),
                traces,
                historicalPattern);

            return new AiAnalysisResult
            {
                WhatFailed = whatFailed.ToString().TrimEnd(),
                WhyItFailed = whyItFailed,
                QuickFix = quickFix.Length > 0 ? quickFix.ToString().TrimEnd() : null,
                CopyForAiText = copyForAiText,
                Errors = errorItems,
                // Backward compatible: fill legacy fields
                IssueSummary = whatFailed.ToString().TrimEnd(),
                AiSuggestion = quickFix.Length > 0 ? quickFix.ToString().TrimEnd() : whyItFailed
            };
        }

        /// <summary>
        /// Build causal chain from DebugInfo entries (AI-assistant-style "I found the problem").
        /// Only considers Error-severity entries with valid StepNo; filters out
        /// Info-level noise (BrowserLifecycle, Container, etc.).
        /// </summary>
        private string BuildCausalChain(List<DebugInfoEntry> errorEntries, List<DebugInfoEntry> allEntries)
        {
            if (!errorEntries.Any()) return null;

            var sb = new StringBuilder();

            // Filter: only real step-level errors (StepNo > 0, not BrowserLifecycle/Container noise)
            var stepErrors = errorEntries
                .Where(e => e.StepNo.HasValue && e.StepNo.Value > 0)
                .OrderBy(e => e.StepNo.Value)
                .ToList();

            // Fallback: if no step-level errors, use whatever we have
            if (!stepErrors.Any())
                stepErrors = errorEntries.Where(e => e.StepNo.HasValue).ToList();

            if (!stepErrors.Any())
                return "Test execution failed but no step-level error details were captured. Check the execution logs.";

            var firstError = stepErrors.First();
            var firstStepLabel = $"Step {firstError.StepNo}";

            // --- Root cause: first failed step with specific error ---
            sb.AppendLine($"I found the problem — {firstStepLabel} failed: {firstError.ActualValue ?? firstError.Message}");

            // --- Frontend validation: extract field + value ---
            if (firstError.ActualValue?.Contains("Frontend validation failed") == true ||
                firstError.Message?.Contains("Frontend validation") == true)
            {
                var detail = firstError.ActualValue ?? firstError.Message ?? "";
                // Try to extract the input value from the step action
                var actionEntry = allEntries.FirstOrDefault(e =>
                    e.StepNo == firstError.StepNo &&
                    e.Severity < (int)DebugInfoSeverity.Error &&
                    !string.IsNullOrEmpty(e.Detail));
                if (actionEntry != null)
                {
                    sb.AppendLine($"  Step action: {actionEntry.Detail}");
                }
            }

            // --- Cascade: later steps skipped due to this failure ---
            var failedStepNos = stepErrors.Select(e => e.StepNo.Value).ToList();
            var firstFailedStep = failedStepNos.First();
            var skippedSteps = allEntries
                .Where(e => e.Severity < (int)DebugInfoSeverity.Error
                         && e.StepNo.HasValue
                         && e.StepNo.Value > firstFailedStep
                         && (e.Message?.Contains("skip", StringComparison.OrdinalIgnoreCase) == true
                             || e.Message?.Contains("deferred", StringComparison.OrdinalIgnoreCase) == true))
                .Select(e => e.StepNo.Value)
                .OrderBy(n => n)
                .ToList();

            if (skippedSteps.Any())
            {
                sb.AppendLine($"  This caused Step(s) {string.Join(", ", skippedSteps)} to be skipped (cascade failure)");
            }

            // --- Multiple failed steps ---
            if (stepErrors.Count > 1)
            {
                sb.AppendLine($"  Total {stepErrors.Count} step(s) failed: {string.Join(", ", stepErrors.Select(e => $"Step {e.StepNo}"))}");
                foreach (var err in stepErrors.Skip(1))
                {
                    var reason = err.ActualValue ?? err.Message ?? "";
                    sb.AppendLine($"  - Step {err.StepNo}: {reason}");
                }
            }

            // --- Variable causal chain ---
            var variableErrors = errorEntries
                .Where(e => e.Category == "Variable" || e.Category == "Dependency")
                .ToList();

            foreach (var ve in variableErrors)
            {
                if (!string.IsNullOrEmpty(ve.ProviderTestCaseName))
                {
                    sb.AppendLine($"Variable issue: provider case '{ve.ProviderTestCaseName}' did not produce the expected value for '{ve.ExpectedValue}'");
                }
            }

            return sb.ToString().TrimEnd();
        }

        /// <summary>
        /// Build Copy-for-AI prompt template for external AI tools (Trae/Cursor/Claude/DeepSeek).
        /// Concise, structured, with timeline + script diagnosis + historical pattern.
        /// </summary>
        private string BuildCopyForAiPrompt(
            string testCaseName, long suiteId, string runGuid,
            List<DebugInfoErrorItem> errors,
            List<DebugInfoErrorItem> allEntries,
            List<ExecutionTraceEntity> traces,
            string historicalPattern)
        {
            var sb = new StringBuilder();
            sb.AppendLine("## Task");
            sb.AppendLine("Analyze the following test execution failure and suggest a fix.");
            sb.AppendLine();

            // --- Error: concise, one line per failure, with MCP tool name + raw error ---
            sb.AppendLine("## Error");
            foreach (var error in errors.Where(e => e.Severity == "Error").OrderBy(e => e.StepNo))
            {
                var rawError = error.ActualValue ?? error.Message;
                // Extract MCP tool name from Category or ExecutionSource for quick triage
                var toolName = !string.IsNullOrEmpty(error.ExecutionSource) ? error.ExecutionSource : error.Category;
                sb.AppendLine($"- [Step {error.StepNo}] [{toolName}] {rawError}");
            }
            sb.AppendLine();

            // --- Failed Step Details: action + script diagnosis ---
            sb.AppendLine("## Failed Step Details");
            foreach (var error in errors.Where(e => e.Severity == "Error").OrderBy(e => e.StepNo))
            {
                sb.AppendLine($"### Step {error.StepNo}");
                if (!string.IsNullOrEmpty(error.Detail))
                    sb.AppendLine(error.Detail);
                if (!string.IsNullOrEmpty(error.ExpectedValue))
                    sb.AppendLine($"Expected: {error.ExpectedValue}");

                // Script diagnosis: identify which wait_for likely timed out
                var scriptDiagnosis = DiagnoseScript(error.Detail, error.ActualValue ?? error.Message);
                if (!string.IsNullOrEmpty(scriptDiagnosis))
                    sb.AppendLine($"**Script Diagnosis:** {scriptDiagnosis}");
                sb.AppendLine();
            }

            // --- Timeline: from ExecutionTrace ---
            if (traces != null && traces.Any())
            {
                var failedStepNos = errors.Where(e => e.Severity == "Error" && e.StepNo > 0)
                    .Select(e => e.StepNo).ToList();
                var firstFailedStep = failedStepNos.Any() ? failedStepNos.Min() : int.MaxValue;

                // All step traces up to and including the first failure
                var stepTraces = traces
                    .Where(t => t.Phase != null && t.Phase.StartsWith("Phase3_Step"))
                    .OrderBy(t => t.StartTime)
                    .ToList();

                if (stepTraces.Any())
                {
                    sb.AppendLine("## Timeline");
                    foreach (var trace in stepTraces)
                    {
                        // Extract step number from Phase like "Phase3_Step14"
                        var stepNoStr = trace.Phase.Replace("Phase3_Step", "");
                        int stepNo = 0;
                        int.TryParse(stepNoStr, out stepNo);
                        var isFailed = stepNo == firstFailedStep;
                        var duration = trace.DurationMs.HasValue ? $"{trace.DurationMs.Value / 1000.0:F1}s" : "?";
                        var status = trace.Status == "Success" ? "OK" : "FAIL";
                        var action = ExtractActionFromOutput(trace.OutputSnapshot);
                        var marker = isFailed ? " **<-- FIRST FAILURE**" : "";
                        sb.AppendLine($"- Step {stepNo} [{status}] {duration} — {action}{marker}");

                        if (stepNo >= firstFailedStep && firstFailedStep < int.MaxValue) break;
                    }
                    sb.AppendLine();
                }
            }

            // --- Historical Pattern ---
            if (!string.IsNullOrEmpty(historicalPattern))
            {
                sb.AppendLine("## Historical Pattern");
                sb.AppendLine(historicalPattern);
                sb.AppendLine();
            }

            // --- Variables ---
            var variableEntries = allEntries.Where(e => e.Category == "Variable").ToList();
            if (variableEntries.Any())
            {
                sb.AppendLine("## Variables");
                foreach (var v in variableEntries)
                {
                    sb.AppendLine($"- {v.Message}");
                }
                sb.AppendLine();
            }

            // --- DOM Audit Context (from audit_dom tool, written on case failure) ---
            var domAuditEntries = allEntries.Where(e => e.Category == "DomAudit").ToList();
            if (domAuditEntries.Any())
            {
                sb.AppendLine("## DOM Audit (captured at failure time)");
                foreach (var da in domAuditEntries)
                {
                    // Only include the concise diagnostic clue (Message), not the full JSON snapshot
                    if (!string.IsNullOrEmpty(da.Message))
                        sb.AppendLine($"- {da.Message}");
                    if (!string.IsNullOrEmpty(da.Suggestion))
                        sb.AppendLine($"  Suggestion: {da.Suggestion}");
                }
                sb.AppendLine();
            }

            // --- Infrastructure Crash Evidence (highest priority for root cause) ---
            var crashEntries = allEntries
                .Where(e => e.Category == "System"
                         && e.Severity == "Error"
                         && (e.Message?.StartsWith("[INFRASTRUCTURE_CRASH]") == true
                             || e.Message?.StartsWith("[MCP_SERVER_UNREACHABLE]") == true
                             || e.Message?.StartsWith("[BACKEND_CRASH]") == true
                             || e.Message?.StartsWith("[BROWSER_CRASH]") == true))
                .ToList();
            if (crashEntries.Any())
            {
                sb.AppendLine("## Infrastructure Crash (ROOT CAUSE — server/process crash)");
                foreach (var crash in crashEntries)
                {
                    sb.AppendLine($"- {crash.Message}");
                    if (!string.IsNullOrEmpty(crash.Detail))
                    {
                        var crashDetail = crash.Detail;
                        if (crashDetail.Length > 1000)
                            crashDetail = crashDetail.Substring(0, 1000) + "...(truncated)";
                        sb.AppendLine($"  Detail: {crashDetail}");
                    }
                    if (!string.IsNullOrEmpty(crash.StackTrace))
                    {
                        var stack = crash.StackTrace;
                        if (stack.Length > 600)
                            stack = stack.Substring(0, 600) + "...(truncated)";
                        sb.AppendLine($"  Stack: {stack}");
                    }
                }
                sb.AppendLine();
            }

            // --- Stack Traces (for non-crash errors, top frames only) ---
            var entriesWithStack = allEntries
                .Where(e => !string.IsNullOrEmpty(e.StackTrace)
                         && e.Severity == "Error")
                .ToList();
            if (entriesWithStack.Any())
            {
                sb.AppendLine("## Stack Traces (top frames)");
                foreach (var sw in entriesWithStack)
                {
                    var stack = sw.StackTrace;
                    if (stack.Length > 500)
                        stack = stack.Substring(0, 500) + "...(truncated)";
                    var stepLabel = sw.StepNo > 0 ? $"Step {sw.StepNo}" : "Orchestrator";
                    sb.AppendLine($"- [{stepLabel}] {stack}");
                }
                sb.AppendLine();
            }

            // --- Exploration Trail (probe paths from executor) ---
            var trailEntries = allEntries
                .Where(e => e.Detail?.Contains("Exploration Trail:") == true)
                .ToList();
            if (trailEntries.Any())
            {
                sb.AppendLine("## Exploration Trail (probe paths attempted by executor)");
                foreach (var te in trailEntries)
                {
                    var trailLine = te.Detail.Split('\n')
                        .FirstOrDefault(l => l.StartsWith("Exploration Trail:"));
                    if (!string.IsNullOrEmpty(trailLine))
                    {
                        var trail = trailLine.Substring("Exploration Trail:".Length).Trim();
                        if (trail.Length > 400)
                            trail = trail.Substring(0, 400) + "...(truncated)";
                        sb.AppendLine($"- Step {te.StepNo}: {trail}");
                    }
                }
                sb.AppendLine();
            }

            // --- Quick Fix (only output if there are actual suggestions) ---
            var quickFixItems = errors.Where(e => !string.IsNullOrEmpty(e.Suggestion)).OrderBy(e => e.StepNo).ToList();
            if (quickFixItems.Any())
            {
                sb.AppendLine("## Quick Fix (rule-based)");
                foreach (var error in quickFixItems)
                {
                    sb.AppendLine($"- Step {error.StepNo}: {error.Suggestion}");
                }
                sb.AppendLine();
            }

            sb.AppendLine("## What I need");
            sb.AppendLine("1. Root cause: why did the failed step fail? (e.g., wrong action type, locator mismatch, page not loaded, element is link not input)");
            sb.AppendLine("2. Concrete fix: what should the step description, MCP tool args, or script change to?");
            sb.AppendLine();

            sb.AppendLine("## Meta");
            sb.AppendLine($"- TestCase: {testCaseName}");
            sb.AppendLine($"- SuiteId: {suiteId}");
            sb.AppendLine($"- RunGuid: {runGuid}");

            return sb.ToString();
        }

        /// <summary>
        /// Diagnose which part of the generated script likely caused the failure.
        /// For timeout errors, identifies the specific wait_for that timed out.
        /// </summary>
        private static string DiagnoseScript(string detail, string errorMessage)
        {
            if (string.IsNullOrEmpty(detail) || string.IsNullOrEmpty(errorMessage)) return null;

            // Timeout diagnosis
            if (errorMessage.Contains("Timeout", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("timeout", StringComparison.OrdinalIgnoreCase))
            {
                var diagnosis = new List<string>();

                // Count wait_for calls
                var waitCount = CountOccurrences(detail, "wait_for");
                if (waitCount > 0)
                    diagnosis.Add($"Script has {waitCount} wait_for call(s)");

                // Identify which selector might be the bottleneck
                var selectors = ExtractSelectors(detail);
                if (selectors.Any())
                    diagnosis.Add($"Selectors targeted: {string.Join(", ", selectors.Take(5))}");

                // Check for networkidle wait (common timeout source)
                if (detail.Contains("networkidle", StringComparison.OrdinalIgnoreCase))
                    diagnosis.Add("⚠ 'networkidle' wait is often too strict — consider 'domcontentloaded' instead");

                // Check for generic selectors
                if (detail.Contains("div.el-select__wrapper") || detail.Contains("div.el-select-dropdown"))
                    diagnosis.Add("Element Plus dropdown selectors detected — dropdown may not be open yet");

                return string.Join("; ", diagnosis);
            }

            // Frontend validation diagnosis
            if (errorMessage.Contains("Frontend validation failed", StringComparison.OrdinalIgnoreCase))
            {
                return "The input value already exists in the system. Use a unique value with {timestamp} or {random} variable.";
            }

            // Strict mode diagnosis
            if (errorMessage.Contains("strict mode", StringComparison.OrdinalIgnoreCase))
            {
                return "Locator matched multiple elements. The script needs a more specific selector (add .first, or narrow the CSS).";
            }

            return null;
        }

        private static int CountOccurrences(string text, string pattern)
        {
            if (string.IsNullOrEmpty(text)) return 0;
            int count = 0, idx = 0;
            while ((idx = text.IndexOf(pattern, idx, StringComparison.OrdinalIgnoreCase)) >= 0)
            {
                count++;
                idx += pattern.Length;
            }
            return count;
        }

        /// <summary>
        /// Extract CSS selectors from generated script for diagnosis.
        /// </summary>
        private static List<string> ExtractSelectors(string script)
        {
            var selectors = new List<string>();
            if (string.IsNullOrEmpty(script)) return selectors;

            // Match patterns like locator('...'), page.locator('...')
            var matches = System.Text.RegularExpressions.Regex.Matches(
                script, @"(?:locator|\.locator)\s*\(\s*['""]([^'""]+)['""]");
            foreach (System.Text.RegularExpressions.Match m in matches)
            {
                var sel = m.Groups[1].Value;
                if (!selectors.Contains(sel))
                    selectors.Add(sel);
            }
            return selectors;
        }

        /// <summary>
        /// Extract step action from ExecutionTrace OutputSnapshot JSON.
        /// </summary>
        private static string ExtractActionFromOutput(string outputSnapshot)
        {
            if (string.IsNullOrEmpty(outputSnapshot)) return "(unknown)";
            try
            {
                var obj = Newtonsoft.Json.JsonConvert.DeserializeObject<dynamic>(outputSnapshot);
                return obj?.action ?? "(unknown)";
            }
            catch
            {
                return "(unknown)";
            }
        }

        /// <summary>
        /// Check if the same step has failed in previous runs (historical pattern).
        /// </summary>
        private async Task<string> BuildHistoricalPatternAsync(
            long testCaseId, long suiteId,
            List<DebugInfoEntry> stepLevelErrors)
        {
            if (!stepLevelErrors.Any()) return null;

            var failedStepNos = stepLevelErrors
                .Where(e => e.StepNo.HasValue && e.StepNo.Value > 0)
                .Select(e => e.StepNo.Value)
                .Distinct()
                .ToList();

            if (!failedStepNos.Any()) return null;

            // Get recent failed traces for this test case
            var recentTraces = await _traceService.GetList(new ExecutionTraceListParam
            {
                TestCaseId = testCaseId,
                SuiteId = suiteId,
                Status = "Failed"
            });

            if (recentTraces == null || !recentTraces.Any()) return null;

            var sb = new StringBuilder();
            var stepFailureCounts = new Dictionary<int, int>();

            foreach (var trace in recentTraces.Take(20))
            {
                if (trace.Phase == null || !trace.Phase.StartsWith("Phase3_Step")) continue;
                var stepNoStr = trace.Phase.Replace("Phase3_Step", "");
                int stepNo;
                if (!int.TryParse(stepNoStr, out stepNo)) continue;

                if (!stepFailureCounts.ContainsKey(stepNo))
                    stepFailureCounts[stepNo] = 0;
                stepFailureCounts[stepNo]++;
            }

            // Only report steps that failed in the current run AND historically
            foreach (var stepNo in failedStepNos)
            {
                if (stepFailureCounts.TryGetValue(stepNo, out int count) && count > 0)
                {
                    sb.AppendLine($"- Step {stepNo} has failed {count} time(s) in recent runs — this is a recurring issue");
                }
            }

            return sb.Length > 0 ? sb.ToString().TrimEnd() : null;
        }

        /// <summary>
        /// Trigger async analysis.
        /// Uses DebugInfo rule engine instead of Dify.
        /// Always re-analyzes (rule engine is cheap, no API call).
        /// </summary>
        public async Task TriggerAnalysisAsync(long runHistoryId)
        {
            try
            {
                var runHistory = await _runHistoryService.GetEntity(runHistoryId);
                if (runHistory == null) return;

                // Use DebugInfo rule engine (not Dify)
                if (string.IsNullOrEmpty(runHistory.RunGuid))
                {
                    LogHelper.Warn($"TriggerDebugAnalysis: RunHistoryId={runHistoryId} has no RunGuid, skipping");
                    return;
                }

                var debugResult = await GetDebugAnalysisAsync(
                    runHistory.TestCaseId,
                    runHistory.SuiteId,
                    runHistory);

                if (debugResult != null)
                {
                    await WriteAnalysisToDbAsync(runHistory, debugResult);
                    LogHelper.Info($"TriggerDebugAnalysis completed: RunHistoryId={runHistoryId}, RootCause={debugResult.WhyItFailed?.Substring(0, Math.Min(80, debugResult.WhyItFailed?.Length ?? 0))}");
                }
                else
                {
                    LogHelper.Warn($"TriggerDebugAnalysis: no DebugInfo data for RunHistoryId={runHistoryId}, RunGuid={runHistory.RunGuid}");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"FailureAnalysisBLL.TriggerAnalysisAsync failed for RunHistoryId={runHistoryId}: {ex.Message}", ex);
            }
        }

        // ====================================================================================
        // Spec B2: Harness-to-runtime classification bridge.
        //
        // The harness pipeline (CN_Digital_AITesting_MCPPlaywrightCMP) runs offline and
        // produces notes/{project}/harness/failure_classification_report.json, which
        // classifies each failed case (e.g. button_not_found, routing_error). This block
        // bridges that offline classification into the runtime FailureAnalysis 3-section
        // output (WhatFailed / WhyItFailed / QuickFix) so the AI Suggestion modal can
        // surface the harness's root-cause category alongside the DebugInfo-based analysis.
        //
        // Design rule: the harness classification is SUPPLEMENTARY. It only appends to
        // WhyItFailed/QuickFix — it never replaces the DebugInfo analysis. If the file is
        // missing, malformed, or no entry matches, the existing analysis is returned
        // unchanged (see graceful-return contract in GetHarnessClassificationAsync).
        // ====================================================================================

        /// <summary>
        /// CMP repo root, where the notes/{project}/harness/ tree lives.
        /// Mirrors PrecheckRerunBLL.PythonWorkingDirectory: env-var override first, then a
        /// relative path walked up from AppContext.BaseDirectory (the backend bin dir) to
        /// the sibling CN_Digital_AITesting_MCPPlaywrightCMP repo.
        /// </summary>
        private static string CmpRepoRoot =>
            Environment.GetEnvironmentVariable("HARNESS_SCRIPTS_DIR")
            ?? Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..",
                "..", "..", "CN_Digital_AITesting_MCPPlaywrightCMP"));

        /// <summary>
        /// Enrich the 3-section analysis with the harness pipeline's offline classification.
        /// Appends to WhyItFailed / QuickFix (never replaces). No-op if no classification is
        /// found or anything goes wrong — the existing DebugInfo analysis is preserved.
        /// </summary>
        private async Task EnrichWithHarnessClassificationAsync(
            AiAnalysisResult result, TestCaseRunHistoryEntity runHistory)
        {
            try
            {
                if (result == null || runHistory == null) return;

                string testCaseName = runHistory.TestName;
                long projectId = runHistory.ProjectId;

                var classification = await GetHarnessClassificationAsync(testCaseName, projectId);
                if (classification == null)
                    return; // No harness classification — leave existing analysis unchanged.

                // routing_error (classification_id == 9): root cause is in the routing layer
                // (nl_tools_registry.py _is_form_action), NOT in templates/locators. Call this
                // out explicitly so the fix is directed at the routing layer rather than at
                // template selectors (which would be a symptom-level fix).
                if (classification.ClassificationId == 9)
                {
                    result.QuickFix = AppendLine(result.QuickFix,
                        $"[Harness Classification] routing_error (Class 9) — fix in nl_tools_registry.py _is_form_action. Suggestion: {classification.SuggestedAction}");
                    result.WhyItFailed = AppendLine(result.WhyItFailed,
                        "routing_error (Class 9) detected by harness — root cause is in routing layer, not templates/locators.");
                }
                else
                {
                    result.QuickFix = AppendLine(result.QuickFix,
                        $"[Harness Classification] {classification.ClassificationName} (Class {classification.ClassificationLetter}) — {classification.SuggestedAction}");
                }

                LogHelper.Info(
                    $"[FailureAnalysis-HarnessBridge] Enriched analysis with harness classification " +
                    $"id={classification.ClassificationId}, name={classification.ClassificationName}, " +
                    $"testCase='{testCaseName}', runHistoryId={runHistory.Id}");
            }
            catch (Exception ex)
            {
                // Non-critical: harness enrichment is supplementary. Log and continue —
                // the existing DebugInfo-based analysis is still returned to the caller.
                LogHelper.Warn(
                    $"[FailureAnalysis-HarnessBridge] EnrichWithHarnessClassificationAsync failed " +
                    $"for RunHistoryId={runHistory?.Id}: {ex.Message}");
            }
        }

        /// <summary>
        /// Read notes/{project}/harness/failure_classification_report.json and return the
        /// classification entry whose case_name matches testCaseName.
        ///
        /// Graceful-return contract: returns null (and logs a warning) when:
        ///   - testCaseName is empty or projectId is invalid,
        ///   - the project slug cannot be resolved,
        ///   - the report file is missing,
        ///   - the JSON is malformed,
        ///   - or no entry matches testCaseName.
        /// The caller must treat null as "no harness data available" and leave the existing
        /// analysis untouched.
        /// </summary>
        /// <param name="testCaseName">Test case name to match against the report's case_name.</param>
        /// <param name="projectId">ProjectId used to resolve the project slug (e.g. "testing_coworker")
        /// so the per-project notes directory can be located.</param>
        private async Task<HarnessClassificationEntry> GetHarnessClassificationAsync(
            string testCaseName, long projectId)
        {
            if (string.IsNullOrWhiteSpace(testCaseName) || projectId <= 0)
                return null;

            try
            {
                string projectSlug = await ResolveProjectNameAsync(projectId);
                if (string.IsNullOrEmpty(projectSlug) || projectSlug == "unknown")
                {
                    LogHelper.Warn(
                        $"[FailureAnalysis-HarnessBridge] Cannot resolve project slug for " +
                        $"projectId={projectId} — skipping harness classification lookup");
                    return null;
                }

                string reportPath = Path.Combine(CmpRepoRoot, "notes", projectSlug, "harness",
                    "failure_classification_report.json");
                if (!File.Exists(reportPath))
                {
                    LogHelper.Debug(
                        $"[FailureAnalysis-HarnessBridge] failure_classification_report.json " +
                        $"not found at {reportPath} — skipping harness classification");
                    return null;
                }

                string json = await File.ReadAllTextAsync(reportPath);
                var entries = JsonConvert.DeserializeObject<List<HarnessClassificationEntry>>(json);
                if (entries == null || entries.Count == 0)
                {
                    LogHelper.Debug(
                        $"[FailureAnalysis-HarnessBridge] Report at {reportPath} contained no entries");
                    return null;
                }

                // Match by case_name (ordinal ignore-case, matching the convention in
                // PrecheckRerunBLL.MatchCaseByName). Returns the first match.
                var match = entries.FirstOrDefault(e =>
                    !string.IsNullOrEmpty(e.CaseName) &&
                    string.Equals(e.CaseName, testCaseName, StringComparison.OrdinalIgnoreCase));

                if (match == null)
                {
                    LogHelper.Debug(
                        $"[FailureAnalysis-HarnessBridge] No classification entry matched " +
                        $"testCaseName='{testCaseName}' in {reportPath}");
                }
                return match;
            }
            catch (Exception ex)
            {
                // Malformed JSON, IO error, etc. — never break the runtime analysis.
                LogHelper.Warn(
                    $"[FailureAnalysis-HarnessBridge] GetHarnessClassificationAsync failed for " +
                    $"testCaseName='{testCaseName}', projectId={projectId}: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Resolve a ProjectId to a project slug (e.g. "testing_coworker", "flow", "oneforma")
        /// matching the notes/{project}/harness directory layout. Mirrors
        /// PrecheckRerunBLL.ResolveProjectNameAsync (ProjectEntity.Name ->
        /// CapabilityGapBLL.NormalizeProjectName). Returns "unknown" on any failure.
        /// </summary>
        private async Task<string> ResolveProjectNameAsync(long projectId)
        {
            try
            {
                var result = await _projectBll.GetEntity(projectId);
                if (result?.Data == null || string.IsNullOrEmpty(result.Data.Name))
                    return "unknown";
                return CapabilityGapBLL.NormalizeProjectName(result.Data.Name);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[FailureAnalysis-HarnessBridge] ResolveProjectNameAsync failed for " +
                    $"projectId={projectId}: {ex.Message}");
                return "unknown";
            }
        }

        /// <summary>
        /// Append a single line to a (possibly null/empty) string, using '\n' as separator.
        /// Keeps WhyItFailed / QuickFix formatting consistent with the rest of the analysis.
        /// </summary>
        private static string AppendLine(string existing, string line)
        {
            if (string.IsNullOrEmpty(line)) return existing;
            return string.IsNullOrEmpty(existing) ? line : existing + "\n" + line;
        }

        /// <summary>
        /// DTO for a single entry in notes/{project}/harness/failure_classification_report.json.
        /// Each entry maps one failed case to a classification (id/letter/name) plus a
        /// suggested fix action. Property names map the JSON snake_case keys via [JsonProperty].
        /// </summary>
        private class HarnessClassificationEntry
        {
            [JsonProperty("case_name")]
            public string CaseName { get; set; }

            [JsonProperty("classification_id")]
            public int ClassificationId { get; set; }

            [JsonProperty("classification_letter")]
            public string ClassificationLetter { get; set; }

            [JsonProperty("classification_name")]
            public string ClassificationName { get; set; }

            [JsonProperty("fix_target")]
            public string FixTarget { get; set; }

            [JsonProperty("fix_layer")]
            public string FixLayer { get; set; }

            [JsonProperty("evidence")]
            public string Evidence { get; set; }

            [JsonProperty("suggested_action")]
            public string SuggestedAction { get; set; }
        }
    }
}
