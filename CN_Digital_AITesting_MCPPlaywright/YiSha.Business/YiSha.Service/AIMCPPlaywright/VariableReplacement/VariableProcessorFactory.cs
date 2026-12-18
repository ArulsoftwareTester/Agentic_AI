using System;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    /// <summary>
    /// Factory for creating <see cref="IVariableProcessor"/> instances based on the processing scenario.
    /// 
    /// <para><b>Usage:</b></para>
    /// <code>
    /// var processor = VariableProcessorFactory.Create(ProcessingScenario.RunFromStandard);
    /// var result = await processor.ProcessAsync(context);
    /// </code>
    /// 
    /// <para><b>Scenario-to-Processor Mapping:</b></para>
    /// <list type="table">
    ///   <listheader>
    ///     <term>Scenario</term>
    ///     <description>Processor</description>
    ///   </listheader>
    ///   <item>
    ///     <term><see cref="ProcessingScenario.RunFromStandard"/></term>
    ///     <description><see cref="RunFromStandardProcessor"/> — Forward, Base64 JSON, dynamic order</description>
    ///   </item>
    ///   <item>
    ///     <term><see cref="ProcessingScenario.Lock"/></term>
    ///     <description><see cref="LockModeProcessor"/> — Forward, Base64 Python script, dynamic order</description>
    ///   </item>
    ///   <item>
    ///     <term><see cref="ProcessingScenario.RunFromStart"/></term>
    ///     <description><see cref="RunFromStartProcessor"/> — Forward, plain text, UserFirstThenBuiltin</description>
    ///   </item>
    ///   <item>
    ///     <term><see cref="ProcessingScenario.WriteBack"/></term>
    ///     <description><see cref="WriteBackProcessor"/> — Reverse, two-phase user + step-scoped builtin</description>
    ///   </item>
    ///   <item>
    ///     <term><see cref="ProcessingScenario.GenPhase"/></term>
    ///     <description><see cref="GenPhaseProcessor"/> — Reverse, single-phase user + contract-validated builtin</description>
    ///   </item>
    /// </list>
    /// 
    /// <para><b>Typed Factory Methods:</b></para>
    /// For scenarios that require processor-specific methods (e.g., <see cref="IStepForwardProcessor.ProcessSteps"/>),
    /// use the typed factory methods that return the extended interface instead of the base <see cref="IVariableProcessor"/>.
    /// 
    /// <para><b>Design Note:</b></para>
    /// This factory uses simple instantiation (new()) rather than DI because processors are stateless
    /// and lightweight. If processors become stateful or require injected dependencies in the future,
    /// consider migrating to an IServiceProvider-based factory.
    /// </summary>
    public static class VariableProcessorFactory
    {
        /// <summary>
        /// Creates a variable processor instance for the specified processing scenario.
        /// </summary>
        /// <param name="scenario">The processing scenario determining which processor to create.</param>
        /// <returns>An <see cref="IVariableProcessor"/> instance configured for the specified scenario.</returns>
        /// <exception cref="ArgumentException">Thrown when an unknown scenario value is provided.</exception>
        public static IVariableProcessor Create(ProcessingScenario scenario)
        {
            return scenario switch
            {
                ProcessingScenario.RunFromStandard => new RunFromStandardProcessor(),
                ProcessingScenario.Lock => new LockModeProcessor(),
                ProcessingScenario.RunFromStart => new RunFromStartProcessor(),
                ProcessingScenario.WriteBack => new WriteBackProcessor(),
                ProcessingScenario.GenPhase => new GenPhaseProcessor(),
                ProcessingScenario.TemplatePreserve => new TemplatePreservingProcessor(),
                _ => throw new ArgumentException($"Unknown processing scenario: {scenario}")
            };
        }

        /// <summary>
        /// Creates a <see cref="RunFromStandardProcessor"/> instance.
        /// Use this when you need the concrete type instead of the <see cref="IVariableProcessor"/> interface.
        /// </summary>
        /// <returns>A new RunFromStandardProcessor instance.</returns>
        public static RunFromStandardProcessor CreateRunFromStandard() => new RunFromStandardProcessor();

        /// <summary>
        /// Creates a <see cref="LockModeProcessor"/> instance.
        /// Use this when you need the concrete type instead of the <see cref="IVariableProcessor"/> interface.
        /// </summary>
        /// <returns>A new LockModeProcessor instance.</returns>
        public static LockModeProcessor CreateLockMode() => new LockModeProcessor();

        /// <summary>
        /// Creates an <see cref="IStepForwardProcessor"/> for step-level forward processing.
        /// Use this for RunFromStart scenarios that need <see cref="IStepForwardProcessor.ProcessSteps"/>.
        /// </summary>
        /// <returns>An IStepForwardProcessor instance (RunFromStartProcessor).</returns>
        public static IStepForwardProcessor CreateStepForward() => new RunFromStartProcessor();

        /// <summary>
        /// Creates an <see cref="IStepReverseProcessor"/> for step-level reverse processing (write-back).
        /// Use this for WriteBack scenarios that need <see cref="IStepReverseProcessor.ProcessStepsForWriteBack"/>.
        /// </summary>
        /// <returns>An IStepReverseProcessor instance (WriteBackProcessor).</returns>
        public static IStepReverseProcessor CreateStepReverse() => new WriteBackProcessor();

        /// <summary>
        /// Creates an <see cref="IScriptReverseProcessor"/> for script-level reverse processing (GenPhase).
        /// Use this for GenPhase scenarios that need <see cref="IScriptReverseProcessor.GenerateGenPhaseTestScript"/>.
        /// </summary>
        /// <returns>An IScriptReverseProcessor instance (GenPhaseProcessor).</returns>
        public static IScriptReverseProcessor CreateScriptReverse() => new GenPhaseProcessor();
    }
}
