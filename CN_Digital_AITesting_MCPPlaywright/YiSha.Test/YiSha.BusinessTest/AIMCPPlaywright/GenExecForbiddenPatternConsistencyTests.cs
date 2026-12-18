using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-GenExecConsistency (2026-09-01): the B4 forbidden script patterns must
    /// have a SINGLE source (OrchestratorConstants.ForbiddenScriptPatterns) consumed
    /// by BOTH the execution gate and the script-generation prompts.
    ///
    /// Root cause (batch run 2026-09-01 05:46): 6/10 failures were
    /// "Script blocked by B4 static security check (pattern=os.remove...)" — the LLM
    /// generated scripts that its own execution side rejected, because the forbidden
    /// list lived only on the execution side and no generation prompt mentioned it.
    /// Same bug class as the helper-injection fingerprint split: the generation side
    /// was unaware of execution-side constraints.
    ///
    /// Contract:
    ///   1. OrchestratorConstants.ForbiddenScriptPatterns exists and is non-empty.
    ///   2. OrchestratorStepExecutor's gate references the shared constant
    ///      (no second copy of the list).
    ///   3. OrchestratorPromptProvider appends a section derived from the SAME
    ///      constant to both script-generation system prompts (02 and 04).
    /// </summary>
    [TestFixture]
    public class GenExecForbiddenPatternConsistencyTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string ConstantsPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorConstants.cs");

        private static string StepExecutorPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorStepExecutor.cs");

        private static string PromptProviderPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorPromptProvider.cs");

        [Test]
        public void Single_Source_Constant_Must_Exist_And_Contain_Known_Patterns()
        {
            File.Exists(ConstantsPath).Should().BeTrue();
            var source = File.ReadAllText(ConstantsPath);

            source.Should().Contain("ForbiddenScriptPatterns",
                "the single-source constant must live in OrchestratorConstants");
            // The pattern that caused 6/10 failures must be in the list
            source.Should().Contain("\"os.remove\"",
                "os.remove must stay forbidden — it caused the 2026-09-01 batch failures");
            source.Should().Contain("\"os.system\"");
            source.Should().Contain("\"subprocess.run\"");
        }

        [Test]
        public void StepExecutor_Gate_Must_Reference_The_Shared_Constant()
        {
            File.Exists(StepExecutorPath).Should().BeTrue();
            var source = File.ReadAllText(StepExecutorPath);

            source.Should().Contain("OrchestratorConstants.ForbiddenScriptPatterns",
                "OrchestratorStepExecutor must consume the shared constant, not a private copy");

            // No second copy of the literal list may exist in the executor
            source.Should().NotContain("\"import subprocess\",\r\n            \"__import__\"",
                "a duplicated literal list in the executor would reintroduce the two-sources " +
                "divergence risk (list edited in one place but not the other)");
        }

        [Test]
        public void Generation_Prompts_Must_Inject_The_Forbidden_Pattern_Section()
        {
            File.Exists(PromptProviderPath).Should().BeTrue();
            var source = File.ReadAllText(PromptProviderPath);

            // Both script-generation prompts (02 generate + 04 verification) must
            // append the section derived from the shared constant
            source.Should().Contain("LoadPrompt(\"02-GeneratePlaywrightScript-System.txt\") + ForbiddenPatternsSection",
                "the generate-script system prompt must append the forbidden-patterns section");
            source.Should().Contain("LoadPrompt(\"04-Verification-System.txt\") + ForbiddenPatternsSection",
                "the verification system prompt must append the forbidden-patterns section");
            source.Should().Contain("OrchestratorConstants.ForbiddenScriptPatterns",
                "the injected section must be derived from the SAME constant the runtime " +
                "gate enforces — one list, two consumers");
        }

        [Test]
        public void Prompt_Section_Must_Tell_The_LLM_The_Exact_Blocked_Patterns()
        {
            var source = File.ReadAllText(PromptProviderPath);

            source.Should().Contain("BuildForbiddenPatternsSection",
                "the section must be built dynamically from the constant, not hardcoded " +
                "as a second literal list inside the prompt text");
            source.Should().Contain("B4 static security check",
                "the prompt must tell the LLM the exact runtime error it would cause, " +
                "so the model can correlate the constraint with the blocker");
        }
    }
}
