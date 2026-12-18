using System;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Regression guard for the 2026-08-31 batch-run infrastructure failure
    /// (batch 8d794698, 840 cases: 59-case launch burst in 2 minutes, 100+
    /// leaked chrome processes, 182 failures).
    ///
    /// Four fixes under test:
    ///   1. P-Fix-BatchBurst (TestCaseController): batch-start DirectRun launches
    ///      at most `freeSlots` cases instead of ALL cases (TOCTOU race on the
    ///      memory run-lock count let 840 fire-and-forget tasks all pass the
    ///      concurrency check simultaneously).
    ///   2. P-Fix-LoginBrowserLeak (CaseExecutionOrchestrator): both Phase2
    ///      login-failure paths call TryCloseBrowser after
    ///      WriteFailedEndAndCleanup (previously leaked one browser session
    ///      per login-failed case).
    ///   3. P-Fix-LaunchSlotBlindness (PostTestCaseToAIAgentJob): the scheduler
    ///      reserves the concurrency slot in StepFlagProgressTracker
    ///      synchronously at launch time, and releases it in the background
    ///      task's finally (covers cases that never reach the orchestrator).
    ///   4. P-Fix-SlotLeakOnFailure (CaseExecutionOrchestrator): ExecuteCaseAsync's
    ///      finally releases the tracker slot on every exit path.
    ///
    /// Behavior tests cover the placeholder registration lifecycle; source-scan
    /// tests guard the call sites (same hybrid pattern as
    /// LogicalRunGuidClosureTests — the orchestrator/job use `new()`-hardcoded
    /// dependencies that cannot be Moq-isolated).
    /// </summary>
    [TestFixture]
    public class BatchRunConcurrencyLeakFixTests
    {
        // TestContext.CurrentContext.TestDirectory = .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0
        // Up 5 levels back to repo root CN_Digital_AITesting_MCPPlaywright/
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string TestCaseControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        private static string CaseExecutionOrchestratorPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "CaseExecutionOrchestrator.cs");

        private static string PostTestCaseToAIAgentJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "PostTestCaseToAIAgentJob.cs");

        #region ── Behavior: launch-time placeholder slot reservation ──

        private const long ProjectId = 510001L;
        private const long EnvId = 71000001L;
        private const long SuiteId = 71000002L;

        /// <summary>
        /// The scheduler's launch-time placeholder (empty loginNavigateStepNos)
        /// must count toward GetHoldingCount IMMEDIATELY — this is what closes
        /// the gate-blindness window between Task.Run and the orchestrator's
        /// RegisterCase (minutes under load, never for login-failed cases).
        /// </summary>
        [Test]
        public void LaunchTimePlaceholder_CountsToward_HoldingImmediately()
        {
            long tcId = 71010001L;

            // Simulates PostTestCaseToAIAgentJob's synchronous reservation
            StepFlagProgressTracker.RegisterCase(
                tcId, EnvId, SuiteId, ProjectId, 0, Enumerable.Empty<int>());

            try
            {
                StepFlagProgressTracker.GetHoldingCount(ProjectId).Should().Be(1,
                    "the launch-time placeholder must be visible to the scheduler gate " +
                    "before the orchestrator registers the real step data");
            }
            finally
            {
                StepFlagProgressTracker.ReleaseCase(tcId, EnvId, SuiteId);
            }

            StepFlagProgressTracker.GetHoldingCount(ProjectId).Should().Be(0,
                "ReleaseCase must free the placeholder slot (background task finally path)");
        }

        /// <summary>
        /// BeginRunAsync's RegisterCase must REPLACE the launch-time placeholder
        /// (AddOrUpdate semantics) so the Holding → Released transition still works
        /// with the real Login/Navigate step numbers.
        /// </summary>
        [Test]
        public void OrchestratorRegisterCase_Overwrites_PlaceholderWithRealData()
        {
            long tcId = 71010002L;

            // 1. Scheduler placeholder
            StepFlagProgressTracker.RegisterCase(
                tcId, EnvId, SuiteId, ProjectId, 0, Enumerable.Empty<int>());

            try
            {
                // 2. Orchestrator re-registers with real data (after login succeeds)
                StepFlagProgressTracker.RegisterCase(
                    tcId, EnvId, SuiteId, ProjectId, 4, new[] { 3 });

                // 3. Completing the Navigate step transitions Holding → Released
                StepFlagProgressTracker.UpdateStepCompleted(
                    tcId, EnvId, SuiteId, 3, StepFlag.Navigate);

                StepFlagProgressTracker.GetReleasedCount(ProjectId).Should().Be(1,
                    "the overwritten entry must transition Holding → Released using the " +
                    "real LoginNavigateStepNos, not the placeholder's empty set");
                StepFlagProgressTracker.GetHoldingCount(ProjectId).Should().Be(0);
            }
            finally
            {
                StepFlagProgressTracker.ReleaseCase(tcId, EnvId, SuiteId);
            }
        }

        /// <summary>
        /// Idempotency contract relied on by both release paths: when
        /// CaseExecutionOrchestrator's finally releases the slot first, the
        /// AutoJob background task's finally release must be a harmless no-op
        /// (and vice versa) — the second caller must NOT throw.
        /// </summary>
        [Test]
        public void ReleaseCase_DoubleRelease_IsIdempotent()
        {
            long tcId = 71010003L;

            StepFlagProgressTracker.RegisterCase(
                tcId, EnvId, SuiteId, ProjectId, 0, Enumerable.Empty<int>());

            bool first = StepFlagProgressTracker.ReleaseCase(tcId, EnvId, SuiteId);
            bool second = StepFlagProgressTracker.ReleaseCase(tcId, EnvId, SuiteId);

            first.Should().BeTrue("first release removes the entry");
            second.Should().BeFalse("second release is a no-op, not an error");
            StepFlagProgressTracker.GetHoldingCount(ProjectId).Should().Be(0);
        }

        #endregion

        #region ── Source guard: P-Fix-BatchBurst (TestCaseController) ──

        [Test]
        public void BatchRun_DirectRun_Launch_Should_Be_Bounded_To_FreeSlots()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            source.Should().Contain("P-Fix-BatchBurst",
                "fix marker must be present in TestCaseController");

            // The immediate-launch set must be bounded, not the full case list
            source.Should().Contain("Take(freeSlots)",
                "batch-start DirectRun must launch at most freeSlots cases; the rest stay " +
                "NoStart for the AutoJob scheduler (root cause of the 59-case burst: all 840 " +
                "fire-and-forget tasks passed the racy GetActiveRunningCountAsync check at once)");

            source.Should().Contain("int freeSlots = Math.Max(0, maxConcurrent - activeCount)",
                "freeSlots must be derived from maxConcurrent minus the ACTUAL active count");
        }

        #endregion

        #region ── Source guard: P-Fix-LoginBrowserLeak (CaseExecutionOrchestrator) ──

        [Test]
        public void LoginFailurePaths_Should_Call_TryCloseBrowser_After_WriteFailedEndAndCleanup()
        {
            File.Exists(CaseExecutionOrchestratorPath).Should().BeTrue();
            var source = File.ReadAllText(CaseExecutionOrchestratorPath);

            source.Should().Contain("P-Fix-LoginBrowserLeak",
                "fix marker must be present in CaseExecutionOrchestrator");

            // Both login-failure short-circuit paths (in-loop failure + retries
            // exhausted) must close the browser. The pre-existing
            // session-not-established path already had one — expect 3 total
            // TryCloseBrowser calls inside BeginRunAsync's region.
            var beginRunStart = source.IndexOf("private async Task<bool> BeginRunAsync(");
            beginRunStart.Should().BeGreaterOrEqualTo(0, "BeginRunAsync must exist");

            var nextMethodStart = source.IndexOf("private async Task", beginRunStart + 10);
            var beginRunBody = nextMethodStart > beginRunStart
                ? source.Substring(beginRunStart, nextMethodStart - beginRunStart)
                : source.Substring(beginRunStart);

            var closeCalls = beginRunBody
                .Split(new[] { "await TryCloseBrowser(runGuid);" }, StringSplitOptions.None)
                .Length - 1;
            closeCalls.Should().Be(3,
                "all three BeginRunAsync failure exits must close the browser: in-loop login " +
                "failure, retries-exhausted guard, and session-not-established");
        }

        #endregion

        #region ── Source guard: P-Fix-SlotLeakOnFailure (CaseExecutionOrchestrator) ──

        [Test]
        public void ExecuteCaseAsync_Finally_Should_Release_TrackerSlot()
        {
            File.Exists(CaseExecutionOrchestratorPath).Should().BeTrue();
            var source = File.ReadAllText(CaseExecutionOrchestratorPath);

            source.Should().Contain("P-Fix-SlotLeakOnFailure",
                "fix marker must be present in CaseExecutionOrchestrator");

            // The finally block of ExecuteCaseAsync must call ReleaseCase so
            // login-failed / aborted / crashed cases don't hold the slot for
            // the 10-minute stale timeout.
            var finallyIdx = source.IndexOf("OrchestratorResultService.ClearPhase2Failed(runGuid);",
                source.IndexOf("public virtual async Task<CaseExecutionResult> ExecuteCaseAsync("));
            finallyIdx.Should().BeGreaterOrEqualTo(0,
                "ExecuteCaseAsync's finally must clear the Phase2 marker (anchor for the fix)");

            var releaseIdx = source.IndexOf("StepFlagProgressTracker.ReleaseCase(testCaseId, environmentId, suiteId);",
                finallyIdx);
            releaseIdx.Should().BeGreaterThan(finallyIdx,
                "ReleaseCase must be in the same finally block, after the Phase2 marker cleanup");
        }

        #endregion

        #region ── Source guard: P-Fix-LaunchSlotBlindness (PostTestCaseToAIAgentJob) ──

        [Test]
        public void AutoJob_Launch_Should_Reserve_Slot_Synchronously_And_Release_In_Finally()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            source.Should().Contain("P-Fix-LaunchSlotBlindness",
                "fix marker must be present in PostTestCaseToAIAgentJob");

            // 1. Synchronous reservation BEFORE the background Task.Run
            var registerIdx = source.IndexOf("StepFlagProgressTracker.RegisterCase(",
                source.IndexOf("P-Fix-LaunchSlotBlindness"));
            registerIdx.Should().BeGreaterOrEqualTo(0,
                "the scheduler must register the placeholder slot");

            var taskRunIdx = source.IndexOf("_ = System.Threading.Tasks.Task.Run(async () =>", registerIdx);
            taskRunIdx.Should().BeGreaterThan(registerIdx,
                "the placeholder registration must happen BEFORE the background Task.Run is " +
                "scheduled, otherwise the next 30s tick still sees Holding=0 and over-launches");

            // 2. Release in the background task's finally (cases that never
            //    reach the orchestrator)
            source.Should().Contain("Background Task finally ReleaseCase failed",
                "the background task's finally must release the placeholder slot with " +
                "non-fatal error handling");
        }

        #endregion
    }
}
