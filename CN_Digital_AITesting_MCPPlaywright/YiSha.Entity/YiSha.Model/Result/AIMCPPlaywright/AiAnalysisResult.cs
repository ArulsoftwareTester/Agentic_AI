using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class AiAnalysisResult
    {
        // DB-cached fields (written by WriteAnalysisToDbAsync from DebugInfo analysis)
        // Frontend: used as fallback when DebugInfo 3-segment data is not available
        public string IssueSummary { get; set; }
        public string AiSuggestion { get; set; }

        // Primary: 3-segment structured info from DebugInfo rule engine
        public string WhatFailed { get; set; }      // Error entries aggregation
        public string WhyItFailed { get; set; }     // Causal chain ("I found the problem")
        public string QuickFix { get; set; }        // SuggestionEngine actionable fixes
        public string CopyForAiText { get; set; }   // Prompt template for external AI

        // Structured error items (frontend optional use)
        public List<DebugInfoErrorItem> Errors { get; set; } = new();

        // Phase 4 (Plugin L6): Diagnosis source + confidence
        // Source: "rule" (default, rule-based FailureAnalysisBLL) or "llm" (LLM fallback)
        // Confidence: 0.0-1.0 (only meaningful when Source="llm"; rule-based defaults to 0.0)
        public string Source { get; set; } = "rule";
        public double Confidence { get; set; } = 0.0;

        /// <summary>
        /// Spec: harness-generic-hardening-and-diagnostic-skills (P2 — skill
        /// auto-trigger, execution stage).
        ///
        /// Decode-first failure triage (skill batch-run-failure-triage),
        /// auto-attached by FailureAnalysisBLL.GetAiSuggestionAsync for every
        /// failed case — decodes the base64 TestScript, cross-checks the
        /// failed step's IntentHint label, classifies the failure category
        /// and ranks root-cause hypotheses. Rendered as the "Decode-First
        /// Triage" section in the frontend AI Analysis modal.
        /// Null only when triage could not run (never blocks the diagnosis).
        /// </summary>
        public FailureTriageReport Triage { get; set; }
    }
}