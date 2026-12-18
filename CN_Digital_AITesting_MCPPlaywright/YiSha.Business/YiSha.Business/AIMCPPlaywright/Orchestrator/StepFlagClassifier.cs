using System;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: intent-aware-concurrent-scheduling (Task 1).
    /// Classifies an IntentHint step into a StepFlag bucket. Used by
    /// StepFlagProgressTracker.UpdateStepCompleted to track Holding → Released
    /// transitions for intent-aware concurrent scheduling.
    ///
    /// Pure function — NO isLastStep parameter. Finishing state is set by the
    /// orchestrator (CaseExecutionOrchestrator.EndRunAsync), not by step
    /// classification.
    /// </summary>
    public static class StepFlagClassifier
    {
        /// <summary>
        /// Classify a step's IntentHint into one of 4 StepFlag buckets.
        ///
        /// Rules (case-insensitive on IntentHint.Action):
        ///   Login     — Action starts with "login" (English, case-insensitive)
        ///               OR Action starts with "登录" (Chinese).
        ///   Navigate  — Action == "navigate" (case-insensitive)
        ///               OR IntentHint.WaitNavigation == true.
        ///   Verify    — Action == "verify" (case-insensitive).
        ///   Action    — default. Any other action (click/fill/select/toggle/
        ///               scroll/upload/keyboard/wait/etc.).
        ///
        /// Null or empty Action falls through to the default (Action flag).
        /// A null IntentHint also returns Action (defensive default).
        /// </summary>
        public static StepFlag Classify(IntentHint step)
        {
            if (step == null) return StepFlag.Action;

            var action = step.Action;

            // Login: prefix match (English "login*" / Chinese "登录*")
            if (!string.IsNullOrEmpty(action))
            {
                if (action.StartsWith("login", StringComparison.OrdinalIgnoreCase))
                    return StepFlag.Login;
                if (action.StartsWith("登录", StringComparison.Ordinal))
                    return StepFlag.Login;
            }

            // Navigate: exact match OR WaitNavigation flag set
            if (string.Equals(action, "navigate", StringComparison.OrdinalIgnoreCase))
                return StepFlag.Navigate;
            if (step.WaitNavigation == true)
                return StepFlag.Navigate;

            // Verify: exact match
            if (string.Equals(action, "verify", StringComparison.OrdinalIgnoreCase))
                return StepFlag.Verify;

            // Default: Action flag (click/fill/select/toggle/scroll/upload/keyboard/wait/etc.)
            return StepFlag.Action;
        }
    }
}
