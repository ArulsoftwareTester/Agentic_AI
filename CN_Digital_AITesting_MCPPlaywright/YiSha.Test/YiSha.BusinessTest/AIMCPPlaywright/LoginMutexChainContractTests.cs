using System.IO;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-MutexChainStall (2026-09-22): regression contract tests for the
    /// LoginMutex deferred-case stall root causes.
    ///
    /// Evidence (suite "Test For Spring13" batch, RunBatchGuid 1fa546cf): 15
    /// cases were enqueued as Deferred(LoginMutex) by the SUITE-level override
    /// (Suite.EnableLoginMutex=true, global LoginMutex.Enabled=false) but none
    /// was ever released:
    ///   1. TestCaseLoginMutexChain had 0 rows EVER — PersistLoginMutexChainsAsync
    ///      pre-called chain.Create() (assigning the snowflake Id), so
    ///      TestCaseLoginMutexChainService.SaveForm branched on Id>0 into the
    ///      UPDATE path, silently updating non-existent rows (0 rows affected).
    ///   2. The release event (PostTestCaseToAIAgentJob) and the safety-net job
    ///      (ForceReleaseStaleLoginMutexJob) were gated on the GLOBAL flag while
    ///      enqueue honors the suite override → with global=false + suite=true
    ///      no release path existed at all.
    ///   3. The MutexGroup DebugInfo message evaluated group.Cases[i-1] inside
    ///      Task.Run — a for-loop variable is shared across iterations, so every
    ///      node logged the LAST case as predecessor (the last logged ITSELF),
    ///      corrupting diagnostic evidence.
    ///
    /// These tests use source-code static assertions (same pattern as
    /// EnqueueServiceRunningGuardTests) because TestCaseEnqueueService depends
    /// on the DB via BaseRepository and is hard to exercise without full DI +
    /// a live SQL Server.
    /// </summary>
    [TestFixture]
    public class LoginMutexChainContractTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string EnqueueServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseEnqueueService.cs");

        private static string AutoJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "PostTestCaseToAIAgentJob.cs");

        private static string ForceReleaseJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "ForceReleaseStaleLoginMutexJob.cs");

        // ============================================================
        // Test 1: chain entities must reach SaveForm with Id=0 so the
        //   Create+Insert branch runs (never pre-assign the snowflake Id).
        // ============================================================
        [Test]
        public void ChainPersist_MustNotPreAssignId_BeforeSaveChainAsync()
        {
            File.Exists(EnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(EnqueueServicePath);

            // The persist loop must NOT call chain.Create() before handing the
            // entities to SaveChainAsync — SaveForm inserts only when Id <= 0.
            source.Should().NotContain("await chain.Create();",
                "pre-assigning the Id routes SaveForm into the UPDATE branch, " +
                "which silently updates non-existent rows (chain table stays empty)");

            source.Should().Contain("P-Fix-MutexChainSilentUpdate",
                "the fix must be documented at the call site to prevent regression");
        }

        // ============================================================
        // Test 2: the release event must be UNCONDITIONAL — enqueue defers
        //   per suite override, so release must not depend on the global flag.
        // ============================================================
        [Test]
        public void ReleaseEvent_MustNotGate_OnGlobalLoginMutexEnabled()
        {
            File.Exists(AutoJobPath).Should().BeTrue();
            var source = File.ReadAllText(AutoJobPath);

            source.Should().NotContain("LoginMutex?.Enabled",
                "PostTestCaseToAIAgentJob must not gate OnCaseCompletedAsync on the " +
                "GLOBAL flag — enqueue defers per SUITE override, so gating release " +
                "on global=false strands Deferred(LoginMutex) cases forever");

            // The unconditional release call must exist on the normal path.
            source.Should().Contain("await _loginMutexTriggerService.OnCaseCompletedAsync(",
                "release event must call LoginMutexTriggerService.OnCaseCompletedAsync");

            source.Should().Contain("P-Fix-MutexGateAsymmetry",
                "the gate removal must be documented to prevent regression");
        }

        // ============================================================
        // Test 3: the safety-net job must run regardless of the global flag.
        // ============================================================
        [Test]
        public void ForceReleaseJob_MustNotGate_OnGlobalLoginMutexEnabled()
        {
            File.Exists(ForceReleaseJobPath).Should().BeTrue();
            var source = File.ReadAllText(ForceReleaseJobPath);

            source.Should().NotContain("LoginMutex?.Enabled",
                "ForceReleaseStaleLoginMutexJob must not gate on the GLOBAL flag — " +
                "Deferred(LoginMutex) rows can exist via suite override while the " +
                "global flag is false, and the safety net is their last resort");

            // HasPendingWork must always report pending work (cheap early-return
            // in ForceReleaseStaleAsync keeps the no-row cost at one query).
            source.Should().Contain("return Task.FromResult(true);",
                "HasPendingWork must always allow the job to run its cheap check");
        }

        // ============================================================
        // Test 4: the MutexGroup DebugInfo message must use a captured local
        //   predecessor Id, never group.Cases[i-1] inside the Task.Run lambda.
        // ============================================================
        [Test]
        public void MutexGroupDebugInfo_MustUseCapturedPredecessorLocal()
        {
            File.Exists(EnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(EnqueueServicePath);

            // The buggy pattern evaluated group.Cases[i-1] at lambda-execution
            // time (for-loop variable shared across iterations → always the
            // last case, self for the last node).
            source.Should().NotContain("group.Cases[i-1].TestCaseId",
                "evaluating group.Cases[i-1] inside Task.Run captures the shared " +
                "for-loop variable i — by execution time i == Cases.Count, logging " +
                "the wrong predecessor (self for the last node)");

            source.Should().Contain("var predecessorTestCaseId = isFirst ? 0 : group.Cases[i - 1].TestCaseId;",
                "the predecessor Id must be captured into a local BEFORE Task.Run");

            source.Should().Contain("P-Fix-MutexClosureCapture",
                "the closure fix must be documented to prevent regression");
        }
    }
}
