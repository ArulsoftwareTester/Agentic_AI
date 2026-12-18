using System.Collections.Generic;
using Newtonsoft.Json;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// Spec: harness-generic-hardening-and-diagnostic-skills (P2 — skill
    /// auto-trigger, execution stage).
    ///
    /// Decode-first failure triage report (skill batch-run-failure-triage,
    /// auto-triggered — see FailureTriageService in YiSha.Business).
    ///
    /// Lives in the Model layer so <see cref="AiAnalysisResult"/> can carry
    /// it without a Business reference. Serialized with snake_case property
    /// names to match the rest of the DiagnosticReport JSON shape.
    /// </summary>
    public class FailureTriageReport
    {
        /// <summary>True when TestScript base64 decode + step parse succeeded.</summary>
        [JsonProperty("decode_ok")]
        public bool DecodeOk { get; set; }

        /// <summary>
        /// Failure category: timeout / element_not_found / label_mismatch /
        /// navigation_failure / assert_failed / uncategorized.
        /// </summary>
        [JsonProperty("category")]
        public string Category { get; set; } = "uncategorized";

        /// <summary>1-based step number of the first failing step (0 when unknown).</summary>
        [JsonProperty("failed_step_no")]
        public int FailedStepNo { get; set; }

        /// <summary>Action text of the failed step (decoded from TestScript).</summary>
        [JsonProperty("action_text")]
        public string ActionText { get; set; } = string.Empty;

        /// <summary>Excerpt of the failure message (ActualResult, capped).</summary>
        [JsonProperty("failure_excerpt")]
        public string FailureExcerpt { get; set; } = string.Empty;

        /// <summary>True when the failed step has NO IntentHint entry (harness gap).</summary>
        [JsonProperty("hint_missing")]
        public bool HintMissing { get; set; }

        /// <summary>
        /// True when the action text quotes a label that differs from the
        /// IntentHint label for the failed step (root cause of the DealForce
        /// 9/3 element-not-found timeouts — IntentHintLoader extracted the
        /// fill VALUE instead of the LABEL).
        /// </summary>
        [JsonProperty("label_mismatch")]
        public bool LabelMismatch { get; set; }

        /// <summary>IntentHint evidence for the failed step (null when none).</summary>
        [JsonProperty("intent_hint")]
        public object IntentHint { get; set; }

        /// <summary>Ranked root-cause hypotheses (highest priority first).</summary>
        [JsonProperty("root_cause_hypotheses")]
        public List<string> RootCauseHypotheses { get; set; } = new List<string>();

        /// <summary>ISO-8601 triage timestamp.</summary>
        [JsonProperty("triaged_at")]
        public string TriagedAt { get; set; } = string.Empty;
    }
}
