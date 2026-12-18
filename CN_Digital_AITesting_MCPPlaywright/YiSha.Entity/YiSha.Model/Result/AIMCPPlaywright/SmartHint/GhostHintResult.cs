namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// Ghost Intent Hint payload returned by GET /api/smarthint/ghost.
    /// Spec: ghost-intent-hint-and-smart-tips/spec.md §"Ghost Hint API Endpoint".
    /// When a specific step has failed in 3+ finished runs of the same
    /// (TestCaseId, EnvironmentId) pair and the latest run's failed step carries
    /// a non-empty IntentHint, the payload surfaces that step inline so the user
    /// can confirm what action the executor attempted.
    /// </summary>
    public class GhostHintResult
    {
        /// <summary>
        /// Whether the ghost card should be rendered. false means no qualifying
        /// repeated step-level failure was found (or IntentHint was empty).
        /// </summary>
        public bool ShowGhost { get; set; }

        /// <summary>
        /// The 1-based step number of the first failed step in the latest run
        /// that belongs to the 3+ failure set and has a non-empty IntentHint.
        /// </summary>
        public int? FailedStepNo { get; set; }

        /// <summary>
        /// Raw IntentHint JSON (pretty-printed) for the failed step, sourced
        /// from the latest run's TestStepComplete step definition.
        /// </summary>
        public string IntentHint { get; set; }

        /// <summary>
        /// Human-readable one-liner built from the IntentHint fields, e.g.
        /// "Attempting: click button 登录 in page context". Empty fields skipped.
        /// </summary>
        public string ActionSummary { get; set; }

        /// <summary>
        /// Humanized reassurance message guiding the user to refine the case
        /// wording or escalate to the dev team.
        /// </summary>
        public string HumanMessage { get; set; }

        /// <summary>
        /// Number of recent finished runs (within the inspected window) in which
        /// the failed step also failed. Always >= 3 when ShowGhost is true.
        /// </summary>
        public int ConsecutiveStepFailures { get; set; }
    }
}
