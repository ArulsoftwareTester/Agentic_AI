using System;
using System.Collections.Generic;
using System.Text;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Forward processor for the "Run From Standard" execution scenario.
    /// 
    /// <para><b>Scenario:</b> When a test case is executed from its standardized steps (TestStepComplete),
    /// all variable placeholders in the step JSON must be replaced with actual runtime values
    /// before sending to the AI Agent for execution.</para>
    /// 
    /// <para><b>Content Format:</b></para>
    /// <list type="bullet">
    ///   <item>Input: Base64-encoded JSON string (TestStepComplete / TestStepEntity).</item>
    ///   <item>Output: Base64-encoded JSON string with all placeholders replaced by actual values.</item>
    /// </list>
    /// 
    /// <para><b>Variable Resolution:</b></para>
    /// Resolves In-parameters from the database via
    /// <see cref="ForwardProcessorBase.ResolveFromDbAsync"/>.
    /// This allows accessing Out variables from previously executed test cases in the same suite.
    /// 
    /// <para><b>Replacement Order:</b></para>
    /// Dynamically determined based on whether In-parameter values contain builtin placeholders:
    /// <list type="bullet">
    ///   <item>If detected: <see cref="ReplacementOrder.UserFirstThenBuiltin"/> (override flow for composite variables).</item>
    ///   <item>Otherwise: <see cref="ReplacementOrder.BuiltinFirstThenUser"/> (standard flow).</item>
    /// </list>
    /// 
    /// <para><b>JSON-Specific Handling:</b></para>
    /// Uses <see cref="VariableReplacementHelper.ReplaceVariablesInJson"/> instead of plain-text replacement
    /// because the content is a JSON structure where placeholder patterns may appear inside JSON string values.
    /// JSON-aware replacement ensures that JSON structural characters are not corrupted.
    /// </summary>
    [Obsolete("Use SimplifiedExecutionProcessor for exec-phase variable replacement in the three-phase architecture. This processor uses BuiltinVariableManager which is no longer needed for PreExec-resolved variables.")]
    public class RunFromStandardProcessor : ForwardProcessorBase
    {
        /// <summary>
        /// Returns "RunFromStandardProcessor" for logging and debugging.
        /// </summary>
        protected override string GetProcessorName() => "RunFromStandardProcessor";

        /// <summary>
        /// Decodes the Base64-encoded TestStepComplete JSON into a UTF-8 string.
        /// If the content is not valid Base64, returns it as-is (fallback for plain text content).
        /// </summary>
        /// <param name="context">The processing context containing the Base64-encoded Content.</param>
        /// <returns>The decoded JSON string, or the original content if decoding fails.</returns>
        protected override string DecodeContent(VariableProcessingContext context)
        {
            string content = context.Content ?? string.Empty;
            if (string.IsNullOrEmpty(content))
                return string.Empty;

            if (IsBase64String(content))
            {
                try
                {
                    byte[] bytes = Convert.FromBase64String(content);
                    return Encoding.UTF8.GetString(bytes);
                }
                catch (Exception ex)
                {
                    LogHelper.Error("Base64 decode failed in RunFromStandardProcessor", ex);
                    return content;
                }
            }
            return content;
        }

        /// <summary>
        /// Resolves In-parameter values from the database.
        /// Delegates to <see cref="ForwardProcessorBase.ResolveFromDbAsync"/>.
        /// </summary>
        /// <param name="context">The processing context containing TestCaseId, SuiteId, and IsLockQuery.</param>
        /// <returns>A dictionary mapping UserVarName to its resolved value.</returns>
        protected override Task<Dictionary<string, string>> ResolveInputVariablesAsync(VariableProcessingContext context)
        {
            return ResolveFromDbAsync(context.TestCaseId, context.SuiteId, context.IsLockQuery);
        }

        /// <summary>
        /// Determines the replacement order based on whether In-parameter values contain builtin placeholders.
        /// When composite variables are detected (e.g., projectname = "project-{datetime}"),
        /// uses UserFirstThenBuiltin order to prevent premature builtin replacement.
        /// Otherwise uses the standard BuiltinFirstThenUser order.
        /// </summary>
        /// <param name="hasDeterministicInValues">True if any In-parameter value contains a builtin placeholder.</param>
        /// <returns>
        /// <see cref="ReplacementOrder.UserFirstThenBuiltin"/> if deterministic In-values are detected;
        /// <see cref="ReplacementOrder.BuiltinFirstThenUser"/> otherwise.
        /// </returns>
        protected override ReplacementOrder DetermineOrder(bool hasDeterministicInValues)
        {
            return hasDeterministicInValues
                ? ReplacementOrder.UserFirstThenBuiltin
                : ReplacementOrder.BuiltinFirstThenUser;
        }

        /// <summary>
        /// Applies forward variable replacement using JSON-aware replacement for user variables.
        /// Uses <see cref="VariableReplacementHelper.ReplaceVariablesInJson"/> because the content
        /// is a JSON structure that requires special handling to avoid corrupting JSON syntax.
        /// </summary>
        /// <param name="content">The decoded JSON string with variable placeholders.</param>
        /// <param name="variables">The resolved UserVarName → value dictionary.</param>
        /// <param name="order">The replacement order determined by <see cref="DetermineOrder"/>.</param>
        /// <param name="builtinManager">The builtin variable manager for deterministic variable replacement.</param>
        /// <param name="mapping">Dictionary to populate with deterministic value → name mappings.</param>
        /// <returns>The JSON string with all placeholders replaced by actual values.</returns>
        protected override async Task<string> ApplyReplacement(string content, Dictionary<string, string> variables,
            ReplacementOrder order, BuiltinVariableManager builtinManager, Dictionary<string, string> mapping)
        {
            return await ApplyForwardReplacement(content, variables, order, builtinManager, mapping,
                (c, v) => VariableReplacementHelper.ReplaceVariablesInJson(c, v));
        }

        /// <summary>
        /// Encodes the processed JSON string back to Base64 format.
        /// This is the inverse of <see cref="DecodeContent"/>.
        /// </summary>
        /// <param name="content">The processed JSON string with variables replaced.</param>
        /// <returns>The Base64-encoded JSON string, or the original content if encoding fails.</returns>
        protected override string EncodeResult(string content)
        {
            if (string.IsNullOrEmpty(content))
                return string.Empty;

            try
            {
                byte[] bytes = Encoding.UTF8.GetBytes(content);
                return Convert.ToBase64String(bytes);
            }
            catch (Exception ex)
            {
                LogHelper.Error("Base64 encode failed in RunFromStandardProcessor", ex);
                return content;
            }
        }

        /// <summary>
        /// Checks whether a string is a valid Base64-encoded string.
        /// Used to determine if content needs Base64 decoding before processing.
        /// </summary>
        /// <param name="str">The string to check.</param>
        /// <returns>True if the string is valid Base64; false otherwise.</returns>
        private static bool IsBase64String(string str)
        {
            if (string.IsNullOrEmpty(str))
                return false;
            try
            {
                Convert.FromBase64String(str);
                return true;
            }
            catch { return false; }
        }
    }
}
