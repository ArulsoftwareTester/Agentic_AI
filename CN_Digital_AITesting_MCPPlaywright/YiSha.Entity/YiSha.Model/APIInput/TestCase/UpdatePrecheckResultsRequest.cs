using System.Collections.Generic;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// P0-3 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): request body for
    /// POST /TestCase/UpdatePrecheckResults. Batch-writes precheck verdicts back to
    /// TestCaseEntity after the Python case-level pipeline (--include-precheck) runs.
    ///
    /// Why this exists: in case-level incremental mode (--batch / --case-id) the
    /// import_postprocess stage does NOT run (cases are already in DB), so
    /// precheck_results.json was never persisted to TestCaseEntity. The suite
    /// "Re-precheck After Edit" strategy therefore showed stale PrecheckResult in
    /// the UI. This endpoint closes that loop — the Python post-precheck hook
    /// (_post_precheck_results_to_api) resolves case_name → TestCaseId and posts
    /// the verdicts here.
    /// </summary>
    public class UpdatePrecheckResultsRequest
    {
        /// <summary>
        /// Project ID (for logging / scoping only — updates are keyed by TestCaseId).
        /// </summary>
        public long ProjectId { get; set; }

        /// <summary>Per-case precheck verdicts to persist.</summary>
        public List<UpdatePrecheckResultItem> Updates { get; set; } = new();
    }

    /// <summary>Single case's precheck verdict (keyed by TestCaseId).</summary>
    public class UpdatePrecheckResultItem
    {
        /// <summary>TestCaseEntity.Id — resolved by the Python caller from case_name.</summary>
        public long TestCaseId { get; set; }

        /// <summary>"passed" | "failed" | "skipped" | "not_run".</summary>
        public string PrecheckResult { get; set; }

        /// <summary>1-based step number where the precheck failed (null when passed).</summary>
        public int? FailedStep { get; set; }

        /// <summary>Human-readable failure reason (null/empty when passed).</summary>
        public string FailedReason { get; set; }

        /// <summary>
        /// P5-UiDrift: "clean" | "drifted" | "not_checked". Stamped by the
        /// Python precheck (_annotate_ui_drift — step labels vs
        /// live_ui_overrides element_remap/element_remove). Cases whose steps
        /// reference renamed/removed labels are "drifted": the workspace FE
        /// source is older than the deployed app, so the failure is a source
        /// staleness signal, not a case-data defect.
        /// </summary>
        public string UiDriftStatus { get; set; }

        /// <summary>
        /// P5-UiDrift: human-readable drift evidence, e.g.
        /// "step 2: '+ New Reference' → '＋ New Case' (renamed in live UI)".
        /// Null/empty when UiDriftStatus is clean or not_checked.
        /// </summary>
        public string UiDriftDetail { get; set; }
    }

    /// <summary>Response body for POST /TestCase/UpdatePrecheckResults.</summary>
    public class UpdatePrecheckResultsResponse
    {
        /// <summary>Updates received.</summary>
        public int Total { get; set; }

        /// <summary>Rows actually updated in TestCaseEntity.</summary>
        public int Updated { get; set; }

        /// <summary>
        /// Cases auto-unblocked by this batch: PrecheckResult flipped failed → passed
        /// AND RunStatus was Blocked (6) → reset to NoStart (1). Same policy as
        /// RerunPrecheckFailedAsync (spec "Open Questions" point 1).
        /// </summary>
        public int Unblocked { get; set; }

        /// <summary>Per-update errors (unknown TestCaseId, SQL failure). Empty on full success.</summary>
        public List<string> Errors { get; set; } = new();
    }
}
