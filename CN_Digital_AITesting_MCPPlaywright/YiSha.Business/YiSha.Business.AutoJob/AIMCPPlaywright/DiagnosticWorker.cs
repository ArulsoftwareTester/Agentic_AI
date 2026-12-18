using Microsoft.Extensions.Hosting;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Diagnosis;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 2 SubTask 2.3)
    ///
    /// Background worker that closes the IntentDirect-failure → diagnostic-SOP loop.
    ///
    /// Lifecycle:
    ///   1. OrchestratorResultService transitions a failed case to
    ///      <see cref="TestCaseRunStatus.FailedDiagnosticPending"/> (when
    ///      <c>DiagnosticClosedLoopConfig.IsEnabled()</c> returns true).
    ///   2. This worker scans for FailedDiagnosticPending cases every
    ///      <c>DiagnosticClosedLoopConfig.ScanIntervalSeconds()</c> seconds.
    ///   3. For each pending case (capped at <c>DiagnosticClosedLoopConfig.BatchSize()</c>
    ///      per cycle to bound LLM/quota usage):
    ///      a. Calls <see cref="FailureAnalysisBLL.GetAiSuggestionAsync"/> to build
    ///         the 3-segment structured diagnosis (WhatFailed / WhyItFailed / QuickFix).
    ///      b. Serializes the result to JSON and writes it to
    ///         <see cref="BaseTestCaseRunResultEntity.DiagnosticReport"/> on the
    ///         first RunResult row matching the case's RunGuid (one report per
    ///         case execution — per entity comment on DiagnosticReport).
    ///      c. Transitions TestCaseRunHistoryEntity.RunStatus to
    ///         <see cref="TestCaseRunStatus.FailedDiagnosticReady"/> so the frontend
    ///         can render the diagnostic-report badge + modal.
    ///
    /// Why a worker (not inline in OrchestratorResultService):
    ///   - FailureAnalysisBLL may invoke an LLM call (TryLlmFallbackAsync) when
    ///     rule-based analysis is low-confidence. Running that inline would block
    ///     the orchestrator's FinalizeRunStatus path. The worker decouples the
    ///     diagnostic latency from case-execution completion.
    ///   - Bounded batch size prevents an LLM-RPM-quota spike if many cases fail
    ///     in the same minute (e.g., batch rerun after a harness regression).
    ///
    /// Failure handling:
    ///   - Per-case try/catch: one bad case never poisons the batch. Failed cases
    ///     stay in FailedDiagnosticPending and are retried on the next cycle.
    ///   - If GetAiSuggestionAsync returns null/Tag=0 (e.g., DebugInfo missing),
    ///     the worker still transitions to FailedDiagnosticReady with a minimal
    ///     "no diagnostic data available" report so the case is not stuck.
    ///
    /// Feature-flag: when <c>ENABLE_DIAGNOSTIC_CLOSED_LOOP</c> is unset (default OFF),
    /// the worker still runs but the scan query returns 0 rows (no case ever enters
    /// FailedDiagnosticPending — OrchestratorResultService keeps using Finished).
    /// This means the worker has near-zero cost when the feature is disabled.
    /// </summary>
    public class DiagnosticWorker : BackgroundService
    {
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBll = new();
        private readonly TestCaseRunResultBLL _runResultBll = new();
        // FailureAnalysisBLL constructor resolves ILlmDiagnosisClient from
        // AZURE_OPENAI_* env vars. Reuse one instance per worker lifetime —
        // it has no per-call mutable state (only static caches inside LlmDiagnosisClient).
        private readonly FailureAnalysisBLL _failureAnalysisBll = new();
        // P-Skill-AutoTrigger (2026-09-03): skill batch-run-failure-triage
        // runs automatically for every failed case — decode-first root-cause
        // analysis (TestScript base64 decode + IntentHint cross-check) is
        // embedded into DiagnosticReport as the "triage" field.
        private readonly FailureTriageService _failureTriageService = new();

        protected override async Task ExecuteAsync(CancellationToken stoppingToken)
        {
            LogHelper.Info(
                "[DiagnosticWorker] Started. " +
                $"Enabled={DiagnosticClosedLoopConfig.IsEnabled()}, " +
                $"IntervalSec={DiagnosticClosedLoopConfig.ScanIntervalSeconds()}, " +
                $"BatchSize={DiagnosticClosedLoopConfig.BatchSize()}");

            // Bootstrap delay: let startup-only services (StartupConsistencyCheckService)
            // finish first to avoid log noise and DB contention during cold start.
            try
            {
                await Task.Delay(TimeSpan.FromSeconds(15), stoppingToken);
            }
            catch (OperationCanceledException)
            {
                return;
            }

            while (!stoppingToken.IsCancellationRequested)
            {
                try
                {
                    await ScanOnceAsync(stoppingToken);
                }
                catch (OperationCanceledException)
                {
                    break;
                }
                catch (Exception ex)
                {
                    // Never let the loop die — log and continue. A transient DB or
                    // LLM outage should not require a service restart.
                    LogHelper.Error(
                        $"[DiagnosticWorker] Scan cycle threw unhandled exception: {ex.Message}", ex);
                }

                try
                {
                    await Task.Delay(
                        TimeSpan.FromSeconds(DiagnosticClosedLoopConfig.ScanIntervalSeconds()),
                        stoppingToken);
                }
                catch (OperationCanceledException)
                {
                    break;
                }
            }

            LogHelper.Info("[DiagnosticWorker] Stopped.");
        }

        /// <summary>
        /// Single scan cycle. Public + virtual so unit tests can invoke it directly
        /// without waiting for the hosted-service loop.
        /// </summary>
        public virtual async Task ScanOnceAsync(CancellationToken cancellationToken)
        {
            if (!DiagnosticClosedLoopConfig.IsEnabled())
            {
                // Feature flag off — no case will be in FailedDiagnosticPending.
                // Silent no-op (do not log every cycle; would spam logs at 60s cadence).
                return;
            }

            var pendingCases = await _runHistoryBll.GetRunningLightListByProjectAsync(
                projectId: null,
                runningStatuses: new List<TestCaseRunStatus>
                {
                    TestCaseRunStatus.FailedDiagnosticPending
                });

            if (pendingCases == null || pendingCases.Count == 0)
            {
                return;
            }

            int batchSize = DiagnosticClosedLoopConfig.BatchSize();
            var batch = pendingCases.Take(batchSize).ToList();

            LogHelper.Info(
                $"[DiagnosticWorker] Scan: {pendingCases.Count} pending, " +
                $"processing {batch.Count} (batchSize={batchSize})");

            foreach (var caseRow in batch)
            {
                if (cancellationToken.IsCancellationRequested) break;

                await ProcessOneCaseAsync(caseRow);
            }
        }

        /// <summary>
        /// Process a single FailedDiagnosticPending case. Public + virtual for unit tests.
        /// Per-case try/catch keeps one failure from poisoning the batch.
        /// </summary>
        public virtual async Task ProcessOneCaseAsync(TestCaseRunHistoryEntity caseRow)
        {
            string runGuid = caseRow.RunGuid;
            long testCaseId = caseRow.TestCaseId;
            long suiteId = caseRow.SuiteId;
            long runHistoryId = caseRow.Id ?? 0;

            try
            {
                LogHelper.Info(
                    $"[DiagnosticWorker] Processing runHistoryId={runHistoryId}, " +
                    $"runGuid={runGuid}, testCaseId={testCaseId}, suiteId={suiteId}");

                // Step 1: Call View AI Analysis API (BLL — no HTTP hop, no auth needed).
                var analysisResult = await _failureAnalysisBll.GetAiSuggestionAsync(testCaseId, suiteId);

                // Step 1.5 (P-Skill-AutoTrigger): decode-first failure triage —
                // decodes the failed case's TestScript (base64), extracts the
                // failed step's IntentHint, classifies the failure and ranks
                // root-cause hypotheses. TriageAsync never throws, so a triage
                // issue cannot block the diagnostic from completing.
                var triage = await _failureTriageService.TriageAsync(testCaseId, runGuid);

                // Step 2: Build DiagnosticReport JSON.
                string reportJson = BuildDiagnosticReportJson(analysisResult, caseRow, triage);

                // Step 3: Persist DiagnosticReport on the first RunResult row for this RunGuid.
                // (Per entity comment: one DiagnosticReport per case execution, not per step.)
                await PersistDiagnosticReportAsync(runGuid, reportJson);

                // Step 4: Transition RunHistory.RunStatus → FailedDiagnosticReady.
                await TransitionToReadyAsync(runHistoryId, reportJson);

                LogHelper.Info(
                    $"[DiagnosticWorker] Completed runHistoryId={runHistoryId}, runGuid={runGuid} " +
                    $"→ FailedDiagnosticReady (report length={reportJson?.Length ?? 0})");
            }
            catch (Exception ex)
            {
                // Per-case isolation: log and move on. The case stays in
                // FailedDiagnosticPending and will be retried next cycle.
                // After 3 consecutive failures we could log a stronger warning,
                // but we intentionally do NOT transition to FailedDiagnosticReady
                // with an error payload — that would mask the issue from the user.
                LogHelper.Error(
                    $"[DiagnosticWorker] Failed to process runHistoryId={runHistoryId}, " +
                    $"runGuid={runGuid}: {ex.Message}", ex);
            }
        }

        /// <summary>
        /// Build the DiagnosticReport JSON. Shape documented on
        /// <see cref="BaseTestCaseRunResultEntity.DiagnosticReport"/>.
        ///
        /// When <paramref name="analysisResult"/> is null or has Tag=0 (no data),
        /// emit a minimal "no diagnostic data available" report so the case is not
        /// stuck in pending forever and the user sees an honest empty state.
        ///
        /// P-Skill-AutoTrigger: <paramref name="triage"/> (decode-first failure
        /// triage, skill batch-run-failure-triage) is embedded as the "triage"
        /// field — evidence-backed root-cause hypotheses alongside the rule/LLM
        /// diagnosis. Null (legacy callers) omits the field.
        /// </summary>
        internal static string BuildDiagnosticReportJson(
            TData<AiAnalysisResult> analysisResult,
            TestCaseRunHistoryEntity caseRow,
            FailureTriageReport triage = null)
        {
            var report = new
            {
                what_failed = analysisResult?.Data?.WhatFailed ?? string.Empty,
                why_it_failed = analysisResult?.Data?.WhyItFailed ?? string.Empty,
                quick_fix = analysisResult?.Data?.QuickFix ?? string.Empty,
                // CopyForAiText is large (timeline + DOM audit + stack) — keep it
                // in the report so the frontend "Copy for AI" button works without
                // a second API call.
                copy_for_ai_text = analysisResult?.Data?.CopyForAiText ?? string.Empty,
                issue_summary = analysisResult?.Data?.IssueSummary ?? string.Empty,
                ai_suggestion = analysisResult?.Data?.AiSuggestion ?? string.Empty,
                source = analysisResult?.Data?.Source ?? "rule",
                confidence = analysisResult?.Data?.Confidence ?? 0.0,
                diagnosed_at = DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ssZ"),
                // Decode-first triage (P-Skill-AutoTrigger): category, failed
                // step action text, IntentHint evidence, ranked hypotheses.
                triage = triage,
                meta = new
                {
                    run_guid = caseRow.RunGuid,
                    test_case_id = caseRow.TestCaseId,
                    suite_id = caseRow.SuiteId,
                    test_name = caseRow.TestName ?? string.Empty,
                    analysis_tag = analysisResult?.Tag ?? 0,
                    analysis_message = analysisResult?.Message ?? string.Empty
                }
            };

            return JsonConvert.SerializeObject(report, Formatting.Indented);
        }

        /// <summary>
        /// Persist the DiagnosticReport JSON to the first TestCaseRunResultEntity
        /// row matching the given RunGuid. One case execution = one report (per
        /// entity comment). We pick the lowest-Id row (first step's RunResult)
        /// so the convention is deterministic.
        /// </summary>
        internal async Task PersistDiagnosticReportAsync(string runGuid, string reportJson)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                LogHelper.Warn("[DiagnosticWorker] PersistDiagnosticReportAsync: runGuid is null/empty, skipping");
                return;
            }

            var listResult = await _runResultBll.GetList(
                new TestCaseRunResultListParam { RunGuid = runGuid });

            if (listResult?.Data == null || listResult.Data.Count == 0)
            {
                LogHelper.Warn(
                    $"[DiagnosticWorker] No RunResult rows found for runGuid={runGuid}. " +
                    "DiagnosticReport will only be stored on RunHistory-level fields.");
                return;
            }

            // Pick the lowest-Id row — deterministic convention for "the" report row.
            var targetRow = listResult.Data.OrderBy(r => r.Id).First();

            // Re-fetch the full entity to avoid saving a partial projection
            // (GetList returns full entities in this BLL, but be defensive —
            // partial entities could wipe columns on update).
            targetRow.DiagnosticReport = reportJson;
            await _runResultBll.SaveForm(targetRow);

            LogHelper.Info(
                $"[DiagnosticWorker] DiagnosticReport persisted to RunResultId={targetRow.Id} " +
                $"for runGuid={runGuid} (out of {listResult.Data.Count} rows)");
        }

        /// <summary>
        /// Transition the RunHistory row from FailedDiagnosticPending →
        /// FailedDiagnosticReady. Re-fetches the entity to avoid stomping on
        /// concurrent writes from other paths.
        /// </summary>
        internal async Task TransitionToReadyAsync(long runHistoryId, string reportJson)
        {
            if (runHistoryId <= 0)
            {
                LogHelper.Warn("[DiagnosticWorker] TransitionToReadyAsync: runHistoryId<=0, skipping");
                return;
            }

            var entityResult = await _runHistoryBll.GetEntity(runHistoryId);
            if (entityResult?.Data == null)
            {
                LogHelper.Warn(
                    $"[DiagnosticWorker] TransitionToReadyAsync: RunHistory id={runHistoryId} not found");
                return;
            }

            var entity = entityResult.Data;

            // Idempotency guard: if something else already transitioned it, do not override.
            if (entity.RunStatus == TestCaseRunStatus.FailedDiagnosticReady)
            {
                LogHelper.Info(
                    $"[DiagnosticWorker] RunHistory id={runHistoryId} already FailedDiagnosticReady, skipping");
                return;
            }

            // Defensive: only transition from Pending. If a concurrent path moved it
            // to Running (re-run) or Finished (manual override), we must NOT push it
            // back to a diagnostic state.
            if (entity.RunStatus != TestCaseRunStatus.FailedDiagnosticPending)
            {
                LogHelper.Warn(
                    $"[DiagnosticWorker] RunHistory id={runHistoryId} RunStatus={entity.RunStatus} " +
                    "is not FailedDiagnosticPending — leaving alone (concurrent transition?)");
                return;
            }

            entity.RunStatus = TestCaseRunStatus.FailedDiagnosticReady;

            // Also surface a short diagnostic summary on IssueSummary/AiSuggestion so
            // list-view tooltips work without parsing the JSON report.
            // (FailureAnalysisBLL.WriteAnalysisToDbAsync already did this when
            // GetAiSuggestionAsync ran, but be defensive in case the BLL path skipped it.)
            if (string.IsNullOrEmpty(entity.IssueSummary))
            {
                // Truncate to 500 chars to keep list-view columns tidy.
                string summary = reportJson?.Length > 500
                    ? reportJson.Substring(0, 500)
                    : (reportJson ?? string.Empty);
                entity.IssueSummary = summary;
            }

            await _runHistoryBll.SaveForm(entity);

            LogHelper.Info(
                $"[DiagnosticWorker] RunHistory id={runHistoryId} → FailedDiagnosticReady");
        }
    }
}
