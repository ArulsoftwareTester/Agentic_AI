using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Reverse processor for the "WriteBack" scenario.
    /// Restores variable placeholders in standardized steps before writing them back to the original test case.
    /// 
    /// <para><b>Scenario:</b> After multiple rounds of execution and adjustment, the standardized steps
    /// contain resolved runtime values (e.g., "project-2026-04-30T10:15:30"). Before writing these steps
    /// back to the original test case, runtime values must be restored to their template form
    /// (e.g., "project-{datetime}" or "{projectname}") so that the steps remain reusable and
    /// natural language integrity is preserved.</para>
    /// 
    /// <para><b>Content Format:</b></para>
    /// <list type="bullet">
    ///   <item>Input: Natural language step text with resolved runtime values.</item>
    ///   <item>Output: Natural language step text with variable placeholders restored.</item>
    /// </list>
    /// 
    /// <para><b>Three-Phase Reverse Pipeline:</b></para>
    /// <list type="number">
    ///   <item><b>ReverseUserVariables:</b> Two-phase user variable restoration.
    ///     <list type="bullet">
    ///       <item>Phase 1: Replace OriginalValue → {UserVarName} using step-grouped EnhancedVariableReplacement.</item>
    ///       <item>Phase 2: Replace ResolvedValue → {UserVarName} for variables where ResolvedValue differs from OriginalValue
    ///       (handles composite variables like "project-{datetime}" that were expanded during forward processing).</item>
    ///     </list>
    ///   </item>
    ///   <item><b>ReverseBuiltinVariables:</b> Replace resolved deterministic values with builtin placeholders.
    ///     Uses step-scoped contract matching to avoid false positives — a date value is only replaced with {datetime}
    ///     if a variable contract for the same step contains {datetime} in its OriginalValue.</item>
    ///   <item><b>ValidateIntegrity:</b> Clean up replacement artifacts (double braces, empty braces).</item>
    /// </list>
    /// 
    /// <para><b>Composite Variable Handling:</b></para>
    /// When a user variable value contains a builtin placeholder (e.g., projectname = "project-{datetime}"),
    /// the forward processor expands it to "project-2026-04-30T10:15:30". The reverse processor must
    /// detect this and use <see cref="VariableReplacementHelper.ReplaceCompositeVariable"/> to handle
    /// the partial match correctly, preserving the builtin placeholder within the user variable placeholder.
    /// 
    /// <para><b>Step-Level Processing:</b></para>
    /// Provides <see cref="ProcessStepsForWriteBack"/> for step-by-step processing of <see cref="TestCaseSteps"/>
    /// objects, applying reverse replacement to both <c>action</c> and <c>expectation</c> fields.
    /// Also clears <c>lockedStepScript</c> since write-back resets the step to its natural language form.
    /// </summary>
    public class WriteBackProcessor : ReverseProcessorBase, IStepReverseProcessor
    {
        /// <summary>
        /// Returns "WriteBackProcessor" for logging and debugging.
        /// </summary>
        protected override string GetProcessorName() => "WriteBackProcessor";

        /// <summary>
        /// Replaces runtime user variable values with {UserVarName} placeholders using a two-phase strategy.
        /// 
        /// <para><b>Phase 1 — OriginalValue Replacement:</b></para>
        /// Groups variables by step number and uses <see cref="VariableReplacementHelper.EnhancedVariableReplacement"/>
        /// to replace OriginalValue occurrences with {UserVarName} placeholders. Step grouping ensures that
        /// variables are replaced in the correct order (earlier steps first) to avoid cross-step conflicts.
        /// 
        /// <para><b>Phase 2 — ResolvedValue Replacement:</b></para>
        /// For variables where ResolvedValue differs from OriginalValue (e.g., composite variables like
        /// "project-2026-04-30T10:15:30" where OriginalValue was "project-{datetime}"), replaces the
        /// ResolvedValue with {UserVarName}. This handles the case where forward processing expanded
        /// a composite variable and the resolved value is now embedded in the step text.
        /// 
        /// <para><b>Composite Variable Detection:</b></para>
        /// When a ResolvedValue contains builtin variable patterns, uses
        /// <see cref="VariableReplacementHelper.ReplaceCompositeVariable"/> to handle partial matches
        /// correctly. Otherwise, uses <see cref="VariableReplacementHelper.SmartReplaceWithCache"/>
        /// for simple value-to-placeholder replacement.
        /// 
        /// <para><b>Skip Logic:</b></para>
        /// Skips replacement if the {UserVarName} placeholder already exists in the content
        /// (to avoid double-replacement from Phase 1).
        /// </summary>
        /// <param name="content">The step text containing runtime user variable values.</param>
        /// <param name="variables">The variable contracts with OriginalValue and ResolvedValue for reverse mapping.</param>
        /// <param name="builtinManager">The builtin variable manager for composite variable detection.</param>
        /// <returns>The step text with runtime values replaced by {UserVarName} placeholders.</returns>
        protected override string ReverseUserVariables(string content, List<TestCaseVariableEntity> variables, BuiltinVariableManager builtinManager)
        {
            if (string.IsNullOrEmpty(content) || variables == null || !variables.Any())
                return content ?? string.Empty;

            var strategy = new CompositeReverseResolutionStrategy(builtinManager);
            return strategy.ReverseUserVariables(content, variables, includeResolvedPhase: true);
        }

        /// <summary>
        /// Replaces resolved deterministic variable values with builtin placeholders ({datetime}, {guid}, {uuid}).
        /// 
        /// <para><b>Step-Scoped Contract Matching:</b></para>
        /// Unlike <see cref="GenPhaseProcessor"/>, this method uses step-scoped contract matching to avoid
        /// false positives. A detected deterministic value (e.g., "2026-04-30T10:15:30") is only replaced
        /// with its builtin placeholder (e.g., "{datetime}") if:
        /// <list type="bullet">
        ///   <item>A variable contract exists whose OriginalValue contains the corresponding builtin placeholder.</item>
        ///   <item>The variable contract belongs to the same step (if stepNo is provided).</item>
        /// </list>
        /// 
        /// <para><b>Why Step Scoping Matters:</b></para>
        /// Without step scoping, a standalone date in the text (e.g., "Verify the report from 2026-04-30")
        /// could be incorrectly replaced with "{datetime}" even though the original step never had a
        /// {datetime} placeholder. Step scoping ensures only intentional deterministic variables are restored.
        /// </summary>
        /// <param name="content">The step text with resolved deterministic values.</param>
        /// <param name="variables">The variable contracts for step-scoped validation.</param>
        /// <param name="builtinManager">The builtin variable manager for detection and restoration.</param>
        /// <param name="stepNo">The step number for step-scoped matching, or null for no scoping.</param>
        /// <returns>The step text with deterministic values replaced by builtin placeholders where contracts match.</returns>
        protected override string ReverseBuiltinVariables(string content, List<TestCaseVariableEntity> variables, BuiltinVariableManager builtinManager, int? stepNo)
        {
            if (string.IsNullOrEmpty(content))
                return content ?? string.Empty;

            var strategy = new CompositeReverseResolutionStrategy(builtinManager);
            return strategy.ReverseBuiltinVariables(content, variables, stepNo, useStepScoping: true);
        }

        /// <summary>
        /// Validates and cleans up the content after reverse replacement.
        /// Removes artifacts that may result from overlapping replacements:
        /// <list type="bullet">
        ///   <item>Double braces: {{ → {, }} → } (caused when a placeholder is replaced inside another placeholder).</item>
        ///   <item>Empty braces: { } → removed (caused when a replacement results in an empty placeholder).</item>
        /// </list>
        /// This ensures the final write-back content has clean, well-formed variable placeholders.
        /// </summary>
        /// <param name="content">The content string after reverse replacement.</param>
        /// <returns>The cleaned-up content string with no replacement artifacts.</returns>
        protected override string ValidateIntegrity(string content)
        {
            if (string.IsNullOrEmpty(content))
                return content ?? string.Empty;

            string result = content;
            result = result.Replace("{{", "{").Replace("}}", "}");

            var emptyBraceRegex = new System.Text.RegularExpressions.Regex(@"\{\s*\}");
            result = emptyBraceRegex.Replace(result, string.Empty);

            return result;
        }

        /// <summary>
        /// Processes a list of <see cref="TestCaseSteps"/> objects for write-back, applying reverse
        /// variable replacement to both <c>action</c> and <c>expectation</c> fields of each step.
        /// 
        /// <para><b>Processing Per Step:</b></para>
        /// For each step, applies the three-phase reverse pipeline:
        /// <list type="number">
        ///   <item>ReverseUserVariables — Replace runtime values with {UserVarName} placeholders.</item>
        ///   <item>ReverseBuiltinVariables — Replace deterministic values with builtin placeholders (step-scoped).</item>
        ///   <item>ValidateIntegrity — Clean up replacement artifacts.</item>
        /// </list>
        /// 
        /// <para><b>Field Handling:</b></para>
        /// <list type="bullet">
        ///   <item><c>action</c> and <c>expectation</c>: Reverse-replaced with variable placeholders.</item>
        ///   <item><c>lockedStepScript</c>: Set to null (write-back resets step to natural language form).</item>
        ///   <item>Other fields (step_no, parameter, mcptool, contractType): Preserved without modification.</item>
        /// </list>
        /// </summary>
        /// <param name="steps">The list of test case steps with runtime values to restore.</param>
        /// <param name="variables">The variable contracts for reverse mapping.</param>
        /// <returns>A new list of steps with variable placeholders restored and lockedStepScript cleared.</returns>
        public List<TestCaseSteps> ProcessStepsForWriteBack(List<TestCaseSteps> steps, List<TestCaseVariableEntity> variables)
        {
            if (steps == null || !steps.Any())
                return steps;

            var processedSteps = new List<TestCaseSteps>();
            var builtinManager = GlobalContext.ServiceProvider?.GetService<BuiltinVariableManager>() ?? BuiltinVariableManager.Instance;

            foreach (var step in steps)
            {
                var processedStep = new TestCaseSteps
                {
                    step_no = step.step_no,
                    action = step.action ?? string.Empty,
                    expectation = step.expectation ?? string.Empty,
                    parameter = step.parameter,
                    mcptool = step.mcptool,
                    contractType = step.contractType,
                    lockedStepScript = null
                };

                int stepNo = step.step_no;

                var stepVariables = variables
                    .Where(v => !v.step_no.HasValue || v.step_no.Value == stepNo)
                    .ToList();

                processedStep.action = ReverseUserVariables(processedStep.action, stepVariables, builtinManager);
                processedStep.action = ReverseBuiltinVariables(processedStep.action, variables, builtinManager, stepNo);
                processedStep.action = ValidateIntegrity(processedStep.action);

                processedStep.expectation = ReverseUserVariables(processedStep.expectation, stepVariables, builtinManager);
                processedStep.expectation = ReverseBuiltinVariables(processedStep.expectation, variables, builtinManager, stepNo);
                processedStep.expectation = ValidateIntegrity(processedStep.expectation);

                processedSteps.Add(processedStep);
            }

            return processedSteps;
        }
    }
}
