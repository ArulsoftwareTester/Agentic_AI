using System;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 2)
    ///
    /// Feature-flag configuration for the IntentDirect-failure → diagnostic-SOP
    /// closed loop. When enabled, failed cases transition to
    /// <see cref="Enum.AIMCPPlaywright.TestCaseRunStatus.FailedDiagnosticPending"/>
    /// instead of <see cref="Enum.AIMCPPlaywright.TestCaseRunStatus.Finished"/>,
    /// allowing <c>DiagnosticWorker</c> to scan them, call
    /// <c>FailureAnalysisBLL.GetAiSuggestionAsync</c>, store the result as
    /// <c>TestCaseRunResultEntity.DiagnosticReport</c>, and transition to
    /// <see cref="Enum.AIMCPPlaywright.TestCaseRunStatus.FailedDiagnosticReady"/>.
    ///
    /// Why a feature flag (not always-on):
    ///   The diagnostic closed loop changes the terminal RunStatus of failed
    ///   cases (Finished → FailedDiagnosticPending). Existing code that queries
    ///   RunStatus == Finished (e.g., AutoJob scheduler, frontend polling,
    ///   dashboard stats) needs to be updated to also recognize
    ///   FailedDiagnosticPending / FailedDiagnosticReady as terminal states.
    ///   The flag lets us roll out Task 2 per-environment without breaking
    ///   existing deployments.
    ///
    /// Configuration:
    ///   - Env var <c>ENABLE_DIAGNOSTIC_CLOSED_LOOP=1</c> (case-insensitive)
    ///   - Default OFF (legacy behavior: failure → Finished, no diagnostic worker)
    ///
    /// When OFF:
    ///   - Failed cases transition to Finished (legacy behavior)
    ///   - DiagnosticWorker is a no-op (it still runs but the scan query
    ///     returns 0 rows because no case is in FailedDiagnosticPending)
    ///   - DiagnosticReport column stays NULL (no writer)
    ///
    /// When ON:
    ///   - Failed cases transition to FailedDiagnosticPending
    ///   - DiagnosticWorker scans + writes DiagnosticReport + transitions to
    ///     FailedDiagnosticReady
    ///   - Frontend TestCasePage / TestSuite shows diagnostic-report button
    /// </summary>
    public static class DiagnosticClosedLoopConfig
    {
        private const string EnvVarName = "ENABLE_DIAGNOSTIC_CLOSED_LOOP";

        /// <summary>
        /// Returns true when the diagnostic closed loop is enabled via env var.
        /// Default OFF (legacy behavior preserved).
        /// </summary>
        public static bool IsEnabled()
        {
            var value = Environment.GetEnvironmentVariable(EnvVarName);
            return !string.IsNullOrEmpty(value)
                && value.Trim().Equals("1", StringComparison.OrdinalIgnoreCase);
        }

        /// <summary>
        /// DiagnosticWorker scan interval in seconds. Default 60s.
        /// Configurable via <c>DIAGNOSTIC_WORKER_INTERVAL_SEC</c> env var
        /// (must parse as positive integer; fallback to 60 on parse failure).
        /// </summary>
        public static int ScanIntervalSeconds()
        {
            var value = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC");
            if (int.TryParse(value, out int parsed) && parsed > 0)
                return parsed;
            return 60;
        }

        /// <summary>
        /// Maximum number of cases to process per scan cycle. Default 5.
        /// Limits the blast radius of any single diagnostic pass — each case
        /// involves an LLM call (FailureAnalysisBLL.TryLlmFallbackAsync) when
        /// rule-based analysis is low-confidence, so batching too many in one
        /// cycle could exhaust LLM_RPM_QUOTA.
        /// Configurable via <c>DIAGNOSTIC_WORKER_BATCH_SIZE</c> env var.
        /// </summary>
        public static int BatchSize()
        {
            var value = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE");
            if (int.TryParse(value, out int parsed) && parsed > 0)
                return parsed;
            return 5;
        }
    }
}
