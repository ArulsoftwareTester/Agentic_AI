using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Abstract base class for reverse variable processors using the Template Method pattern.
    /// Reverse processors replace actual runtime values with variable placeholders ({UserVarName}, {datetime}),
    /// restoring the template form of the content.
    /// 
    /// <para><b>Processing Pipeline:</b></para>
    /// <list type="number">
    ///   <item>ReverseUserVariables — Replace runtime values with {UserVarName} placeholders.</item>
    ///   <item>ReverseBuiltinVariables — Replace resolved deterministic values (e.g., "2026-04-30T10:15:30") with builtin placeholders (e.g., "{datetime}").</item>
    ///   <item>ValidateIntegrity — Clean up any artifacts from the replacement process (e.g., double braces, empty braces).</item>
    /// </list>
    /// 
    /// <para><b>Key Design Principle:</b></para>
    /// Reverse processing is the inverse of forward processing. While forward processors go
    /// placeholder → value, reverse processors go value → placeholder. This is essential for
    /// the WriteBack feature (restoring standardized steps to template form) and the GenPhase
    /// feature (restoring Python scripts to template form after execution).
    /// 
    /// <para><b>Concrete Implementations:</b></para>
    /// <list type="bullet">
    ///   <item><see cref="WriteBackProcessor"/> — Restores placeholders in natural language steps for write-back to original test case.</item>
    ///   <item><see cref="GenPhaseProcessor"/> — Restores placeholders in Python scripts after execution.</item>
    /// </list>
    /// </summary>
    public abstract class ReverseProcessorBase : IVariableProcessor
    {
        /// <summary>
        /// Executes the reverse variable processing pipeline.
        /// Replaces runtime values with variable placeholders in three phases:
        /// user variables → builtin variables → integrity validation.
        /// On failure, returns a <see cref="VariableProcessingResult"/> with the error message instead of throwing.
        /// </summary>
        /// <param name="context">
        /// The processing context. Must contain <c>Content</c> (the text with runtime values)
        /// and <c>Variables</c> (the variable contracts with OriginalValue/ResolvedValue for reverse mapping).
        /// </param>
        /// <returns>
        /// A <see cref="VariableProcessingResult"/> with <c>Success=true</c> and the restored template content,
        /// or <c>Success=false</c> with an error message if an exception occurs.
        /// </returns>
        public Task<VariableProcessingResult> ProcessAsync(VariableProcessingContext context)
        {
            try
            {
                string content = context.Content ?? string.Empty;
                var builtinManager = GlobalContext.ServiceProvider?.GetService<BuiltinVariableManager>() ?? BuiltinVariableManager.Instance;

                content = ReverseUserVariables(content, context.Variables, builtinManager);
                content = ReverseBuiltinVariables(content, context.Variables, builtinManager, context.StepNo);
                content = ValidateIntegrity(content);

                LogHelper.Info($"{GetProcessorName()}: Reverse processing completed");

                return Task.FromResult(VariableProcessingResult.Ok(content));
            }
            catch (Exception ex)
            {
                LogHelper.Error($"{GetProcessorName()} failed", ex);
                return Task.FromResult(VariableProcessingResult.Fail(ex.Message));
            }
        }

        /// <summary>
        /// Returns the processor name for logging and debugging purposes.
        /// Each concrete processor must provide a unique, human-readable name.
        /// </summary>
        /// <returns>The processor name string (e.g., "WriteBackProcessor").</returns>
        protected abstract string GetProcessorName();

        /// <summary>
        /// Replaces runtime user variable values with {UserVarName} placeholders.
        /// Uses the variable contracts' OriginalValue and ResolvedValue fields to perform reverse mapping.
        /// 
        /// <para><b>Replacement Strategy:</b></para>
        /// <list type="bullet">
        ///   <item>WriteBackProcessor: Two-phase replacement — first OriginalValue-based replacement via
        ///   <see cref="VariableReplacementHelper.EnhancedVariableReplacement"/>, then ResolvedValue-based
        ///   replacement for variables where ResolvedValue differs from OriginalValue.</item>
        ///   <item>GenPhaseProcessor: Single-phase OriginalValue-based replacement via
        ///   <see cref="VariableReplacementHelper.EnhancedVariableReplacement"/>.</item>
        /// </list>
        /// </summary>
        /// <param name="content">The content string containing runtime user variable values.</param>
        /// <param name="variables">The variable contracts with OriginalValue/ResolvedValue for reverse mapping.</param>
        /// <param name="builtinManager">The builtin variable manager for composite variable detection.</param>
        /// <returns>The content string with runtime values replaced by {UserVarName} placeholders.</returns>
        protected abstract string ReverseUserVariables(string content, List<TestCaseVariableEntity> variables, BuiltinVariableManager builtinManager);

        /// <summary>
        /// Replaces resolved deterministic variable values with builtin placeholders.
        /// Detects values like "2026-04-30T10:15:30" in the content and replaces them with "{datetime}",
        /// but only when a matching variable contract confirms the placeholder was originally present.
        /// 
        /// <para><b>Step Scoping:</b></para>
        /// WriteBackProcessor uses step-scoped contract matching to avoid false positives —
        /// a date value is only replaced with {datetime} if a variable contract for the same step
        /// contains {datetime} in its OriginalValue. GenPhaseProcessor does not scope by step.
        /// </summary>
        /// <param name="content">The content string with resolved deterministic values.</param>
        /// <param name="variables">The variable contracts used to validate replacement eligibility.</param>
        /// <param name="builtinManager">The builtin variable manager for detection and restoration.</param>
        /// <param name="stepNo">The step number for step-scoped matching, or null for no scoping.</param>
        /// <returns>The content string with deterministic values replaced by builtin placeholders.</returns>
        protected abstract string ReverseBuiltinVariables(string content, List<TestCaseVariableEntity> variables, BuiltinVariableManager builtinManager, int? stepNo);

        /// <summary>
        /// Validates and cleans up the content after reverse replacement.
        /// Removes artifacts that may result from the replacement process:
        /// <list type="bullet">
        ///   <item>Double braces ({{ → {, }} → }) caused by overlapping replacements.</item>
        ///   <item>Empty braces ({ }) with no variable name inside.</item>
        /// </list>
        /// Default implementation returns content unchanged. WriteBackProcessor overrides this
        /// to perform cleanup; GenPhaseProcessor uses the default.
        /// </summary>
        /// <param name="content">The content string after reverse replacement.</param>
        /// <returns>The cleaned-up content string.</returns>
        protected virtual string ValidateIntegrity(string content) => content;
    }
}
