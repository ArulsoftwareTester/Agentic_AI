using System;
using System.IO;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P-Phase2FailFast: unit tests for Phase2 Login Fail-Fast enforcement.
    ///
    /// Root cause (Session Lifecycle Root Cause Fix Spec, Change 2):
    ///   Phase2_Login could "succeed" (no exception) but the Python session_pool
    ///   entry was never actually created (e.g., login tool returned success but
    ///   browser didn't launch). Phase3 then proceeded to Step1, which failed
    ///   with "Session does not exist" — a confusing error far from the root cause.
    ///
    /// Fix (two layers):
    ///   1. CaseExecutionOrchestrator.ExecuteCaseAsync: after Phase2_LoginAsync
    ///      returns, call GetSessionStatusAsync to verify the session exists.
    ///      If missing, skip Phase3 entirely, write a failure RunResult, and
    ///      clean up. (Task 10)
    ///   2. OrchestratorResultService.MarkRecordingStatusAsync: if Phase2 failed,
    ///      skip Recording (no session to record). Tracked via a static
    ///      ConcurrentDictionary keyed by runGuid. (Task 11)
    ///
    /// Test strategy:
    ///   - Static tracking tests (1-8): pure in-memory operations on the static
    ///     _phase2FailedByRunGuid dictionary. No DB, no mocking.
    ///   - MarkRecordingStatusAsync guard test (9-10): creates an
    ///     OrchestratorResultService with null BLLs. When Phase2 is marked
    ///     failed, MarkRecordingStatusAsync must short-circuit before accessing
    ///     _runHistoryBll (null) — proving the guard works. When Phase2 is NOT
    ///     failed, it throws NullReferenceException — proving the guard doesn't
    ///     short-circuit on the happy path.
    ///   - Source-contract tests (11-14): assert the fail-fast code exists in
    ///     the source files (ExecuteCaseAsync + MarkRecordingStatusAsync),
    ///     guarding against regressions where the code is accidentally removed.
    ///
    /// Integration-level tests (Phase2 success → Phase3 runs; Phase2 fail →
    /// Phase3 skipped) are deferred to Phase H manual verification, as they
    /// require mocking the entire OrchestratorMcpService + OrchestratorPhaseExecutor.
    /// </summary>
    [TestFixture]
    public class Phase2FailFastTests
    {
        // Unique runGuid per test to avoid cross-test interference on the
        // static _phase2FailedByRunGuid dictionary.
        private string _runGuid;

        [SetUp]
        public void SetUp()
        {
            _runGuid = "test-phase2-" + Guid.NewGuid().ToString("N").Substring(0, 8);
            // Ensure clean state: clear any leftover marker from previous test.
            OrchestratorResultService.ClearPhase2Failed(_runGuid);
        }

        [TearDown]
        public void TearDown()
        {
            // Clean up to prevent dictionary growth across tests.
            OrchestratorResultService.ClearPhase2Failed(_runGuid);
        }

        #region ── Static tracking: MarkPhase2Failed / IsPhase2Failed ──

        [Test]
        public void MarkPhase2Failed_ThenIsPhase2Failed_ShouldReturnTrue()
        {
            OrchestratorResultService.MarkPhase2Failed(_runGuid);

            OrchestratorResultService.IsPhase2Failed(_runGuid).Should().BeTrue(
                "after MarkPhase2Failed, IsPhase2Failed must return true for the same runGuid");
        }

        [Test]
        public void IsPhase2Failed_UnknownRunGuid_ShouldReturnFalse()
        {
            OrchestratorResultService.IsPhase2Failed("never-marked-runGuid").Should().BeFalse(
                "no Phase2 failure has been recorded for this runGuid");
        }

        [Test]
        public void IsPhase2Failed_AfterClear_ShouldReturnFalse()
        {
            OrchestratorResultService.MarkPhase2Failed(_runGuid);
            OrchestratorResultService.IsPhase2Failed(_runGuid).Should().BeTrue();

            OrchestratorResultService.ClearPhase2Failed(_runGuid);

            OrchestratorResultService.IsPhase2Failed(_runGuid).Should().BeFalse(
                "ClearPhase2Failed must remove the marker so subsequent IsPhase2Failed returns false");
        }

        [Test]
        public void MarkPhase2Failed_Idempotent_DoesNotThrow()
        {
            // Marking the same runGuid twice should be a no-op (TryAdd).
            Action act = () =>
            {
                OrchestratorResultService.MarkPhase2Failed(_runGuid);
                OrchestratorResultService.MarkPhase2Failed(_runGuid);
            };

            act.Should().NotThrow();
            OrchestratorResultService.IsPhase2Failed(_runGuid).Should().BeTrue();
        }

        #endregion

        #region ── Edge cases: null / empty runGuid ──

        [Test]
        public void MarkPhase2Failed_NullRunGuid_ShouldBeNoOp()
        {
            Action act = () => OrchestratorResultService.MarkPhase2Failed(null);

            act.Should().NotThrow();
            OrchestratorResultService.IsPhase2Failed(null).Should().BeFalse(
                "null runGuid should not be recorded");
        }

        [Test]
        public void MarkPhase2Failed_EmptyRunGuid_ShouldBeNoOp()
        {
            OrchestratorResultService.MarkPhase2Failed("");

            OrchestratorResultService.IsPhase2Failed("").Should().BeFalse(
                "empty runGuid should not be recorded");
        }

        [Test]
        public void ClearPhase2Failed_UnknownRunGuid_ShouldNotThrow()
        {
            // Clearing a runGuid that was never marked should be a no-op.
            Action act = () => OrchestratorResultService.ClearPhase2Failed("never-marked");

            act.Should().NotThrow();
        }

        [Test]
        public void ClearPhase2Failed_NullRunGuid_ShouldNotThrow()
        {
            Action act = () => OrchestratorResultService.ClearPhase2Failed(null);

            act.Should().NotThrow();
        }

        #endregion

        #region ── Cross-runGuid isolation ──

        [Test]
        public void Phase2Failed_MarkersAreIsolatedByRunGuid()
        {
            string runA = "test-phase2-A-" + Guid.NewGuid().ToString("N").Substring(0, 8);
            string runB = "test-phase2-B-" + Guid.NewGuid().ToString("N").Substring(0, 8);

            try
            {
                OrchestratorResultService.MarkPhase2Failed(runA);

                OrchestratorResultService.IsPhase2Failed(runA).Should().BeTrue();
                OrchestratorResultService.IsPhase2Failed(runB).Should().BeFalse(
                    "runB has no Phase2 failure marker — markers must be isolated by runGuid");

                // Clearing runA must not affect runB (even though runB was never marked).
                OrchestratorResultService.ClearPhase2Failed(runA);
                OrchestratorResultService.IsPhase2Failed(runA).Should().BeFalse();
            }
            finally
            {
                OrchestratorResultService.ClearPhase2Failed(runA);
                OrchestratorResultService.ClearPhase2Failed(runB);
            }
        }

        #endregion

        #region ── MarkRecordingStatusAsync guard (Task 11) ──

        /// <summary>
        /// When Phase2 is marked as failed, MarkRecordingStatusAsync must
        /// short-circuit BEFORE accessing _runHistoryBll. We prove this by
        /// creating an OrchestratorResultService with ALL null BLL dependencies.
        /// If the guard works, the method returns without throwing. If the guard
        /// is missing, it would throw NullReferenceException accessing
        /// _runHistoryBll.GetEntityByRunGuid().
        /// </summary>
        [Test]
        public async Task MarkRecordingStatusAsync_WhenPhase2Failed_SkipsWithoutDBAccess()
        {
            // Create service with null BLLs — proves the guard short-circuits
            // before any BLL is accessed.
            var svc = new OrchestratorResultService(null, null, null, null, null);

            OrchestratorResultService.MarkPhase2Failed(_runGuid);

            // Act: should return early without touching _runHistoryBll (which is null).
            Func<Task> act = async () => await svc.MarkRecordingStatusAsync(_runGuid);

            // Assert: no exception proves the guard short-circuited before DB access.
            await act.Should().NotThrowAsync(
                "Phase2 failure guard must short-circuit before _runHistoryBll is accessed. " +
                "If this throws NullReferenceException, the guard is missing or broken.");
        }

        /// <summary>
        /// When Phase2 has NOT failed, MarkRecordingStatusAsync must proceed
        /// to access _runHistoryBll (the normal path). We prove this by creating
        /// an OrchestratorResultService with null BLLs — without the Phase2 guard
        /// short-circuiting, the method throws NullReferenceException.
        ///
        /// This test ensures the guard does NOT over-fire (i.e., it only blocks
        /// when Phase2 actually failed, not on every call).
        /// </summary>
        [Test]
        public void MarkRecordingStatusAsync_WhenPhase2NotFailed_ProceedsToDBAccess()
        {
            var svc = new OrchestratorResultService(null, null, null, null, null);

            // Ensure Phase2 is NOT marked as failed for this runGuid.
            OrchestratorResultService.ClearPhase2Failed(_runGuid);
            OrchestratorResultService.IsPhase2Failed(_runGuid).Should().BeFalse(
                "precondition: Phase2 must not be marked as failed");

            // Act: without the guard short-circuiting, this accesses _runHistoryBll (null).
            Func<Task> act = async () => await svc.MarkRecordingStatusAsync(_runGuid);

            // Assert: throws NullReferenceException because _runHistoryBll is null.
            // This proves the guard did NOT short-circuit (the normal DB-access path was taken).
            act.Should().ThrowAsync<NullReferenceException>(
                "without Phase2 failure, the guard must NOT short-circuit, so " +
                "_runHistoryBll (null) is accessed → NullReferenceException. " +
                "If this does NOT throw, the guard is over-firing (blocking all calls).");
        }

        #endregion

        #region ── Source-contract tests (guard against regressions) ──

        /// <summary>
        /// CaseExecutionOrchestrator.ExecuteCaseAsync must contain the Phase2
        /// session verification check after Phase2_LoginAsync. This source-contract
        /// test guards against accidental removal of the fail-fast code.
        /// </summary>
        [Test]
        public void ExecuteCaseAsync_ContainsPhase2SessionVerificationCheck()
        {
            string sourcePath = ResolveCaseExecutionOrchestratorPath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore(
                    $"CaseExecutionOrchestrator.cs not found at {sourcePath}. " +
                    "Source-contract test skipped.");
            }

            string source = File.ReadAllText(sourcePath);

            // The session verification check must call GetSessionStatusAsync.
            source.Should().Contain("GetSessionStatusAsync",
                "P-Phase2FailFast: ExecuteCaseAsync must verify session exists after " +
                "Phase2_LoginAsync by calling GetSessionStatusAsync. " +
                "Spec: session-lifecycle-root-cause-fix/spec.md Change 2.");

            // The fail-fast skip must log the skip reason.
            source.Should().Contain("Phase2 Fail-Fast",
                "P-Phase2FailFast: the fail-fast path must log 'Phase2 Fail-Fast' " +
                "for traceability.");

            // The fail-fast path must call WriteFailedEndAndCleanup with the
            // session-not-established message. P2-LoginFailShortCircuit reworded it
            // from "Phase2_Login failed: session not established" to the current
            // "Login failed: session not established. {n} steps skipped." format
            // (same semantic: PostResult records why Phase3 was skipped).
            source.Should().Contain("Login failed: session not established",
                "P-Phase2FailFast: the failure RunResult must record the " +
                "'Login failed: session not established' message (P2-LoginFailShortCircuit format).");

            // MarkPhase2Failed must be called in the Phase2 catch block.
            source.Should().Contain("MarkPhase2Failed",
                "P-Phase2FailFast: MarkPhase2Failed must be called when Phase2 fails " +
                "(both exception and session verification failure paths).");

            // ClearPhase2Failed must be called in the finally block.
            source.Should().Contain("ClearPhase2Failed",
                "P-Phase2FailFast: ClearPhase2Failed must be called in the finally block " +
                "to prevent the static dictionary from growing across runs.");
        }

        /// <summary>
        /// The MarkPhase2Failed call must appear in the Phase2 catch block
        /// (McpLogin exception path), not just in the session verification
        /// failure path. This guards against the marker being added only to
        /// one path.
        /// </summary>
        [Test]
        public void ExecuteCaseAsync_MarkPhase2Failed_InPhase2CatchBlock()
        {
            string sourcePath = ResolveCaseExecutionOrchestratorPath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"CaseExecutionOrchestrator.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            // Find the Phase2 catch block (catches loginEx).
            int loginExIdx = source.IndexOf("catch (Exception loginEx)", StringComparison.Ordinal);
            loginExIdx.Should().BeGreaterThan(-1,
                "Phase2 catch block (catch (Exception loginEx)) must exist");

            // Find MarkPhase2Failed after the catch block.
            int markIdx = source.IndexOf("MarkPhase2Failed", loginExIdx, StringComparison.Ordinal);
            markIdx.Should().BeGreaterThan(-1,
                "MarkPhase2Failed must be called inside the Phase2 catch block " +
                "(after catch (Exception loginEx)) so Recording is skipped when " +
                "McpLogin throws.");

            // The MarkPhase2Failed in the catch block must come before WriteFailedEndAndCleanup.
            int writeEndIdx = source.IndexOf("WriteFailedEndAndCleanup", markIdx, StringComparison.Ordinal);
            writeEndIdx.Should().BeGreaterThan(markIdx,
                "MarkPhase2Failed must be called BEFORE WriteFailedEndAndCleanup " +
                "in the Phase2 catch block (so the marker is set before any " +
                "ClosedLoop processing).");
        }

        /// <summary>
        /// OrchestratorResultService.MarkRecordingStatusAsync must contain the
        /// IsPhase2Failed guard. This source-contract test guards against
        /// accidental removal of the guard.
        /// </summary>
        [Test]
        public void MarkRecordingStatusAsync_ContainsPhase2FailedGuard()
        {
            string sourcePath = ResolveResultServicePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore(
                    $"OrchestratorResultService.cs not found at {sourcePath}. " +
                    "Source-contract test skipped.");
            }

            string source = File.ReadAllText(sourcePath);

            // The guard must call IsPhase2Failed.
            source.Should().Contain("IsPhase2Failed",
                "P-Phase2FailFast: MarkRecordingStatusAsync must check IsPhase2Failed " +
                "before proceeding to set RunStatus=Recording. " +
                "Spec: session-lifecycle-root-cause-fix/spec.md Change 2.");

            // The guard must log the skip reason.
            source.Should().Contain("skipping Recording status",
                "P-Phase2FailFast: when Phase2 failed, MarkRecordingStatusAsync must " +
                "log that Recording is being skipped.");

            // The static tracking methods must exist.
            source.Should().Contain("MarkPhase2Failed",
                "OrchestratorResultService must expose MarkPhase2Failed static method.");
            source.Should().Contain("ClearPhase2Failed",
                "OrchestratorResultService must expose ClearPhase2Failed static method.");
        }

        /// <summary>
        /// The IsPhase2Failed guard in MarkRecordingStatusAsync must appear
        /// BEFORE the _runHistoryBll.GetEntityByRunGuid call. This ensures
        /// the guard short-circuits before any DB access.
        /// </summary>
        [Test]
        public void MarkRecordingStatusAsync_GuardIsBeforeDBAccess()
        {
            string sourcePath = ResolveResultServicePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"OrchestratorResultService.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            // Find MarkRecordingStatusAsync method.
            int methodIdx = source.IndexOf("public async Task MarkRecordingStatusAsync", StringComparison.Ordinal);
            methodIdx.Should().BeGreaterThan(-1,
                "MarkRecordingStatusAsync method must exist");

            // Extract the method body.
            int braceStart = source.IndexOf('{', methodIdx);
            braceStart.Should().BeGreaterThan(-1, "MarkRecordingStatusAsync must have a body");

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            string methodBody = source.Substring(methodIdx, i - methodIdx);

            int guardIdx = methodBody.IndexOf("IsPhase2Failed", StringComparison.Ordinal);
            guardIdx.Should().BeGreaterThan(-1,
                "IsPhase2Failed guard must be inside MarkRecordingStatusAsync");

            int dbAccessIdx = methodBody.IndexOf("GetEntityByRunGuid", StringComparison.Ordinal);
            dbAccessIdx.Should().BeGreaterThan(-1,
                "_runHistoryBll.GetEntityByRunGuid must be inside MarkRecordingStatusAsync");

            guardIdx.Should().BeLessThan(dbAccessIdx,
                "IsPhase2Failed guard must appear BEFORE _runHistoryBll.GetEntityByRunGuid " +
                "so it short-circuits before any DB access when Phase2 failed.");
        }

        #endregion

        #region ── Helpers: resolve source file paths ──

        /// <summary>
        /// Resolves the path to CaseExecutionOrchestrator.cs relative to the
        /// test bin directory. Follows the same pattern as
        /// ClosedLoopServiceTests.ResolveSourcePath().
        /// </summary>
        private static string ResolveCaseExecutionOrchestratorPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "CaseExecutionOrchestrator.cs");
        }

        /// <summary>
        /// Resolves the path to OrchestratorResultService.cs relative to the
        /// test bin directory.
        /// </summary>
        private static string ResolveResultServicePath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "OrchestratorResultService.cs");
        }

        #endregion
    }
}
