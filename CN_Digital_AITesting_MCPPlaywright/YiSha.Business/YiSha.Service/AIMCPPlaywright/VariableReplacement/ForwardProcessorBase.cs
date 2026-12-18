using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Abstract base class for forward variable processors using the Template Method pattern.
    /// Forward processors replace variable placeholders ({UserVarName}, {datetime}) with actual runtime values.
    /// 
    /// <para><b>Processing Pipeline:</b></para>
    /// <list type="number">
    ///   <item>DecodeContent — Convert the raw content (e.g., Base64 → JSON/text) into processable form.</item>
    ///   <item>ResolveInputVariablesAsync — Build the UserVarName → value dictionary from the database.</item>
    ///   <item>DetectDeterministicInValues — Check if any In-parameter values contain builtin placeholders.</item>
    ///   <item>DetermineOrder — Decide replacement order based on deterministic detection result.</item>
    ///   <item>ApplyReplacement — Execute the actual variable replacement in the determined order.</item>
    ///   <item>EncodeResult — Convert the processed content back to the expected output format (e.g., text → Base64).</item>
    /// </list>
    /// 
    /// <para><b>Replacement Order Logic:</b></para>
    /// When an In-parameter value contains a builtin placeholder (e.g., projectname = "project-{datetime}"),
    /// the UserFirstThenBuiltin order is required to avoid premature builtin replacement:
    /// <list type="bullet">
    ///   <item>UserFirstThenBuiltin: {projectname} → project-{datetime} → project-2026-04-30T10:15:30</item>
    ///   <item>BuiltinFirstThenUser: {datetime} → 2026-04-30T10:15:30, then {projectname} → project-{datetime} (WRONG)</item>
    /// </list>
    /// 
    /// <para><b>Concrete Implementations:</b></para>
    /// <list type="bullet">
    ///   <item><see cref="RunFromStandardProcessor"/> — Replaces placeholders in Base64-encoded TestStepComplete JSON.</item>
    ///   <item><see cref="LockModeProcessor"/> — Replaces placeholders in Base64-encoded GenPhase Python script.</item>
    ///   <item><see cref="RunFromStartProcessor"/> — Replaces placeholders in natural language step objects.</item>
    /// </list>
    /// </summary>
    public abstract class ForwardProcessorBase : IVariableProcessor
    {
        /// <summary>
        /// Executes the forward variable processing pipeline.
        /// Decodes content → resolves variables → determines order → applies replacement → encodes result.
        /// On failure, returns a <see cref="VariableProcessingResult"/> with the error message instead of throwing.
        /// </summary>
        /// <param name="context">The processing context containing content, test case ID, suite ID, and configuration.</param>
        /// <returns>
        /// A <see cref="VariableProcessingResult"/> with <c>Success=true</c> and the processed content,
        /// or <c>Success=false</c> with an error message if an exception occurs.
        /// </returns>
        public async Task<VariableProcessingResult> ProcessAsync(VariableProcessingContext context)
        {
            try
            {
                string content = DecodeContent(context);
                if (string.IsNullOrEmpty(content))
                {
                    return VariableProcessingResult.Ok(EncodeResult(string.Empty));
                }

                var inputVariables = await ResolveInputVariablesAsync(context);

                var builtinManager = BuiltinVariableManager.Instance;
                var deterministicMapping = new Dictionary<string, string>();

                bool hasDeterministicInValues = DetectDeterministicInValues(inputVariables, builtinManager);
                ReplacementOrder order = DetermineOrder(hasDeterministicInValues);

                LogHelper.Info($"{GetProcessorName()}: Order={order}, HasDeterministicInValues={hasDeterministicInValues}, InputVariables={inputVariables.Count}");

                string result = await ApplyReplacement(content, inputVariables, order, builtinManager, deterministicMapping);

                return VariableProcessingResult.Ok(EncodeResult(result), deterministicMapping);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"{GetProcessorName()} failed: TestCaseId={context.TestCaseId}", ex);
                return VariableProcessingResult.Fail(ex.Message);
            }
        }

        /// <summary>
        /// Returns the processor name for logging and debugging purposes.
        /// Each concrete processor must provide a unique, human-readable name.
        /// </summary>
        /// <returns>The processor name string (e.g., "RunFromStandardProcessor").</returns>
        protected abstract string GetProcessorName();

        /// <summary>
        /// Decodes the raw content from the context into a processable string.
        /// Different processors handle different content formats:
        /// <list type="bullet">
        ///   <item>RunFromStandardProcessor: Base64 → UTF-8 JSON string.</item>
        ///   <item>LockModeProcessor: Base64 → UTF-8 Python script string.</item>
        ///   <item>RunFromStartProcessor: Returns Content as-is (plain text).</item>
        /// </list>
        /// </summary>
        /// <param name="context">The processing context containing the raw content.</param>
        /// <returns>The decoded content string ready for variable replacement.</returns>
        protected abstract string DecodeContent(VariableProcessingContext context);

        /// <summary>
        /// Resolves the input variable dictionary (UserVarName → value) for the current test case.
        /// Typically queries the database via <see cref="ResolveFromDbAsync"/>.
        /// RunFromStartProcessor may also use pre-resolved InputVariables from the context.
        /// </summary>
        /// <param name="context">The processing context containing TestCaseId and SuiteId.</param>
        /// <returns>A dictionary mapping UserVarName to its resolved value string.</returns>
        protected abstract Task<Dictionary<string, string>> ResolveInputVariablesAsync(VariableProcessingContext context);

        /// <summary>
        /// Determines the replacement order based on whether In-parameter values contain builtin placeholders.
        /// When deterministic In-values are detected, UserFirstThenBuiltin order is required
        /// to prevent premature builtin replacement that would break composite variable resolution.
        /// </summary>
        /// <param name="hasDeterministicInValues">True if any In-parameter value contains a builtin placeholder like {datetime}.</param>
        /// <returns>The <see cref="ReplacementOrder"/> to use for this processing run.</returns>
        protected abstract ReplacementOrder DetermineOrder(bool hasDeterministicInValues);

        /// <summary>
        /// Applies variable replacement to the decoded content using the determined order.
        /// Delegates to <see cref="ApplyForwardReplacement"/> with a scenario-specific user variable replacer function.
        /// The replacer function differs by content format:
        /// <list type="bullet">
        ///   <item>RunFromStandardProcessor: Uses <see cref="VariableReplacementHelper.ReplaceVariablesInJson"/> for JSON content.</item>
        ///   <item>LockModeProcessor / RunFromStartProcessor: Uses <see cref="VariableReplacementHelper.ReplaceVariables"/> for plain text.</item>
        /// </list>
        /// </summary>
        /// <param name="content">The decoded content string with variable placeholders.</param>
        /// <param name="variables">The resolved UserVarName → value dictionary.</param>
        /// <param name="order">The replacement order determined by <see cref="DetermineOrder"/>.</param>
        /// <param name="builtinManager">The builtin variable manager for {datetime}, {guid}, {uuid} replacement.</param>
        /// <param name="mapping">Dictionary to populate with deterministic value → name mappings for downstream use.</param>
        /// <returns>The content string with all variable placeholders replaced by actual values.</returns>
        protected abstract Task<string> ApplyReplacement(string content, Dictionary<string, string> variables,
            ReplacementOrder order, BuiltinVariableManager builtinManager, Dictionary<string, string> mapping);

        /// <summary>
        /// Encodes the processed content back to the expected output format.
        /// Inverse of <see cref="DecodeContent"/>:
        /// <list type="bullet">
        ///   <item>RunFromStandardProcessor: UTF-8 string → Base64.</item>
        ///   <item>LockModeProcessor: UTF-8 string → Base64.</item>
        ///   <item>RunFromStartProcessor: Returns content as-is (no encoding).</item>
        /// </list>
        /// </summary>
        /// <param name="content">The processed content string with variables replaced.</param>
        /// <returns>The encoded content string in the output format expected by the caller.</returns>
        protected abstract string EncodeResult(string content);

        /// <summary>
        /// Detects whether any In-parameter values contain builtin variable placeholders.
        /// Scans all values in the input variables dictionary for patterns like {datetime}, {guid}, {uuid}.
        /// When detected, the replacement order must be UserFirstThenBuiltin to handle composite variables correctly.
        /// </summary>
        /// <param name="inputVariables">The resolved UserVarName → value dictionary to scan.</param>
        /// <param name="builtinManager">The builtin variable manager used for detection.</param>
        /// <returns>True if at least one In-parameter value contains a builtin placeholder; false otherwise.</returns>
        protected virtual bool DetectDeterministicInValues(Dictionary<string, string> inputVariables, BuiltinVariableManager builtinManager)
        {
            if (inputVariables == null || !inputVariables.Any())
                return false;

            foreach (var kvp in inputVariables)
            {
                if (!string.IsNullOrEmpty(kvp.Value))
                {
                    var detected = builtinManager.DetectBuiltinVariables(kvp.Value);
                    if (detected != null && detected.Any())
                        return true;
                }
            }
            return false;
        }

        /// <summary>
        /// Resolves In-parameter values from the database.
        /// Queries all variable contracts for the given test case, then for each In-type variable,
        /// reads its value from ResolvedValue or OriginalValue in the database.
        /// </summary>
        /// <param name="testCaseId">The test case ID whose In-parameters need resolution.</param>
        /// <param name="suiteId">The suite ID for cross-test-case variable resolution.</param>
        /// <param name="isLockQuery">Whether the test case is in lock-query mode, affecting value resolution logic.</param>
        /// <returns>A dictionary mapping UserVarName to its resolved value.</returns>
        protected async Task<Dictionary<string, string>> ResolveFromDbAsync(long testCaseId, long suiteId, bool isLockQuery)
        {
            var inputVariables = new Dictionary<string, string>();
            try
            {
                var variableService = new TestCaseVariableService();
                var caseVariables = await variableService.GetByTestCaseId(testCaseId, suiteId);

                if (caseVariables != null)
                {
                    foreach (var variable in caseVariables)
                    {
                        if (variable.ContractType == VariableContractTypeEnum.In && !string.IsNullOrEmpty(variable.UserVarName))
                        {
                            string value = !string.IsNullOrEmpty(variable.ResolvedValue) ? variable.ResolvedValue : variable.OriginalValue;

                            if (!string.IsNullOrEmpty(value) && !inputVariables.ContainsKey(variable.UserVarName))
                            {
                                inputVariables[variable.UserVarName] = value;
                                LogHelper.Info($"Resolved In parameter: {variable.UserVarName} = {value}");
                            }
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"ResolveFromDbAsync failed: TestCaseId={testCaseId}", ex);
            }
            return inputVariables;
        }

        /// <summary>
        /// Applies forward variable replacement in the specified order.
        /// Handles both replacement orders:
        /// <list type="bullet">
        ///   <item><b>UserFirstThenBuiltin:</b> Replace user variables first, then builtin variables.
        ///   Required when user variable values contain builtin placeholders (override flow).
        ///   Example: {projectname} → project-{datetime} → project-2026-04-30T10:15:30</item>
        ///   <item><b>BuiltinFirstThenUser:</b> Replace builtin variables first, then user variables.
        ///   Standard flow when user variable values are plain strings without builtin placeholders.
        ///   Example: {datetime} → 2026-04-30T10:15:30, then {projectname} → myproject</item>
        /// </list>
        /// </summary>
        /// <param name="content">The decoded content string with variable placeholders.</param>
        /// <param name="variables">The resolved UserVarName → value dictionary.</param>
        /// <param name="order">The replacement order to apply.</param>
        /// <param name="builtinManager">The builtin variable manager for deterministic variable replacement.</param>
        /// <param name="mapping">Dictionary to populate with deterministic value → name mappings.</param>
        /// <param name="replaceUserVars">
        /// The user variable replacer function. Different content formats require different replacers:
        /// JSON content uses <see cref="VariableReplacementHelper.ReplaceVariablesInJson"/>,
        /// plain text uses <see cref="VariableReplacementHelper.ReplaceVariables"/>.
        /// </param>
        /// <returns>The content string with all placeholders replaced by actual values.</returns>
        protected async Task<string> ApplyForwardReplacement(string content, Dictionary<string, string> variables,
            ReplacementOrder order, BuiltinVariableManager builtinManager, Dictionary<string, string> mapping,
            Func<string, Dictionary<string, string>, string> replaceUserVars)
        {
            var strategy = new StandardResolutionStrategy(replaceUserVars);
            var result = await strategy.ResolveAsync(content, variables, builtinManager, order);

            if (!result.Success)
            {
                LogHelper.Error($"ApplyForwardReplacement strategy failed: {result.ErrorMessage}");
                return content;
            }

            foreach (var kvp in result.DeterministicMapping)
            {
                if (!mapping.ContainsKey(kvp.Key))
                {
                    mapping[kvp.Key] = kvp.Value;
                }
            }

            return result.ProcessedContent;
        }
    }
}
