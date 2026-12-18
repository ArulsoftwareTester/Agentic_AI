using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Forward processor for the "Run From Start" execution scenario.
    /// 
    /// <para><b>Scenario:</b> When a test case is executed from the very beginning (no standardized steps yet),
    /// variable placeholders in the natural language steps must be replaced with actual runtime values
    /// before the steps are sent to the AI Agent for script generation.</para>
    /// 
    /// <para><b>Content Format:</b></para>
    /// <list type="bullet">
    ///   <item>Input: Plain text content (natural language steps) or pre-resolved InputVariables.</item>
    ///   <item>Output: Plain text with all placeholders replaced by actual values (no encoding).</item>
    /// </list>
    /// 
    /// <para><b>Variable Resolution:</b></para>
    /// Supports two resolution strategies:
    /// <list type="number">
    ///   <item>If <see cref="VariableProcessingContext.InputVariables"/> is provided by the caller,
    ///   uses those pre-resolved variables directly (avoids redundant database queries).</item>
    ///   <item>Otherwise, resolves In-parameters from the variable pool via
    ///   <see cref="ForwardProcessorBase.ResolveFromDbAsync"/>.</item>
    /// </list>
    /// 
    /// <para><b>Replacement Order:</b></para>
    /// Always uses <see cref="ReplacementOrder.UserFirstThenBuiltin"/> regardless of deterministic detection.
    /// This is because RunFromStart processes natural language steps where user variables
    /// should be expanded first to produce the most readable output for AI Agent consumption.
    /// 
    /// <para><b>Step-Level Processing:</b></para>
    /// In addition to the standard <see cref="ProcessAsync"/> pipeline, provides
    /// <see cref="ProcessSteps"/> for step-by-step processing of <see cref="TestCaseSteps"/> objects,
    /// replacing variables in both the <c>action</c> and <c>expectation</c> fields of each step.
    /// </summary>
    public class RunFromStartProcessor : ForwardProcessorBase, IStepForwardProcessor
    {
        /// <summary>
        /// Returns "RunFromStartProcessor" for logging and debugging.
        /// </summary>
        protected override string GetProcessorName() => "RunFromStartProcessor";

        /// <summary>
        /// Returns the Content as-is without any decoding.
        /// RunFromStart processes natural language text that does not require Base64 encoding/decoding.
        /// </summary>
        /// <param name="context">The processing context containing the plain text Content.</param>
        /// <returns>The Content string, or empty string if Content is null.</returns>
        protected override string DecodeContent(VariableProcessingContext context)
        {
            return context.Content ?? string.Empty;
        }

        /// <summary>
        /// Resolves input variables with a fallback strategy.
        /// If the caller has pre-resolved variables in <see cref="VariableProcessingContext.InputVariables"/>,
        /// uses those directly. Otherwise, resolves from the variable pool.
        /// </summary>
        /// <param name="context">The processing context containing InputVariables or TestCaseId/SuiteId for pool resolution.</param>
        /// <returns>A dictionary mapping UserVarName to its resolved value.</returns>
        [Obsolete("Use ResolvedValue from PreprocessAsync. Variables are resolved during PreExec phase.", false)]
        protected override Task<Dictionary<string, string>> ResolveInputVariablesAsync(VariableProcessingContext context)
        {
            if (context.InputVariables != null && context.InputVariables.Any())
            {
                return Task.FromResult(context.InputVariables);
            }
            return ResolveFromDbAsync(context.TestCaseId, context.SuiteId, context.IsLockQuery);
        }

        /// <summary>
        /// Always returns <see cref="ReplacementOrder.UserFirstThenBuiltin"/>.
        /// RunFromStart always processes user variables first because natural language steps
        /// should expand user variables before builtin variables for optimal AI Agent readability.
        /// </summary>
        /// <param name="hasDeterministicInValues">Ignored — always uses UserFirstThenBuiltin order.</param>
        /// <returns>Always <see cref="ReplacementOrder.UserFirstThenBuiltin"/>.</returns>
        protected override ReplacementOrder DetermineOrder(bool hasDeterministicInValues)
        {
            return ReplacementOrder.UserFirstThenBuiltin;
        }

        /// <summary>
        /// Applies forward variable replacement using plain-text replacement for user variables.
        /// Uses <see cref="VariableReplacementHelper.ReplaceVariables"/> because the content
        /// is natural language text, not JSON or Python script.
        /// </summary>
        /// <param name="content">The plain text content with variable placeholders.</param>
        /// <param name="variables">The resolved UserVarName → value dictionary.</param>
        /// <param name="order">The replacement order (always UserFirstThenBuiltin for this processor).</param>
        /// <param name="builtinManager">The builtin variable manager for deterministic variable replacement.</param>
        /// <param name="mapping">Dictionary to populate with deterministic value → name mappings.</param>
        /// <returns>The text with all placeholders replaced by actual values.</returns>
        protected override async Task<string> ApplyReplacement(string content, Dictionary<string, string> variables,
            ReplacementOrder order, BuiltinVariableManager builtinManager, Dictionary<string, string> mapping)
        {
            return await ApplyForwardReplacement(content, variables, order, builtinManager, mapping,
                (c, v) => VariableReplacementHelper.ReplaceVariables(c, v));
        }

        /// <summary>
        /// Returns the content as-is without any encoding.
        /// RunFromStart produces plain text output that does not require Base64 encoding.
        /// </summary>
        /// <param name="content">The processed text with variables replaced.</param>
        /// <returns>The content string unchanged.</returns>
        protected override string EncodeResult(string content)
        {
            return content;
        }

        /// <summary>
        /// Processes a list of <see cref="TestCaseSteps"/> objects, replacing variable placeholders
        /// in both the <c>action</c> and <c>expectation</c> fields of each step.
        /// 
        /// <para><b>Processing Order:</b></para>
        /// For each step, applies user variable replacement first, then builtin variable replacement,
        /// consistent with the <see cref="ReplacementOrder.UserFirstThenBuiltin"/> order.
        /// 
        /// <para><b>Field Preservation:</b></para>
        /// Preserves all other step fields (step_no, parameter, mcptool, contractType, lockedStepScript)
        /// without modification.
        /// </summary>
        /// <param name="steps">The list of test case steps with variable placeholders.</param>
        /// <param name="inputVariables">The resolved UserVarName → value dictionary.</param>
        /// <param name="builtinManager">The builtin variable manager for deterministic variable replacement.</param>
        /// <returns>A new list of steps with variables replaced in action and expectation fields.</returns>
        public List<TestCaseSteps> ProcessSteps(
            List<TestCaseSteps> steps,
            Dictionary<string, string> inputVariables,
            BuiltinVariableManager builtinManager)
        {
            if (steps == null || !steps.Any())
                return steps;

            var processedSteps = new List<TestCaseSteps>();
            foreach (var step in steps)
            {
                var processedStep = new TestCaseSteps
                {
                    step_no = step.step_no,
                    action = step.action,
                    expectation = step.expectation,
                    parameter = step.parameter,
                    mcptool = step.mcptool,
                    contractType = step.contractType,
                    lockedStepScript = step.lockedStepScript
                };

                if (inputVariables != null && inputVariables.Any())
                {
                    processedStep.action = VariableReplacementHelper.ReplaceVariables(processedStep.action, inputVariables);
                    processedStep.expectation = VariableReplacementHelper.ReplaceVariables(processedStep.expectation, inputVariables);
                }

                processedStep.action = builtinManager.ReplaceBuiltinVariables(processedStep.action);
                processedStep.expectation = builtinManager.ReplaceBuiltinVariables(processedStep.expectation);

                processedSteps.Add(processedStep);
            }

            return processedSteps;
        }
    }
}
