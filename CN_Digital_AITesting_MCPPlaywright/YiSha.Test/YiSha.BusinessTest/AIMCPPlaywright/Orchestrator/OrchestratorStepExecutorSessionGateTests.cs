using FluentAssertions;
using NUnit.Framework;
using System;
using System.IO;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: single-owner-session-lifecycle/spec.md Change 6 — Remove Session Gate
    /// Self-Healing.
    ///
    /// Session missing during step execution is a hard fail (NOT auto-rebuilt).
    /// The root cause must be visible (Phase2 didn't create session OR session was
    /// released mid-run), not masked by self-healing.
    ///
    /// Test strategy (source-contract pattern, consistent with
    /// GhostCleanupSessionReleaseTests.cs):
    ///   - Read OrchestratorStepExecutor.cs source and assert that the old
    ///     self-healing artifacts (EnsureSessionAsync call, _sessionRebuildCountByRunGuid,
    ///     TryIncrementRebuildCount / GetRebuildCount / ClearRebuildCount /
    ///     ClearSessionGateState, _sessionGateLoginConfig) are NOT present.
    ///   - Assert the new behavior is present: GetSessionStatusAsync is still called
    ///     (diagnostics), and a missing session fails the step with
    ///     RootCauseCode="SESSION_MISSING".
    ///   - Extract the Session Gate block from the source and assert its structure
    ///     (no rebuild path, hard-fail path present).
    /// </summary>
    [TestFixture]
    public class OrchestratorStepExecutorSessionGateTests
    {
        #region ── Change 6: self-healing artifacts removed ──

        /// <summary>
        /// EnsureSessionAsync must NOT be called in OrchestratorStepExecutor.cs.
        /// The auto-rebuild path was removed; session missing is now a hard fail.
        /// </summary>
        [Test]
        public void EnsureSessionAsync_Is_Not_Called_In_StepExecutor()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("EnsureSessionAsync",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "EnsureSessionAsync (the auto-rebuild method) must NOT be called. " +
                "Session missing is a hard fail, not a self-healing event.");
        }

        /// <summary>
        /// _sessionRebuildCountByRunGuid field must be removed.
        /// The per-runGuid rebuild quota tracking is no longer needed.
        /// </summary>
        [Test]
        public void SessionRebuildCountByRunGuid_Field_Removed()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("_sessionRebuildCountByRunGuid",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "_sessionRebuildCountByRunGuid field must be removed. " +
                "Rebuild quota tracking is unnecessary after self-healing removal.");
        }

        /// <summary>
        /// _sessionGateLoginConfig field must be removed.
        /// This field was only used to pass credentials to EnsureSessionAsync.
        /// </summary>
        [Test]
        public void SessionGateLoginConfig_Field_Removed()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("_sessionGateLoginConfig",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "_sessionGateLoginConfig field must be removed. " +
                "It was only used by the EnsureSessionAsync rebuild path.");
        }

        /// <summary>
        /// _sessionGateDebugMode field must be removed.
        /// This field was only used to pass debug mode to EnsureSessionAsync.
        /// </summary>
        [Test]
        public void SessionGateDebugMode_Field_Removed()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("_sessionGateDebugMode",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "_sessionGateDebugMode field must be removed. " +
                "It was only used by the EnsureSessionAsync rebuild path.");
        }

        /// <summary>
        /// TryIncrementRebuildCount method must be removed.
        /// </summary>
        [Test]
        public void TryIncrementRebuildCount_Method_Removed()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("TryIncrementRebuildCount",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "TryIncrementRebuildCount must be removed (rebuild quota no longer needed).");
        }

        /// <summary>
        /// GetRebuildCount method must be removed.
        /// </summary>
        [Test]
        public void GetRebuildCount_Method_Removed()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("GetRebuildCount",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "GetRebuildCount must be removed (rebuild quota no longer needed).");
        }

        /// <summary>
        /// ClearRebuildCount method must be removed.
        /// </summary>
        [Test]
        public void ClearRebuildCount_Method_Removed()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("ClearRebuildCount",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "ClearRebuildCount must be removed (rebuild quota no longer needed).");
        }

        /// <summary>
        /// ClearSessionGateState method must be removed.
        /// It only delegated to ClearRebuildCount which is now gone.
        /// </summary>
        [Test]
        public void ClearSessionGateState_Method_Removed()
        {
            string source = ReadStepExecutorSource();

            source.Should().NotContain("ClearSessionGateState",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "ClearSessionGateState must be removed. " +
                "It only cleared the rebuild counter which no longer exists.");
        }

        #endregion

        #region ── Change 6: new hard-fail behavior present ──

        /// <summary>
        /// GetSessionStatusAsync must still be called (kept for diagnostics and
        /// Phase2 post-login verification). The check is now read-only — it does
        /// NOT rebuild, only detects missing session.
        /// </summary>
        [Test]
        public void GetSessionStatusAsync_Is_Still_Called()
        {
            string source = ReadStepExecutorSource();

            source.Should().Contain("GetSessionStatusAsync",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "GetSessionStatusAsync is retained for diagnostics. " +
                "Only the rebuild path (EnsureSessionAsync) was removed.");
        }

        /// <summary>
        /// The Session Gate block must fail the step with RootCauseCode="SESSION_MISSING"
        /// when session is missing. This is the new hard-fail behavior replacing
        /// auto-rebuild.
        /// </summary>
        [Test]
        public void SessionGate_Block_Fails_With_SESSION_MISSING()
        {
            string source = ReadStepExecutorSource();
            string gateBlock = ExtractSessionGateBlock(source);

            gateBlock.Should().Contain("RootCauseCode = \"SESSION_MISSING\"",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "Missing session must fail the step with RootCauseCode=SESSION_MISSING " +
                "so the root cause is visible instead of masked by self-healing.");

            gateBlock.Should().Contain("Status = \"failed\"",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "Missing session must result in Status=failed (hard fail).");
        }

        /// <summary>
        /// The Session Gate block must NOT contain any rebuild path.
        /// No EnsureSessionAsync call, no TryIncrementRebuildCount, no quota logic.
        /// </summary>
        [Test]
        public void SessionGate_Block_Has_No_Rebuild_Path()
        {
            string source = ReadStepExecutorSource();
            string gateBlock = ExtractSessionGateBlock(source);

            gateBlock.Should().NotContain("EnsureSessionAsync",
                "Session Gate block must not call EnsureSessionAsync (rebuild removed).");
            gateBlock.Should().NotContain("TryIncrementRebuildCount",
                "Session Gate block must not use TryIncrementRebuildCount (quota removed).");
            gateBlock.Should().NotContain("GetRebuildCount",
                "Session Gate block must not use GetRebuildCount (quota removed).");
            gateBlock.Should().NotContain("_sessionGateLoginConfig",
                "Session Gate block must not reference _sessionGateLoginConfig (field removed).");
        }

        /// <summary>
        /// The Session Gate block must log "session missing — failing step (no auto-rebuild)"
        /// so the failure is traceable in logs.
        /// </summary>
        [Test]
        public void SessionGate_Block_Logs_No_Auto_Rebuild()
        {
            string source = ReadStepExecutorSource();
            string gateBlock = ExtractSessionGateBlock(source);

            gateBlock.Should().Contain("no auto-rebuild",
                "Session Gate log must mention 'no auto-rebuild' for traceability, " +
                "indicating the self-healing path was intentionally removed.");
        }

        #endregion

        #region ── Helpers: resolve source file path and extract gate block ──

        private static string ReadStepExecutorSource()
        {
            string sourcePath = ResolveStepExecutorPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"OrchestratorStepExecutor.cs not found at {sourcePath}");
            return File.ReadAllText(sourcePath);
        }

        private static string ResolveStepExecutorPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "OrchestratorStepExecutor.cs");
        }

        /// <summary>
        /// Extract the Session Gate block from the source. The block is delimited
        /// by the spec comment "single-owner-session-lifecycle/spec.md Change 6".
        /// Uses brace matching to find the end of the try/catch block.
        /// </summary>
        private static string ExtractSessionGateBlock(string source)
        {
            int specIdx = source.IndexOf(
                "single-owner-session-lifecycle/spec.md Change 6",
                StringComparison.Ordinal);
            specIdx.Should().BeGreaterThan(-1,
                "Session Gate block must reference the spec (Change 6) in its comment.");

            int tryIdx = source.IndexOf("try", specIdx, StringComparison.Ordinal);
            tryIdx.Should().BeGreaterThan(-1,
                "Session Gate block must have a try statement after the spec comment.");

            int braceStart = source.IndexOf('{', tryIdx);
            braceStart.Should().BeGreaterThan(-1,
                "Session Gate try block must have a body.");

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            return source.Substring(specIdx, i - specIdx);
        }

        #endregion
    }
}
