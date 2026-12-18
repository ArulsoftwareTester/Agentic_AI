namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: intent-aware-concurrent-scheduling (Task 1).
    /// Classifies each test step into one of 4 slot-behavior buckets so the
    /// StepFlagProgressTracker can decide when a case releases its "Holding"
    /// slot and lets the scheduler launch the next case before this case
    /// finishes (intent-aware concurrent scheduling).
    ///
    /// Slot behavior per flag (Holding vs Released):
    ///   Login     — Holding. The case holds its slot until the login chain
    ///               completes. Together with Navigate, these are the steps
    ///               whose completion triggers the Holding → Released transition.
    ///   Navigate  — Holding. The case holds its slot until navigation completes
    ///               (target page reached). Together with Login, completion of
    ///               all Navigate steps triggers the Holding → Released transition.
    ///   Action    — Released. After all Login + Navigate steps complete, the
    ///               slot transitions to Released and the scheduler may launch
    ///               the next case while Action steps (click/fill/select/toggle/
    ///               scroll/upload/keyboard) run concurrently.
    ///   Verify    — Released. Verification steps also run under the Released
    ///               slot state (no Holding contribution); they overlap with
    ///               the next case's startup phase.
    ///
    /// Note: There is NO Teardown/Finishing flag. The Finishing slot state is
    /// set by the orchestrator (CaseExecutionOrchestrator.EndRunAsync) via
    /// StepFlagProgressTracker.MarkFinishing, NOT by step-level classification.
    /// See CaseSlotState.Finishing in Task 2.
    /// </summary>
    public enum StepFlag
    {
        Login,
        Navigate,
        Action,
        Verify
    }
}
