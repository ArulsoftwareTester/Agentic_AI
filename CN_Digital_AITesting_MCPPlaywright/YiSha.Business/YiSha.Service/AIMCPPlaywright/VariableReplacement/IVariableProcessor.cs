using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Identifies the execution scenario for variable processing.
    /// Each scenario has its own processor with specific replacement logic.
    /// </summary>
    public enum ProcessingScenario
    {
        /// <summary>
        /// Run From Standard mode: replaces variable placeholders in TestStepComplete (JSON)
        /// with actual values from the variable pool before sending to AI Agent.
        /// Content format: Base64-encoded JSON (TestStepEntity).
        /// </summary>
        RunFromStandard = 1,

        /// <summary>
        /// Lock mode: replaces {uservarname} placeholders in GenPhase_TestScript (Python)
        /// with actual values from the variable pool for locked step execution.
        /// Content format: Base64-encoded Python script.
        /// </summary>
        Lock = 2,

        /// <summary>
        /// Run From Start mode: replaces variable placeholders in natural language steps
        /// during the generation phase on the TestCase detail page.
        /// Content format: List of TestCaseSteps (natural language).
        /// Always uses UserFirstThenBuiltin order.
        /// </summary>
        RunFromStart = 3,

        /// <summary>
        /// WriteBack mode: reverse replacement that restores variable placeholders
        /// in standardized steps before writing them back to the original test case.
        /// Replaces runtime values with {UserVarName} and {datetime} placeholders.
        /// </summary>
        WriteBack = 4,

        /// <summary>
        /// GenPhase mode: reverse replacement that restores variable placeholders
        /// in Python test scripts (GenPhase_TestScript) after execution.
        /// Replaces runtime values with {UserVarName} and builtin placeholders.
        /// </summary>
        GenPhase = 5,

        /// <summary>
        /// Template preservation mode: ensures step text is valid Base64 JSON
        /// without performing any variable replacement. Used by Controller layer
        /// to store template steps (with {UserVarName} placeholders) in runHistory.
        /// </summary>
        TemplatePreserve = 6
    }

    /// <summary>
    /// Determines the order of variable replacement in forward processors.
    /// The order matters when user variable values contain builtin variable placeholders
    /// (e.g., projectname = "project-{datetime}").
    /// </summary>
    public enum ReplacementOrder
    {
        /// <summary>
        /// Replace builtin variables first ({datetime} → actual value),
        /// then replace user variables ({projectname} → actual value).
        /// Used when user variable values do NOT contain builtin placeholders.
        /// </summary>
        BuiltinFirstThenUser = 1,

        /// <summary>
        /// Replace user variables first ({projectname} → "project-{datetime}"),
        /// then replace builtin variables ({datetime} → actual value).
        /// Used when user variable values CONTAIN builtin placeholders (override flow).
        /// Example: {projectname} → project-{datetime} → project-2026-04-30T10:15:30
        /// </summary>
        UserFirstThenBuiltin = 2
    }

    /// <summary>
    /// Context object carrying all inputs needed for variable processing.
    /// Different processors use different subsets of these fields.
    /// </summary>
    public class VariableProcessingContext
    {
        /// <summary>
        /// The test case ID whose variables are being processed.
        /// Used by all processors to query variable contracts from the database.
        /// </summary>
        public long TestCaseId { get; set; }

        /// <summary>
        /// The suite ID for cross-test-case variable resolution.
        /// Out variables from other test cases in the same suite are accessible
        /// via TestCaseVariableService.
        /// </summary>
        public long SuiteId { get; set; }

        /// <summary>
        /// The primary content to process.
        /// For RunFromStandard: Base64-encoded TestStepComplete JSON.
        /// For WriteBack/GenPhase: plain text or script content.
        /// </summary>
        public string Content { get; set; }

        /// <summary>
        /// Variable entities associated with the test case.
        /// Used by reverse processors (WriteBack, GenPhase) for value-to-placeholder restoration.
        /// </summary>
        public List<TestCaseVariableEntity> Variables { get; set; }

        /// <summary>
        /// Pre-resolved input variables (UserVarName → value).
        /// Used by RunFromStartProcessor when variables are already resolved by the caller.
        /// </summary>
        public Dictionary<string, string> InputVariables { get; set; }

        /// <summary>
        /// Whether the current test case is in lock-query mode.
        /// </summary>
        public bool IsLockQuery { get; set; }

        /// <summary>
        /// The step number being processed (for step-scoped operations).
        /// Used by WriteBackProcessor to scope builtin variable restoration to the current step.
        /// Null means no step scoping (apply to all steps).
        /// </summary>
        public int? StepNo { get; set; }

        /// <summary>
        /// The test case detail text (plain text description).
        /// Used as fallback content when TestStepComplete is empty.
        /// </summary>
        public string TestCaseDetail { get; set; }

        /// <summary>
        /// The GenPhase test script (Base64-encoded Python script with {uservarname} placeholders).
        /// Used by LockModeProcessor as the primary content source.
        /// </summary>
        public string GenPhaseScript { get; set; }

        /// <summary>
        /// The list of test case steps (natural language).
        /// Used by RunFromStartProcessor for step-level variable replacement.
        /// </summary>
        public List<TestCaseSteps> Steps { get; set; }
    }

    /// <summary>
    /// Result object returned by variable processing operations.
    /// Contains either the processed content string, processed steps list,
    /// or an error message if processing failed.
    /// </summary>
    public class VariableProcessingResult
    {
        /// <summary>
        /// The processed content string (Base64-encoded for forward processors,
        /// plain text for reverse processors).
        /// </summary>
        public string ProcessedContent { get; set; }

        /// <summary>
        /// Mapping from resolved deterministic values to their variable names.
        /// Example: ["2026-04-30T10:15:30.123" → "datetime", "xxxx-xxxx-..." → "guid"].
        /// Used by downstream components that need to reverse-map values back to placeholders.
        /// </summary>
        public Dictionary<string, string> DeterministicMapping { get; set; } = new Dictionary<string, string>();

        /// <summary>
        /// The processed steps list (used by RunFromStartProcessor which operates on step objects
        /// rather than string content).
        /// </summary>
        public List<TestCaseSteps> ProcessedSteps { get; set; }

        /// <summary>
        /// Whether the processing operation succeeded.
        /// </summary>
        public bool Success { get; set; }

        /// <summary>
        /// Error message if processing failed; null if successful.
        /// </summary>
        public string ErrorMessage { get; set; }

        /// <summary>
        /// Creates a successful result with processed string content.
        /// </summary>
        /// <param name="content">The processed content string.</param>
        /// <param name="mapping">Optional deterministic value-to-name mapping.</param>
        /// <returns>A successful VariableProcessingResult.</returns>
        public static VariableProcessingResult Ok(string content, Dictionary<string, string> mapping = null)
        {
            return new VariableProcessingResult
            {
                ProcessedContent = content,
                DeterministicMapping = mapping ?? new Dictionary<string, string>(),
                Success = true
            };
        }

        /// <summary>
        /// Creates a successful result with processed step objects.
        /// </summary>
        /// <param name="steps">The processed steps list.</param>
        /// <returns>A successful VariableProcessingResult with steps.</returns>
        public static VariableProcessingResult Ok(List<TestCaseSteps> steps)
        {
            return new VariableProcessingResult
            {
                ProcessedSteps = steps,
                Success = true
            };
        }

        /// <summary>
        /// Creates a failed result with an error message.
        /// </summary>
        /// <param name="errorMessage">Description of what went wrong.</param>
        /// <returns>A failed VariableProcessingResult.</returns>
        public static VariableProcessingResult Fail(string errorMessage)
        {
            return new VariableProcessingResult
            {
                Success = false,
                ErrorMessage = errorMessage
            };
        }
    }

    /// <summary>
    /// Strategy interface for variable processing operations.
    /// Implementations handle different scenarios (RunFromStandard, Lock, WriteBack, etc.)
    /// with scenario-specific replacement logic while sharing a common contract.
    /// </summary>
    public interface IVariableProcessor
    {
        /// <summary>
        /// Processes variable placeholders in the given context.
        /// Forward processors replace placeholders with actual values.
        /// Reverse processors replace actual values with placeholders.
        /// </summary>
        /// <param name="context">The processing context containing content, variables, and configuration.</param>
        /// <returns>The processing result containing the transformed content or an error.</returns>
        Task<VariableProcessingResult> ProcessAsync(VariableProcessingContext context);
    }

    /// <summary>
    /// Extended interface for step-level forward processing.
    /// Implemented by <see cref="RunFromStartProcessor"/> which operates on <see cref="TestCaseSteps"/>
    /// objects rather than string content, replacing variable placeholders in both action and expectation fields.
    /// </summary>
    public interface IStepForwardProcessor : IVariableProcessor
    {
        /// <summary>
        /// Processes a list of <see cref="TestCaseSteps"/> objects, replacing variable placeholders
        /// in both the action and expectation fields of each step.
        /// Uses UserFirstThenBuiltin order: user variables first, then builtin variables.
        /// </summary>
        /// <param name="steps">The list of test case steps with variable placeholders.</param>
        /// <param name="inputVariables">The resolved UserVarName → value dictionary.</param>
        /// <param name="builtinManager">The builtin variable manager for deterministic variable replacement.</param>
        /// <returns>A new list of steps with variables replaced in action and expectation fields.</returns>
        List<TestCaseSteps> ProcessSteps(
            List<TestCaseSteps> steps,
            Dictionary<string, string> inputVariables,
            BuiltinVariableManager builtinManager);
    }

    /// <summary>
    /// Extended interface for step-level reverse processing (write-back).
    /// Implemented by <see cref="WriteBackProcessor"/> which restores variable placeholders
    /// in standardized steps before writing them back to the original test case.
    /// </summary>
    public interface IStepReverseProcessor : IVariableProcessor
    {
        /// <summary>
        /// Processes a list of <see cref="TestCaseSteps"/> objects for write-back, applying
        /// reverse variable replacement to both action and expectation fields of each step.
        /// Also clears lockedStepScript since write-back resets steps to natural language form.
        /// </summary>
        /// <param name="steps">The list of test case steps with runtime values to restore.</param>
        /// <param name="variables">The variable contracts for reverse mapping.</param>
        /// <returns>A new list of steps with variable placeholders restored and lockedStepScript cleared.</returns>
        List<TestCaseSteps> ProcessStepsForWriteBack(
            List<TestCaseSteps> steps,
            List<TestCaseVariableEntity> variables);
    }

    /// <summary>
    /// Extended interface for script-level reverse processing (GenPhase).
    /// Implemented by <see cref="GenPhaseProcessor"/> which restores variable placeholders
    /// in Python test scripts after execution, generating reusable script templates.
    /// </summary>
    public interface IScriptReverseProcessor : IVariableProcessor
    {
        /// <summary>
        /// Generates a GenPhase test script template with all variable placeholders restored.
        /// Includes SmartReplace fallback for unmatched OriginalValue occurrences.
        /// </summary>
        /// <param name="testScript">The Python test script with resolved runtime values.</param>
        /// <param name="variables">The variable contracts with OriginalValue for reverse mapping.</param>
        /// <returns>The Python test script with all variable and builtin placeholders restored.</returns>
        string GenerateGenPhaseTestScript(
            string testScript,
            List<TestCaseVariableEntity> variables);
    }
}
