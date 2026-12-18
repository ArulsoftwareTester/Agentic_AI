using System;
using System.Collections.Generic;
using System.Text;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Forward processor for the "Lock Mode" execution scenario.
    /// 
    /// <para><b>Scenario:</b> When a test step is locked (has a GenPhase_TestScript), the Python script
    /// contains {uservarname} placeholders that must be replaced with actual runtime values
    /// before the script is sent to the AI Agent for execution.</para>
    /// 
    /// <para><b>Content Format:</b></para>
    /// <list type="bullet">
    ///   <item>Input: Base64-encoded Python script (GenPhase_TestScript) with {uservarname} placeholders.</item>
    ///   <item>Output: Base64-encoded Python script with all placeholders replaced by actual values.</item>
    /// </list>
    /// 
    /// <para><b>Variable Resolution:</b></para>
    /// Resolves In-parameters from the database via
    /// <see cref="ForwardProcessorBase.ResolveFromDbAsync"/>.
    /// 
    /// <para><b>Replacement Order:</b></para>
    /// Same dynamic logic as <see cref="RunFromStandardProcessor"/>:
    /// <list type="bullet">
    ///   <item>If In-parameter values contain builtin placeholders: UserFirstThenBuiltin.</item>
    ///   <item>Otherwise: BuiltinFirstThenUser.</item>
    /// </list>
    /// 
    /// <para><b>Key Difference from RunFromStandardProcessor:</b></para>
    /// Uses <see cref="VariableReplacementHelper.ReplaceVariables"/> (plain-text replacement) instead of
    /// <see cref="VariableReplacementHelper.ReplaceVariablesInJson"/> (JSON-aware replacement),
    /// because the content is a Python script, not a JSON structure.
    /// </summary>
    [Obsolete("Use SimplifiedExecutionProcessor for exec-phase variable replacement in the three-phase architecture. Lock-mode steps are now standardized through the PreExec pipeline.")]
    public class LockModeProcessor : ForwardProcessorBase
    {
        /// <summary>
        /// Returns "LockModeProcessor" for logging and debugging.
        /// </summary>
        protected override string GetProcessorName() => "LockModeProcessor";

        /// <summary>
        /// Decodes the Base64-encoded GenPhase Python script into a UTF-8 string.
        /// Reads from <see cref="VariableProcessingContext.GenPhaseScript"/> instead of Content,
        /// because locked steps store their script in the GenPhaseScript field.
        /// Logs an error and returns empty string if GenPhaseScript is empty.
        /// </summary>
        /// <param name="context">The processing context containing the Base64-encoded GenPhaseScript.</param>
        /// <returns>The decoded Python script string, or the original content if decoding fails.</returns>
        protected override string DecodeContent(VariableProcessingContext context)
        {
            string content = context.GenPhaseScript ?? string.Empty;
            if (string.IsNullOrEmpty(content))
            {
                LogHelper.Error("LockModeProcessor: GenPhaseScript is empty, cannot execute");
                return string.Empty;
            }

            try
            {
                byte[] bytes = Convert.FromBase64String(content);
                return Encoding.UTF8.GetString(bytes);
            }
            catch (Exception ex)
            {
                LogHelper.Error("Base64 decode failed in LockModeProcessor", ex);
                return content;
            }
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
        /// Applies forward variable replacement using plain-text replacement for user variables.
        /// Uses <see cref="VariableReplacementHelper.ReplaceVariables"/> because the content
        /// is a Python script that does not require JSON-aware handling.
        /// </summary>
        /// <param name="content">The decoded Python script with variable placeholders.</param>
        /// <param name="variables">The resolved UserVarName → value dictionary.</param>
        /// <param name="order">The replacement order determined by <see cref="DetermineOrder"/>.</param>
        /// <param name="builtinManager">The builtin variable manager for deterministic variable replacement.</param>
        /// <param name="mapping">Dictionary to populate with deterministic value → name mappings.</param>
        /// <returns>The Python script with all placeholders replaced by actual values.</returns>
        protected override async Task<string> ApplyReplacement(string content, Dictionary<string, string> variables,
            ReplacementOrder order, BuiltinVariableManager builtinManager, Dictionary<string, string> mapping)
        {
            return await ApplyForwardReplacement(content, variables, order, builtinManager, mapping,
                (c, v) => VariableReplacementHelper.ReplaceVariables(c, v));
        }

        /// <summary>
        /// Encodes the processed Python script back to Base64 format.
        /// This is the inverse of <see cref="DecodeContent"/>.
        /// </summary>
        /// <param name="content">The processed Python script with variables replaced.</param>
        /// <returns>The Base64-encoded Python script, or the original content if encoding fails.</returns>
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
                LogHelper.Error("Base64 encode failed in LockModeProcessor", ex);
                return content;
            }
        }
    }
}
