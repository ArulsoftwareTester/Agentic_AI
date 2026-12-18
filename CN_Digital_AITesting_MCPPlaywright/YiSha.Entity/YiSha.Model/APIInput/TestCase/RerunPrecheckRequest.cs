using System.Collections.Generic;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// P1-Task9 (harness-runtime-executability-precheck): request body for
    /// POST /TestCase/RerunPrecheckFailed. Re-runs the runtime executability
    /// precheck against all cases with PrecheckResult in (failed, not_run) for
    /// the given project. Does NOT require a full batch run — this is the
    /// closed-loop re-run path.
    /// </summary>
    public class RerunPrecheckRequest
    {
        /// <summary>
        /// Project ID to re-run precheck for. Resolved to the project slug
        /// (e.g. "testing_coworker") via ProjectEntity.Name + NormalizeProjectName.
        /// </summary>
        public long ProjectId { get; set; }

        /// <summary>
        /// Optional: run the precheck browser in headed mode for debugging.
        /// Default false (headless — faster, CI-friendly).
        /// Spec "Resolved Questions" point 2.
        /// </summary>
        public bool Headed { get; set; } = false;

        /// <summary>
        /// Optional: when true, also re-check cases with PrecheckResult = "not_run"
        /// (legacy cases that have never been prechecked). Default false — only
        /// re-check "failed" cases (the actionable subset).
        /// Spec "Resolved Questions" point 3.
        /// </summary>
        public bool IncludeNotRun { get; set; } = false;
    }

    /// <summary>
    /// Response body for POST /TestCase/RerunPrecheckFailed.
    /// Contains summary counts + per-case details for UI rendering.
    /// </summary>
    public class RerunPrecheckResponse
    {
        /// <summary>Total cases re-checked.</summary>
        public int Total { get; set; }

        /// <summary>Cases that passed precheck on this re-run.</summary>
        public int Passed { get; set; }

        /// <summary>Cases that are still failing precheck.</summary>
        public int Failed { get; set; }

        /// <summary>Cases that could not be checked (browser crash, timeout).</summary>
        public int Skipped { get; set; }

        /// <summary>
        /// Number of cases that flipped from failed → passed on this re-run
        /// (auto-unblocked: RunStatus reset from Blocked to NoStart).
        /// </summary>
        public int Unblocked { get; set; }

        /// <summary>Per-case results for the UI's expandable "Still failed" list.</summary>
        public List<RerunPrecheckCaseResult> Results { get; set; } = new();

        /// <summary>Error message when the precheck invocation itself fails (non-case errors).</summary>
        public string ErrorMessage { get; set; }
    }

    /// <summary>
    /// Per-case precheck result. Used by the frontend to render the expandable
    /// "Still failed" list with precheck_failed_step + precheck_failed_reason.
    /// </summary>
    public class RerunPrecheckCaseResult
    {
        public long TestCaseId { get; set; }
        public string TestName { get; set; }
        /// <summary>Current precheck_result value: "passed" | "failed" | "skipped".</summary>
        public string PrecheckResult { get; set; }
        public int? PrecheckFailedStep { get; set; }
        public string PrecheckFailedReason { get; set; }
        /// <summary>Previous PrecheckResult before this re-run (for flip detection).</summary>
        public string PreviousResult { get; set; }
        /// <summary>True when the case was auto-unblocked (Blocked → NoStart).</summary>
        public bool WasUnblocked { get; set; }
    }
}
