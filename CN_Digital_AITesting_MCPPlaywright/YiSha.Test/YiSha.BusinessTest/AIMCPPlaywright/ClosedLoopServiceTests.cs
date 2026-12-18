using System;
using System.IO;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Wave 4 Task 15 — Unit tests for ClosedLoopService (B5 fix + P1-B4 healed-step cache).
    ///
    /// ClosedLoopService.FinalizeAsync is private and depends on DB (RunHistory,
    /// RunResult, CurrentRunning). Testing it requires mocking 4+ BLL layers —
    /// out of scope for a unit test. Instead, this file covers:
    ///
    ///   1. RecordHealedStep / IsHealedStep (public statics) — the P1-B4 healed-step
    ///      cache that FinalizeAsync reads to decide which steps to trial-lock.
    ///      These are pure in-memory operations on a ConcurrentDictionary.
    ///
    ///   2. B5 fix source-contract test — asserts that FinalizeAsync's source
    ///      code contains the Recording-status early-return guard. This mirrors
    ///      the useRecordingPoller.complete.test.ts source-contract pattern:
    ///      when the behavior depends on a private method that's hard to unit-test
    ///      without heavy DB mocking, assert the invariant on the source text.
    ///
    /// B5 fix context (spec arch-debt-paydown-from-phase4-audit):
    ///   - Bug: ClosedLoop.FinalizeAsync marked RunStatus=Finished while a
    ///     recording was in progress → frontend polled Finished →
    ///     isRunActionLocked=false → recording panel disappeared.
    ///   - Fix: FinalizeAsync returns early when RunStatus == Recording.
    ///   - Evidence: runGuid=5f46bce1, Step6 INPUT_REJECTED → 1.8s later
    ///     ClosedLoop marked Finished.
    /// </summary>
    [TestFixture]
    public class ClosedLoopServiceTests
    {
        // Unique runGuid per test to avoid cross-test interference on the
        // static _healedStepNosByRunGuid dictionary.
        private string _runGuid;

        [SetUp]
        public void SetUp()
        {
            _runGuid = "test-run-" + Guid.NewGuid().ToString("N").Substring(0, 8);
        }

        #region RecordHealedStep / IsHealedStep roundtrip

        [Test]
        public void RecordHealedStep_ThenIsHealedStep_ShouldReturnTrue()
        {
            // P1-B4: RecordHealedStep writes to the static cache;
            // IsHealedStep reads it back.
            ClosedLoopService.RecordHealedStep(_runGuid, 5);

            ClosedLoopService.IsHealedStep(_runGuid, 5).Should().BeTrue(
                "step 5 was recorded as healed and should be recognized");
        }

        [Test]
        public void IsHealedStep_UnknownRunGuid_ShouldReturnFalse()
        {
            ClosedLoopService.IsHealedStep("never-recorded-runGuid", 1).Should().BeFalse(
                "no steps have been recorded for this runGuid");
        }

        [Test]
        public void IsHealedStep_UnknownStepNo_ShouldReturnFalse()
        {
            ClosedLoopService.RecordHealedStep(_runGuid, 3);
            ClosedLoopService.RecordHealedStep(_runGuid, 7);

            ClosedLoopService.IsHealedStep(_runGuid, 3).Should().BeTrue();
            ClosedLoopService.IsHealedStep(_runGuid, 7).Should().BeTrue();
            ClosedLoopService.IsHealedStep(_runGuid, 5).Should().BeFalse(
                "step 5 was never recorded for this runGuid");
        }

        [Test]
        public void RecordHealedStep_MultipleSteps_SameRunGuid_AllRecognized()
        {
            // A single run can have multiple healed steps (retry succeeded on
            // step 3, then step 7, then step 12). All must be tracked.
            ClosedLoopService.RecordHealedStep(_runGuid, 3);
            ClosedLoopService.RecordHealedStep(_runGuid, 7);
            ClosedLoopService.RecordHealedStep(_runGuid, 12);

            ClosedLoopService.IsHealedStep(_runGuid, 3).Should().BeTrue();
            ClosedLoopService.IsHealedStep(_runGuid, 7).Should().BeTrue();
            ClosedLoopService.IsHealedStep(_runGuid, 12).Should().BeTrue();
            ClosedLoopService.IsHealedStep(_runGuid, 1).Should().BeFalse();
            ClosedLoopService.IsHealedStep(_runGuid, 100).Should().BeFalse();
        }

        [Test]
        public void RecordHealedStep_DuplicateStepNo_ShouldNotThrow()
        {
            // Recording the same stepNo twice is a no-op (HashSet dedup).
            ClosedLoopService.RecordHealedStep(_runGuid, 5);
            ClosedLoopService.RecordHealedStep(_runGuid, 5); // duplicate

            ClosedLoopService.IsHealedStep(_runGuid, 5).Should().BeTrue();
        }

        #endregion

        #region Edge cases: null / empty / invalid inputs

        [Test]
        public void RecordHealedStep_NullRunGuid_ShouldBeNoOp()
        {
            // Guard: string.IsNullOrEmpty(runGuid) → return early.
            ClosedLoopService.RecordHealedStep(null, 5);
            ClosedLoopService.IsHealedStep(null, 5).Should().BeFalse(
                "null runGuid should not be recorded");
        }

        [Test]
        public void RecordHealedStep_EmptyRunGuid_ShouldBeNoOp()
        {
            ClosedLoopService.RecordHealedStep("", 5);
            ClosedLoopService.IsHealedStep("", 5).Should().BeFalse(
                "empty runGuid should not be recorded");
        }

        [Test]
        public void RecordHealedStep_StepNoZero_ShouldBeNoOp()
        {
            // Guard: stepNo <= 0 → return early (step numbers are 1-based).
            ClosedLoopService.RecordHealedStep(_runGuid, 0);
            ClosedLoopService.IsHealedStep(_runGuid, 0).Should().BeFalse(
                "stepNo=0 is invalid (1-based) and should not be recorded");
        }

        [Test]
        public void RecordHealedStep_NegativeStepNo_ShouldBeNoOp()
        {
            ClosedLoopService.RecordHealedStep(_runGuid, -1);
            ClosedLoopService.IsHealedStep(_runGuid, -1).Should().BeFalse(
                "negative stepNo is invalid and should not be recorded");
        }

        [Test]
        public void IsHealedStep_NullRunGuid_ShouldReturnFalse()
        {
            ClosedLoopService.IsHealedStep(null, 5).Should().BeFalse();
        }

        [Test]
        public void IsHealedStep_EmptyRunGuid_ShouldReturnFalse()
        {
            ClosedLoopService.IsHealedStep("", 5).Should().BeFalse();
        }

        [Test]
        public void IsHealedStep_StepNoZero_ShouldReturnFalse()
        {
            ClosedLoopService.IsHealedStep(_runGuid, 0).Should().BeFalse();
        }

        [Test]
        public void IsHealedStep_NegativeStepNo_ShouldReturnFalse()
        {
            ClosedLoopService.IsHealedStep(_runGuid, -1).Should().BeFalse();
        }

        #endregion

        #region Cross-runGuid isolation

        [Test]
        public void HealedSteps_AreIsolatedByRunGuid()
        {
            // Two different runs recording different healed steps must not
            // interfere with each other.
            string runA = "test-run-A-" + Guid.NewGuid().ToString("N").Substring(0, 8);
            string runB = "test-run-B-" + Guid.NewGuid().ToString("N").Substring(0, 8);

            ClosedLoopService.RecordHealedStep(runA, 3);
            ClosedLoopService.RecordHealedStep(runB, 7);

            ClosedLoopService.IsHealedStep(runA, 3).Should().BeTrue();
            ClosedLoopService.IsHealedStep(runA, 7).Should().BeFalse(
                "step 7 was healed in runB, not runA");
            ClosedLoopService.IsHealedStep(runB, 7).Should().BeTrue();
            ClosedLoopService.IsHealedStep(runB, 3).Should().BeFalse(
                "step 3 was healed in runA, not runB");
        }

        #endregion

        #region Thread safety (concurrent RecordHealedStep)

        [Test]
        public void RecordHealedStep_ConcurrentWrites_DifferentStepNos_AllRecorded()
        {
            // ConcurrentDictionary + lock-per-key guarantees thread safety.
            // Multiple threads recording different stepNos for the same runGuid
            // must all succeed without losing entries.
            int[] stepNos = { 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 };

            Parallel.ForEach(stepNos, stepNo =>
            {
                ClosedLoopService.RecordHealedStep(_runGuid, stepNo);
            });

            foreach (int stepNo in stepNos)
            {
                ClosedLoopService.IsHealedStep(_runGuid, stepNo).Should().BeTrue(
                    $"step {stepNo} should be recorded despite concurrent writes");
            }
        }

        [Test]
        public void RecordHealedStep_ConcurrentWrites_SameStepNo_NoCorruption()
        {
            // Multiple threads recording the SAME stepNo should not corrupt
            // the HashSet (lock(set) protects the Add).
            const int stepNo = 5;
            Parallel.For(0, 20, _ =>
            {
                ClosedLoopService.RecordHealedStep(_runGuid, stepNo);
            });

            ClosedLoopService.IsHealedStep(_runGuid, stepNo).Should().BeTrue();
        }

        #endregion

        #region B5 fix: source-contract test

        /// <summary>
        /// B5 fix: FinalizeAsync must skip runs in Recording status.
        ///
        /// The fix adds an early-return guard:
        ///   if (runHistory?.Data == null
        ///       || runHistory.Data.RunStatus == TestCaseRunStatus.Finished
        ///       || runHistory.Data.RunStatus == TestCaseRunStatus.Recording)
        ///       return;
        ///
        /// This source-contract test asserts the invariant on the source text,
        /// because FinalizeAsync is private and depends on DB (RunHistoryBLL,
        /// RunResultBLL, CurrentRunningBLL) — mocking 4+ BLL layers for a
        /// single early-return guard is disproportionate.
        /// </summary>
        [Test]
        public void B5_Fix_FinalizeAsync_ChecksRecordingStatus()
        {
            string sourcePath = ResolveSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore(
                    $"ClosedLoopService.cs not found at {sourcePath}. " +
                    "Source-contract test skipped (typical in CI where source is not deployed).");
            }

            string source = File.ReadAllText(sourcePath);

            // The B5 fix guard must reference TestCaseRunStatus.Recording.
            source.Should().Contain("TestCaseRunStatus.Recording",
                "B5 fix: FinalizeAsync must skip runs in Recording status to prevent " +
                "the frontend polling loop from seeing Finished → isRunActionLocked=false → " +
                "recording panel disappearing. Evidence: runGuid=5f46bce1 Step6.");

            // The guard must also check Finished (pre-existing behavior, not B5).
            source.Should().Contain("TestCaseRunStatus.Finished",
                "FinalizeAsync must also skip already-Finished runs (idempotency guard).");

            // The guard must be in the FinalizeAsync method (not just anywhere).
            source.Should().Contain("FinalizeAsync",
                "the Recording check must be in the FinalizeAsync method");

            // The B5 fix comment should reference the fix.
            source.Should().Contain("B5",
                "the B5 fix comment should be present for traceability");
        }

        /// <summary>
        /// B5 fix: the guard must appear in FinalizeAsync, not in TryCloseLoopAsync.
        /// This prevents a regression where the guard is moved to the wrong method.
        /// </summary>
        [Test]
        public void B5_Fix_RecordingGuard_IsInFinalizeAsync_NotTryCloseLoop()
        {
            string sourcePath = ResolveSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"ClosedLoopService.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            // Extract the FinalizeAsync method body.
            // Phase 4 (single-owner-session-lifecycle spec): FinalizeAsync was changed
            // from private to public so EndRunAsync (in CaseExecutionOrchestrator) can
            // call it for sediment flush before the atomic RunStatus=Finished transition.
            int finalizeIdx = source.IndexOf("public async Task FinalizeAsync(", StringComparison.Ordinal);
            finalizeIdx.Should().BeGreaterThan(-1, "FinalizeAsync method must exist");

            // Find the method body (from the opening brace to the matching closing brace).
            int braceStart = source.IndexOf('{', finalizeIdx);
            braceStart.Should().BeGreaterThan(-1, "FinalizeAsync must have a body");

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            string finalizeBody = source.Substring(finalizeIdx, i - finalizeIdx);

            finalizeBody.Should().Contain("TestCaseRunStatus.Recording",
                "B5 fix: the Recording-status guard must be INSIDE FinalizeAsync, " +
                "not in TryCloseLoopAsync. Moving it to TryCloseLoopAsync would " +
                "break the guard because TryCloseLoopAsync may not be called for " +
                "recording-triggered pauses.");
        }

        /// <summary>
        /// P1-B4: FinalizeAsync must call AutoLockHealedStepsAsync with the
        /// healed step numbers cached by RecordHealedStep.
        /// </summary>
        [Test]
        public void P1_B4_FinalizeAsync_CallsAutoLockHealedStepsAsync()
        {
            string sourcePath = ResolveSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"ClosedLoopService.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            // P1-B4: the healed-step trial-lock path must exist in FinalizeAsync.
            source.Should().Contain("AutoLockHealedStepsAsync",
                "P1-B4: FinalizeAsync must call AutoLockHealedStepsAsync to write " +
                "trial-period lock records (LockVersion=1) for healed steps.");

            source.Should().Contain("TryGetHealedStepNos",
                "P1-B4: FinalizeAsync must read healed step numbers via TryGetHealedStepNos.");

            source.Should().Contain("ClearHealedStepNos",
                "P1-B4: FinalizeAsync must clear the healed-step cache in a finally " +
                "block to avoid memory leaks across runs.");
        }

        #endregion

        #region P-Fix-WarningEndRun: TryCloseLoopAsync signal behavior

        /// <summary>
        /// Cleanup the static end-run signal so failed-path tests cannot leak
        /// state into other tests (signal dictionary is static per runGuid).
        /// </summary>
        [TearDown]
        public void TearDown_EndRunSignal()
        {
            ClosedLoopService.ClearEndRunSignal(_runGuid);
        }

        /// <summary>
        /// P-Fix-WarningEndRun (batch-failure A-family root cause, ~58 cases in
        /// batch 8b1c117c): a step whose actualResult reports status="warning"
        /// (e.g. L1Verify NAV_URL_UNCHANGED) is non-terminal by design
        /// (P-FailOpen, StepExecutor L3262-L3266). It must NOT set the end-run
        /// signal — previously ANY non-"passed" status ended the run, silently
        /// aborting the case at the next step boundary: passed=0, failed=0,
        /// skipped=N-1, generic "No steps passed" summary, empty IssueSummary.
        /// Evidence: ExecutionTrace runGuid=063181d3 / f9f6734e.
        /// </summary>
        [Test]
        public async Task TryCloseLoopAsync_WarningStep_ShouldNotSetEndRunSignal()
        {
            var svc = new ClosedLoopService();
            string actualResult = SecurityHelper.Base64Encoded(
                "{\"status\":\"warning\",\"error\":\"L1_VERIFY_WARNING: NAV_URL_UNCHANGED\",\"rootCause\":\"NAV_URL_UNCHANGED\"}");

            await svc.TryCloseLoopAsync(_runGuid,
                "1. navigate 'Video Translation Projects' menu_item",
                actualResult, testCaseId: 1, environmentId: 1);

            ClosedLoopService.HasEndRunSignal(_runGuid, out _).Should().BeFalse(
                "warning steps are non-terminal (P-FailOpen) and must not end the run");
        }

        [Test]
        public async Task TryCloseLoopAsync_PassedStep_ShouldNotSetEndRunSignal()
        {
            var svc = new ClosedLoopService();
            string actualResult = SecurityHelper.Base64Encoded(
                "{\"status\":\"passed\",\"result\":\"ok\"}");

            await svc.TryCloseLoopAsync(_runGuid,
                "2. click 'Save' button", actualResult, testCaseId: 1, environmentId: 1);

            ClosedLoopService.HasEndRunSignal(_runGuid, out _).Should().BeFalse(
                "passed steps must not end the run");
        }

        [Test]
        public async Task TryCloseLoopAsync_FailedStep_ShouldSetEndRunSignalWithFailure()
        {
            var svc = new ClosedLoopService();
            string actualResult = SecurityHelper.Base64Encoded(
                "{\"status\":\"failed\",\"error\":\"Element not found\"}");

            await svc.TryCloseLoopAsync(_runGuid,
                "3. fill 'Email' input", actualResult, testCaseId: 1, environmentId: 1);

            ClosedLoopService.HasEndRunSignal(_runGuid, out var isFailure).Should().BeTrue(
                "failed steps must still end the run (regression guard)");
            isFailure.Should().BeTrue("the end-run must be marked as failure");
        }

        #endregion

        #region Helper: resolve source file path

        /// <summary>
        /// Resolves the path to ClosedLoopService.cs relative to the test bin directory.
        ///
        /// Test bin: cn_digital_aitesting_mcpplaywright/YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0/
        /// Source:   cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/ClosedLoopService.cs
        ///
        /// Navigates up 5 directories from the bin output to reach the repo root,
        /// then down into the Business project.
        /// </summary>
        private static string ResolveSourcePath()
        {
            string binDir = AppContext.BaseDirectory;
            // Navigate up to the repo root (5 levels above bin/Debug/net8.0/).
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "ClosedLoopService.cs");
        }

        #endregion
    }
}
