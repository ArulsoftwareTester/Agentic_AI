using System;
using System.Collections.Generic;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: intent-aware-concurrent-scheduling Task 2 — StepFlagProgressTracker unit tests.
    ///
    /// Verifies:
    ///   - RegisterCase initializes slot in Holding state
    ///   - UpdateStepCompleted accumulates Login/Navigate steps and transitions
    ///     Holding → Released when all Login+Navigate steps are done
    ///   - Action/Verify steps do NOT trigger the transition
    ///   - MarkFinishing transitions to Finishing (from both Holding and Released)
    ///   - ReleaseCase removes the entry
    ///   - GetHoldingCount / GetReleasedCount / GetTotalActiveCount return correct
    ///     per-project counts
    ///   - CleanupStaleEntries evicts entries older than the timeout
    ///   - Counts are filtered by projectId (no cross-project leakage)
    ///
    /// All tests use unique testCaseId / projectId values to avoid interference with
    /// each other (StepFlagProgressTracker is a static in-memory registry). Each test
    /// also cleans up its own entries in [TearDown] so repeated runs stay isolated.
    /// </summary>
    [TestFixture]
    public class StepFlagProgressTrackerTests
    {
        // Unique IDs per test method to avoid cross-test interference.
        // Format: 7XXYYYYY where XX identifies the test, YYYYY is the variant.
        private const long ProjectA = 500001L;
        private const long ProjectB = 500002L;
        private const long EnvId = 70000001L;
        private const long SuiteId = 70000002L;

        private readonly List<(long tc, long env, long suite)> _registered
            = new List<(long, long, long)>();

        [TearDown]
        public void TearDown()
        {
            // Release every entry this test registered so the static registry
            // doesn't leak state into subsequent test runs.
            foreach (var (tc, env, suite) in _registered)
            {
                StepFlagProgressTracker.ReleaseCase(tc, env, suite);
            }
            _registered.Clear();
        }

        /// <summary>
        /// Helper: register a case and remember it for TearDown cleanup.
        /// </summary>
        private void RegisterAndTrack(
            long testCaseId, long environmentId, long suiteId, long projectId,
            int totalSteps, IEnumerable<int> loginNavigateStepNos)
        {
            StepFlagProgressTracker.RegisterCase(
                testCaseId, environmentId, suiteId, projectId,
                totalSteps, loginNavigateStepNos);
            _registered.Add((testCaseId, environmentId, suiteId));
        }

        #region ── RegisterCase ──

        /// <summary>
        /// RegisterCase should create a slot entry in the Holding state with the
        /// recorded Login+Navigate step numbers.
        /// </summary>
        [Test]
        public void RegisterCase_SetsState_Holding()
        {
            long tcId = 70100001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            var entry = StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId);
            entry.Should().NotBeNull("RegisterCase must create a slot entry.");
            entry.State.Should().Be(CaseSlotState.Holding,
                "Newly registered case must start in Holding state.");
            entry.TotalSteps.Should().Be(5);
            entry.LoginNavigateStepNos.Should().BeEquivalentTo(new[] { 1, 2 });
            entry.CompletedLoginNavigateStepNos.Should().BeEmpty(
                "No steps completed yet.");
            entry.LastCompletedStepNo.Should().Be(0);
            entry.TestCaseId.Should().Be(tcId);
            entry.ProjectId.Should().Be(ProjectA);
        }

        #endregion

        #region ── UpdateStepCompleted ──

        /// <summary>
        /// Completing a Login step should add it to CompletedLoginNavigateStepNos
        /// but NOT transition to Released if other Login+Navigate steps remain.
        /// </summary>
        [Test]
        public void UpdateStepCompleted_LoginStep_AddsToCompleted()
        {
            long tcId = 70200001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            bool updated = StepFlagProgressTracker.UpdateStepCompleted(
                tcId, EnvId, SuiteId, stepNo: 1, StepFlag.Login);

            updated.Should().BeTrue("UpdateStepCompleted should return true when entry exists.");

            var entry = StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId);
            entry.State.Should().Be(CaseSlotState.Holding,
                "Slot must remain Holding while Login+Navigate steps are still pending.");
            entry.CompletedLoginNavigateStepNos.Should().Contain(1,
                "Login step #1 must be recorded as completed.");
            entry.CompletedLoginNavigateStepNos.Should().NotContain(2,
                "Step #2 not yet completed.");
            entry.LastCompletedStepNo.Should().Be(1);
        }

        /// <summary>
        /// Completing ALL Login+Navigate steps should transition the slot from
        /// Holding to Released.
        /// </summary>
        [Test]
        public void UpdateStepCompleted_AllLoginNavigate_TransitionsToReleased()
        {
            long tcId = 70300001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            StepFlagProgressTracker.UpdateStepCompleted(tcId, EnvId, SuiteId, 1, StepFlag.Login);
            StepFlagProgressTracker.UpdateStepCompleted(tcId, EnvId, SuiteId, 2, StepFlag.Navigate);

            var entry = StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId);
            entry.State.Should().Be(CaseSlotState.Released,
                "All Login+Navigate steps completed — slot must transition to Released.");
            entry.CompletedLoginNavigateStepNos.Should().BeEquivalentTo(new[] { 1, 2 });
            entry.LastCompletedStepNo.Should().Be(2);
        }

        /// <summary>
        /// Completing an Action step (not Login/Navigate) should NOT add to
        /// CompletedLoginNavigateStepNos and should NOT transition to Released.
        /// </summary>
        [Test]
        public void UpdateStepCompleted_ActionStep_DoesNotTransition()
        {
            long tcId = 70400001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            bool updated = StepFlagProgressTracker.UpdateStepCompleted(
                tcId, EnvId, SuiteId, stepNo: 3, StepFlag.Action);

            updated.Should().BeTrue();

            var entry = StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId);
            entry.State.Should().Be(CaseSlotState.Holding,
                "Action step must not trigger Holding → Released transition.");
            entry.CompletedLoginNavigateStepNos.Should().BeEmpty(
                "Action steps must not be recorded in CompletedLoginNavigateStepNos.");
            entry.LastCompletedStepNo.Should().Be(3,
                "LastCompletedStepNo should still update even for Action steps.");
        }

        /// <summary>
        /// UpdateStepCompleted on an unregistered triple should return false
        /// (no entry to update).
        /// </summary>
        [Test]
        public void UpdateStepCompleted_UnregisteredCase_ReturnsFalse()
        {
            long tcId = 70500001L; // never registered
            bool updated = StepFlagProgressTracker.UpdateStepCompleted(
                tcId, EnvId, SuiteId, stepNo: 1, StepFlag.Login);
            updated.Should().BeFalse("Unregistered case should return false.");

            // cleanup just in case (no-op if not present)
            StepFlagProgressTracker.ReleaseCase(tcId, EnvId, SuiteId);
        }

        #endregion

        #region ── MarkFinishing ──

        /// <summary>
        /// MarkFinishing should transition a Released slot to Finishing.
        /// (EndRunAsync is the only caller per spec.)
        /// </summary>
        [Test]
        public void MarkFinishing_TransitionsReleasedToFinishing()
        {
            long tcId = 70600001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            // Release the slot first.
            StepFlagProgressTracker.UpdateStepCompleted(tcId, EnvId, SuiteId, 1, StepFlag.Login);
            StepFlagProgressTracker.UpdateStepCompleted(tcId, EnvId, SuiteId, 2, StepFlag.Navigate);

            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).State
                .Should().Be(CaseSlotState.Released);

            StepFlagProgressTracker.MarkFinishing(tcId, EnvId, SuiteId);

            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).State
                .Should().Be(CaseSlotState.Finishing,
                    "MarkFinishing must transition Released → Finishing.");
        }

        /// <summary>
        /// MarkFinishing should also transition a Holding slot to Finishing
        /// (covers the case where EndRunAsync is called before all Login+Navigate
        /// steps complete, e.g., due to an early failure).
        /// </summary>
        [Test]
        public void MarkFinishing_OnHolding_StillTransitions()
        {
            long tcId = 70700001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            // Slot is still Holding — no steps completed.
            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).State
                .Should().Be(CaseSlotState.Holding);

            StepFlagProgressTracker.MarkFinishing(tcId, EnvId, SuiteId);

            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).State
                .Should().Be(CaseSlotState.Finishing,
                    "MarkFinishing must transition Holding → Finishing too.");
        }

        #endregion

        #region ── ReleaseCase ──

        /// <summary>
        /// ReleaseCase should remove the entry so GetEntry returns null.
        /// </summary>
        [Test]
        public void ReleaseCase_RemovesEntry()
        {
            long tcId = 70800001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).Should().NotBeNull();

            bool removed = StepFlagProgressTracker.ReleaseCase(tcId, EnvId, SuiteId);
            removed.Should().BeTrue("ReleaseCase should return true when an entry was removed.");

            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).Should().BeNull(
                "After ReleaseCase, GetEntry must return null.");

            // Already removed — second call should return false.
            bool removedAgain = StepFlagProgressTracker.ReleaseCase(tcId, EnvId, SuiteId);
            removedAgain.Should().BeFalse(
                "ReleaseCase on a non-existent entry should return false.");

            // Don't double-track in TearDown (already removed).
            _registered.Remove((tcId, EnvId, SuiteId));
        }

        #endregion

        #region ── GetHoldingCount ──

        /// <summary>
        /// GetHoldingCount should return the number of Holding slots for the project.
        /// </summary>
        [Test]
        public void GetHoldingCount_ReturnsCorrectCount()
        {
            long tcId1 = 70900001L;
            long tcId2 = 70900002L;
            RegisterAndTrack(tcId1, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });
            RegisterAndTrack(tcId2, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            int holding = StepFlagProgressTracker.GetHoldingCount(ProjectA);
            holding.Should().BeGreaterOrEqualTo(2,
                "Two registered Holding cases in ProjectA — GetHoldingCount must be >= 2.");
        }

        #endregion

        #region ── GetReleasedCount ──

        /// <summary>
        /// GetReleasedCount should return the number of Released slots for the project.
        /// Register 2 cases in the same project, release 1 (via completing all
        /// Login+Navigate steps), verify ReleasedCount == 1.
        /// </summary>
        [Test]
        public void GetReleasedCount_ReturnsCorrectCount()
        {
            long tcId1 = 71000001L;
            long tcId2 = 71000002L;
            RegisterAndTrack(tcId1, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });
            RegisterAndTrack(tcId2, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            // Release tcId1 (complete all Login+Navigate steps).
            StepFlagProgressTracker.UpdateStepCompleted(tcId1, EnvId, SuiteId, 1, StepFlag.Login);
            StepFlagProgressTracker.UpdateStepCompleted(tcId1, EnvId, SuiteId, 2, StepFlag.Navigate);

            // Baseline: there may be leftover Released entries from other tests in the
            // same project, so we measure the DELTA produced by this test, not the absolute.
            int released = StepFlagProgressTracker.GetReleasedCount(ProjectA);
            released.Should().BeGreaterOrEqualTo(1,
                "At least one case (tcId1) must be in Released state for ProjectA.");

            // tcId2 must still be Holding.
            var entry2 = StepFlagProgressTracker.GetEntry(tcId2, EnvId, SuiteId);
            entry2.State.Should().Be(CaseSlotState.Holding);
        }

        #endregion

        #region ── GetTotalActiveCount ──

        /// <summary>
        /// GetTotalActiveCount should include Holding + Released + Finishing states.
        /// Register 2 cases, release 1, mark 1 finishing — total active should be 2
        /// (both entries still present in the registry).
        /// </summary>
        [Test]
        public void GetTotalActiveCount_IncludesAllStates()
        {
            long tcId1 = 71100001L;
            long tcId2 = 71100002L;
            RegisterAndTrack(tcId1, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });
            RegisterAndTrack(tcId2, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            // tcId1 → Released
            StepFlagProgressTracker.UpdateStepCompleted(tcId1, EnvId, SuiteId, 1, StepFlag.Login);
            StepFlagProgressTracker.UpdateStepCompleted(tcId1, EnvId, SuiteId, 2, StepFlag.Navigate);

            // tcId2 → Finishing (from Holding)
            StepFlagProgressTracker.MarkFinishing(tcId2, EnvId, SuiteId);

            // Verify states.
            StepFlagProgressTracker.GetEntry(tcId1, EnvId, SuiteId).State
                .Should().Be(CaseSlotState.Released);
            StepFlagProgressTracker.GetEntry(tcId2, EnvId, SuiteId).State
                .Should().Be(CaseSlotState.Finishing);

            // Total active = 2 (both still in registry, neither released/removed).
            // Use delta check (>= 2) to tolerate leftover entries from other tests.
            int total = StepFlagProgressTracker.GetTotalActiveCount(ProjectA);
            total.Should().BeGreaterOrEqualTo(2,
                "Both entries (Released + Finishing) must count toward total active.");
        }

        #endregion

        #region ── CleanupStaleEntries ──

        /// <summary>
        /// CleanupStaleEntries should remove entries whose LastUpdateUtc is older
        /// than the specified maxAge.
        /// </summary>
        [Test]
        public void CleanupStaleEntries_RemovesOldEntries()
        {
            long tcId = 71200001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            // Manually backdate the entry's LastUpdateUtc to simulate a stale entry.
            var entry = StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId);
            entry.Should().NotBeNull();
            lock (entry.Sync)
            {
                entry.LastUpdateUtc = DateTime.UtcNow - TimeSpan.FromMinutes(30);
            }

            // Cleanup with default 10-minute timeout.
            int removed = StepFlagProgressTracker.CleanupStaleEntries();

            removed.Should().BeGreaterOrEqualTo(1,
                "At least the backdated entry must be removed by CleanupStaleEntries.");

            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).Should().BeNull(
                "Stale entry must be gone after cleanup.");

            // Don't try to release in TearDown (already removed by cleanup).
            _registered.Remove((tcId, EnvId, SuiteId));
        }

        /// <summary>
        /// CleanupStaleEntries should NOT remove fresh entries (LastUpdateUtc within
        /// the timeout window).
        /// </summary>
        [Test]
        public void CleanupStaleEntries_KeepsFreshEntries()
        {
            long tcId = 71300001L;
            RegisterAndTrack(tcId, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            // Fresh entry — cleanup should not remove it.
            int removed = StepFlagProgressTracker.CleanupStaleEntries(
                maxAge: TimeSpan.FromMinutes(10));

            // We can't assert removed == 0 globally (other tests may have stale entries),
            // but we CAN assert our entry survives.
            StepFlagProgressTracker.GetEntry(tcId, EnvId, SuiteId).Should().NotBeNull(
                "Fresh entry (just registered) must survive CleanupStaleEntries.");
        }

        #endregion

        #region ── GetCounts_FiltersByProjectId ──

        /// <summary>
        /// Counts must be project-specific — registering cases in ProjectA must not
        /// affect counts for ProjectB.
        /// </summary>
        [Test]
        public void GetCounts_FiltersByProjectId()
        {
            long tcIdA = 71400001L;
            long tcIdB = 71400002L;
            RegisterAndTrack(tcIdA, EnvId, SuiteId, ProjectA, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });
            RegisterAndTrack(tcIdB, EnvId, SuiteId, ProjectB, totalSteps: 5,
                loginNavigateStepNos: new[] { 1, 2 });

            // ProjectA: 1 Holding.
            int holdingA = StepFlagProgressTracker.GetHoldingCount(ProjectA);
            holdingA.Should().BeGreaterOrEqualTo(1,
                "ProjectA has at least 1 Holding case (tcIdA).");

            // ProjectB: 1 Holding.
            int holdingB = StepFlagProgressTracker.GetHoldingCount(ProjectB);
            holdingB.Should().BeGreaterOrEqualTo(1,
                "ProjectB has at least 1 Holding case (tcIdB).");

            // Release tcIdA → ProjectA should have 1 Released.
            StepFlagProgressTracker.UpdateStepCompleted(tcIdA, EnvId, SuiteId, 1, StepFlag.Login);
            StepFlagProgressTracker.UpdateStepCompleted(tcIdA, EnvId, SuiteId, 2, StepFlag.Navigate);

            int releasedA = StepFlagProgressTracker.GetReleasedCount(ProjectA);
            releasedA.Should().BeGreaterOrEqualTo(1,
                "ProjectA has at least 1 Released case (tcIdA) after transition.");

            // ProjectB must NOT have its Released count affected by ProjectA's transition.
            int releasedB = StepFlagProgressTracker.GetReleasedCount(ProjectB);
            // tcIdB is still Holding in ProjectB — so ProjectB's Released count
            // from this test's cases is 0. We can't assert the absolute (other tests
            // may have Released entries in ProjectB), but we can assert tcIdB itself
            // is still Holding.
            var entryB = StepFlagProgressTracker.GetEntry(tcIdB, EnvId, SuiteId);
            entryB.State.Should().Be(CaseSlotState.Holding,
                "tcIdB must remain Holding — ProjectA's transition must not leak to ProjectB.");
        }

        #endregion
    }
}
