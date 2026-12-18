using System;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Phase 2.2 — Failure message classifier.
    /// Categorizes a failure error message into one of the
    /// <see cref="FailureCategoryEnum"/> values so the orchestrator can route
    /// the failed case to the correct fix target (env check / data refresh /
    /// harness review / default retry).
    ///
    /// NOTE: HARNESS is intentionally NOT assigned here. HARNESS is assigned by
    /// CaseHealthTracker (Phase 3) based on consecutive-failure history, not on
    /// a single error message.
    /// </summary>
    public static class FailureClassifier
    {
        /// <summary>
        /// Classifies an error message into a <see cref="FailureCategoryEnum"/>.
        /// Rules are evaluated in order; the first match wins.
        /// </summary>
        /// <param name="errorMessage">The raw error message produced by the run. May be null/empty.</param>
        /// <returns>
        /// <see cref="FailureCategoryEnum.NONE"/> when input is null/empty;
        /// <see cref="FailureCategoryEnum.ENV"/> for environment/connection failures;
        /// <see cref="FailureCategoryEnum.TEST_DATA"/> for credential / test-data quality issues;
        /// <see cref="FailureCategoryEnum.EXEC"/> for unmatched (default) execution failures.
        /// </returns>
        public static FailureCategoryEnum Classify(string errorMessage)
        {
            // Rule 1: null or empty → NONE (no failure recorded yet).
            if (string.IsNullOrEmpty(errorMessage))
            {
                return FailureCategoryEnum.NONE;
            }

            // Rule 2: ENV — environment / infrastructure failures.
            // Covers Chromium net errors (ERR_CONNECTION_REFUSED / ERR_CONNECTION_TIMED_OUT
            // and the broader net::ERR_* family) plus MCP-layer reachability / login failures.
            if (errorMessage.Contains("ERR_CONNECTION_REFUSED", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("ERR_CONNECTION_TIMED_OUT", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("net::ERR_", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("MCP service unreachable", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("MCP login failed", StringComparison.OrdinalIgnoreCase))
            {
                return FailureCategoryEnum.ENV;
            }

            // Rule 2.5: NAVIGATION — SPA navigation failures.
            // P-Fix-NavFailureCategory: V9 batch 50 failed cases had FailureCategory=NONE
            // because the error messages ("URL bounced back", "Project context not set",
            // "Input not found" after navigation failure) were not matched by any rule.
            // This rule matches navigation-specific keywords BEFORE TEST_DATA/EXEC so
            // these failures are correctly routed to navigation fix strategies.
            if (errorMessage.Contains("bounced back", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("project context not set", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("navigation", StringComparison.OrdinalIgnoreCase))
            {
                return FailureCategoryEnum.NAVIGATION;
            }

            // Rule 3: TEST_DATA — credential / test-data quality issues.
            // Triggered when the harness explicitly reports a credential problem
            // (e.g. "Check credentials", "AgentAccountSecret not found") or when
            // the login flow stalls on the login page.
            if (errorMessage.Contains("Check credentials", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("still on login page", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("AgentAccountSecret", StringComparison.OrdinalIgnoreCase)
                || errorMessage.Contains("credential", StringComparison.OrdinalIgnoreCase))
            {
                return FailureCategoryEnum.TEST_DATA;
            }

            // Rule 4: Default → EXEC (unmatched execution capability failure).
            return FailureCategoryEnum.EXEC;
        }

        /// <summary>
        /// Converts a <see cref="FailureCategoryEnum"/> to its canonical string name
        /// (e.g. <see cref="FailureCategoryEnum.ENV"/> → "ENV").
        /// Returns the underlying enum name; useful for logs / metrics / DB columns.
        /// </summary>
        public static string ToDisplayString(FailureCategoryEnum category)
        {
            // Fully-qualify System.Enum to avoid name collision with the
            // YiSha.Enum namespace (resolved via parent-namespace walk-up).
            return System.Enum.GetName(typeof(FailureCategoryEnum), category) ?? nameof(FailureCategoryEnum.NONE);
        }
    }
}
