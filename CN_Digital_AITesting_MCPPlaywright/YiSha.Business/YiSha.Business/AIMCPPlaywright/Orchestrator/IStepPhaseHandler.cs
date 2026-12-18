using System.Threading;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// A phase handler in the step execution pipeline. Each handler owns one
    /// responsibility (recording / prefetch / retry-heal / L1Verify / cross-step state).
    /// The main OrchestratorStepExecutor coordinates the chain.
    ///
    /// Spec: arch-debt-paydown-from-phase4-audit Wave 3 Task 9.
    /// Only RecordingCoordinatorPhase is extracted in this wave; the remaining
    /// four phase handlers (StepPrefetchCoordinator / RetryHealCoordinator /
    /// L1VerifyIntegrator / CrossStepStateCoordinator) are tracked as follow-up work.
    /// </summary>
    public interface IStepPhaseHandler
    {
        /// <summary>Phase name for diagnostics (e.g. "RecordingCoordinator").</summary>
        string PhaseName { get; }

        /// <summary>
        /// Process the current step context. Returns Continue / ShortCircuit / Retry.
        /// Implementations MUST be stateless across calls except for explicitly
        /// documented per-runGuid state (e.g. recording completion flag).
        /// </summary>
        Task<PhaseResult> ProcessAsync(StepPhaseContext context);
    }

    /// <summary>Result of a phase handler.</summary>
    public record PhaseResult(
        PhaseOutcome Outcome,    // Continue / ShortCircuit / Retry
        string Reason,           // human-readable reason
        object? Data = null      // optional payload (e.g. healed locator, recording decision)
    );

    public enum PhaseOutcome
    {
        Continue,       // proceed to next phase
        ShortCircuit,   // skip remaining phases, return current result
        Retry           // retry the step from the beginning
    }

    /// <summary>
    /// Discriminator for <see cref="StepPhaseContext.PhaseKind"/>. Tells a phase
    /// handler which sub-phase of the step loop it is being invoked from.
    /// Required because the recording phase has three distinct entry points
    /// (pause check / failure check / mark-before-save) that share the same
    /// handler instance but execute different logic.
    /// </summary>
    public enum StepPhaseKind
    {
        /// <summary>
        /// Step-loop pause boundary: check whether the user requested a pause
        /// before executing the next step. Used by RecordingCoordinatorPhase.
        /// </summary>
        PauseCheck,

        /// <summary>
        /// Step just failed: decide whether to enter recording mode before
        /// falling through to the normal failure-handling branch. Used by
        /// RecordingCoordinatorPhase.
        /// </summary>
        FailureRecording,

        /// <summary>
        /// Just before SaveRunResult is called for a failed step: mark
        /// RunStatus = Recording so ClosedLoopService.FinalizeAsync skips
        /// auto-lock. Used by RecordingCoordinatorPhase (B5 fix).
        /// </summary>
        MarkRecordingBeforeSave
    }

    /// <summary>Context passed to each phase handler.</summary>
    public class StepPhaseContext
    {
        /// <summary>TestCase being executed (may be null in unit tests).</summary>
        public TestCaseEntity? TestCase { get; set; }

        /// <summary>Current step number (1-based).</summary>
        public int StepNo { get; set; }

        /// <summary>Run identifier (correlates with backend log).</summary>
        public string RunGuid { get; set; } = "";

        /// <summary>
        /// Discriminator telling the handler which sub-phase to run.
        /// See <see cref="StepPhaseKind"/> for the values.
        /// </summary>
        public StepPhaseKind PhaseKind { get; set; }

        /// <summary>
        /// Reason text for failure-triggered recording (only meaningful when
        /// PhaseKind == FailureRecording). Empty otherwise.
        /// </summary>
        public string FailureReason { get; set; } = "";

        /// <summary>
        /// Optional step label for diagnostics (e.g. "Step3" or "Step3 (catch)").
        /// Used in MarkRecordingBeforeSave log messages.
        /// </summary>
        public string StepLabel { get; set; } = "";

        /// <summary>Cancellation token for Force Stop / case cancellation.</summary>
        public CancellationToken CancellationToken { get; set; }
    }
}
