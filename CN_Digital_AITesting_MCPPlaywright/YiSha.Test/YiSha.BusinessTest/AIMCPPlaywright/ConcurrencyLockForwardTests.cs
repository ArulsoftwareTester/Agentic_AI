using System;
using System.Collections.Concurrent;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-LockForward: 决策即占位 (reservation-at-decision) regression guard.
    ///
    /// Root cause under test: the per-case run lock was acquired deep inside
    /// CaseExecutionOrchestrator.ExecuteCaseAsync — SECONDS after the dispatch
    /// decision. In that window the DirectRun dispatcher (TestCaseController) and
    /// the AutoJob dispatcher (PostTestCaseToAIAgentJob) both judged the same
    /// "empty slot" from GetActiveRunCount and stacked their launches (TOCTOU
    /// race; measured 6 concurrent with maxConcurrent=3).
    ///
    /// Fix under test:
    ///   1. Both dispatchers acquire the run lock synchronously AT the decision
    ///      point (DirectRun: TryDirectRunOrchestratorAsync; AutoJob: the
    ///      PostTestCaseToAI dispatch loop), so GetActiveRunCount is
    ///      decision-accurate for every other dispatcher in the process.
    ///   2. Both dispatchers re-check the count AFTER the reservation (the count
    ///      includes their own reservation) and abort when over the cap.
    ///   3. ExecuteCaseAsync ADOPTS the pre-acquired lock idempotently
    ///      (inputs["_runLockPreAcquired"] set by OrchestratorEngine.ExecuteAsync)
    ///      instead of re-acquiring — a second acquire would fail against the
    ///      dispatcher's own reservation and wrongly abort the execution.
    ///
    /// Behavior tests exercise the registry contract the reservation pattern
    /// relies on; source-scan tests guard the call sites (the controller/job use
    /// `new()`-hardcoded dependencies that cannot be Moq-isolated — same hybrid
    /// pattern as BatchRunConcurrencyLeakFixTests).
    /// </summary>
    [TestFixture]
    public class ConcurrencyLockForwardTests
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

        private static string OrchestratorEnginePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorEngine.cs");

        private static string PostTestCaseToAIAgentJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "PostTestCaseToAIAgentJob.cs");

        /* Fixture-private identifiers: unique project id so the process-wide
         * static registry is not polluted by (or visible to) other fixtures. */
        private const long ProjectId = 987654321L;
        private const long EnvId = 72000001L;
        private const long SuiteId = 72000002L;

        #region ── Behavior: reservation-at-decision pattern ──

        /// <summary>
        /// The reservation must be visible to GetActiveRunCount IMMEDIATELY
        /// (synchronous acquire, no async gap) — this is what makes the other
        /// dispatcher's empty-slot judgment accurate. A second acquire of the
        /// same triple must fail (duplicate-dispatch guard).
        /// </summary>
        [Test]
        public void Reservation_IsVisibleImmediately_And_BlocksSecondAcquire()
        {
            long tcId = 72000101L;
            int before = CaseReentryLockRegistry.GetActiveRunCount(ProjectId);

            try
            {
                bool acquired = CaseReentryLockRegistry.TryAcquireRunLock(tcId, EnvId, SuiteId, ProjectId);
                acquired.Should().BeTrue("first acquire of a fresh triple must succeed");

                CaseReentryLockRegistry.GetActiveRunCount(ProjectId).Should().Be(before + 1,
                    "the reservation must be visible to GetActiveRunCount synchronously — " +
                    "this is what closes the TOCTOU window between the dispatch decision " +
                    "and the (old) delayed acquire inside ExecuteCaseAsync");

                CaseReentryLockRegistry.TryAcquireRunLock(tcId, EnvId, SuiteId, ProjectId).Should().BeFalse(
                    "a second acquire of the same triple must fail — the acquire itself is " +
                    "the duplicate-dispatch guard");
            }
            finally
            {
                CaseReentryLockRegistry.ReleaseRunLock(tcId, EnvId, SuiteId);
            }

            CaseReentryLockRegistry.GetActiveRunCount(ProjectId).Should().Be(before,
                "release must return the slot immediately");
        }

        /// <summary>
        /// Deterministic TOCTOU reproduction: dispatcher A reserved the last slot
        /// (maxConcurrent=1); dispatcher B had ALREADY judged the slot empty before
        /// A's reservation (the race) and acquires anyway. B's post-reservation
        /// re-check must see the overshoot (count=2 > cap=1), abort and give the
        /// reservation back — A keeps running undisturbed.
        /// </summary>
        [Test]
        public void PostReservationRecheck_AbortsOvershoot_GivesSlotBack()
        {
            const int maxConcurrent = 1;
            long caseA = 72000201L;
            long caseB = 72000202L;

            // Dispatcher A: decision-point reservation (the last slot)
            CaseReentryLockRegistry.TryAcquireRunLock(caseA, EnvId, SuiteId, ProjectId)
                .Should().BeTrue();

            try
            {
                // Dispatcher B: TOCTOU — it observed count==0 BEFORE A acquired,
                // so it acquires anyway (different case = different triple).
                CaseReentryLockRegistry.TryAcquireRunLock(caseB, EnvId, SuiteId, ProjectId)
                    .Should().BeTrue("different triples are independent");

                // B's post-reservation re-check (the fix's core rule):
                // count now includes BOTH reservations.
                int countAfterBoth = CaseReentryLockRegistry.GetActiveRunCount(ProjectId);
                countAfterBoth.Should().Be(2, "both reservations are visible");

                if (countAfterBoth > maxConcurrent)
                {
                    // B aborts and releases its reservation
                    CaseReentryLockRegistry.ReleaseRunLock(caseB, EnvId, SuiteId);
                }

                CaseReentryLockRegistry.GetActiveRunCount(ProjectId).Should().Be(1,
                    "the aborted dispatcher must give its reservation back, leaving " +
                    "exactly maxConcurrent reservations (no overshoot, no leak)");
                CaseReentryLockRegistry.HasActiveRunLock(caseA, EnvId, SuiteId).Should().BeTrue(
                    "the proceeding dispatcher's reservation must be untouched");
            }
            finally
            {
                CaseReentryLockRegistry.ReleaseRunLock(caseA, EnvId, SuiteId);
                CaseReentryLockRegistry.ReleaseRunLock(caseB, EnvId, SuiteId);
            }

            CaseReentryLockRegistry.GetActiveRunCount(ProjectId).Should().Be(0,
                "cleanup must leave no leaked reservations (double release is a no-op)");
        }

        /// <summary>
        /// Parallel stress of the full reservation pattern (acquire → post-check →
        /// abort-or-launch) across 8 dispatchers with maxConcurrent=3: the number
        /// of launched cases must NEVER exceed the cap, and aborted dispatchers
        /// must not leak reservations.
        /// </summary>
        [Test]
        public void ParallelDispatchers_NeverExceedCap_And_LeakNothing()
        {
            const int maxConcurrent = 3;
            const int dispatcherCount = 8;
            var launched = new ConcurrentQueue<long>();

            // Local replica of the fixed dispatch pattern (DirectRun/AutoJob)
            bool TryDispatch(long tcId)
            {
                // 1. decision-point reservation (synchronous)
                if (!CaseReentryLockRegistry.TryAcquireRunLock(tcId, EnvId, SuiteId, ProjectId))
                    return false;

                // 2. post-reservation re-check: count includes OUR reservation
                if (CaseReentryLockRegistry.GetActiveRunCount(ProjectId) > maxConcurrent)
                {
                    CaseReentryLockRegistry.ReleaseRunLock(tcId, EnvId, SuiteId);
                    return false;
                }

                launched.Enqueue(tcId);
                return true; // launched; the background task's finally releases
            }

            try
            {
                Parallel.For(0, dispatcherCount, i => TryDispatch(72000300L + i));

                launched.Count.Should().BeLessOrEqualTo(maxConcurrent,
                    "the reservation + post-reservation re-check must cap concurrent " +
                    "launches at maxConcurrent even under parallel dispatch");
                launched.Count.Should().BeGreaterThan(0,
                    "with an empty registry at least one dispatcher must proceed");

                CaseReentryLockRegistry.GetActiveRunCount(ProjectId).Should().Be(launched.Count,
                    "aborted dispatchers must release their reservations — only the " +
                    "launched cases may still hold locks");
            }
            finally
            {
                foreach (var tcId in launched)
                    CaseReentryLockRegistry.ReleaseRunLock(tcId, EnvId, SuiteId);
            }

            CaseReentryLockRegistry.GetActiveRunCount(ProjectId).Should().Be(0,
                "all launched reservations must be releasable");
        }

        /// <summary>
        /// Adoption contract relied on by ExecuteCaseAsync's P-Fix-LockForward
        /// branch: while the dispatcher holds the pre-acquired lock, the lock is
        /// visible (HasActiveRunLock = adoption precondition), no other path can
        /// acquire it (mutual exclusion between reservation and adoption), and the
        /// double release (orchestrator finally + dispatcher background finally)
        /// is idempotent.
        /// </summary>
        [Test]
        public void PreAcquiredLock_AdoptionContract_Holds()
        {
            long tcId = 72000401L;

            // Dispatcher acquires at the decision point
            CaseReentryLockRegistry.TryAcquireRunLock(tcId, EnvId, SuiteId, ProjectId)
                .Should().BeTrue();

            try
            {
                // ExecuteCaseAsync adoption precondition: the lock is still held & fresh
                CaseReentryLockRegistry.HasActiveRunLock(tcId, EnvId, SuiteId).Should().BeTrue(
                    "the pre-acquired lock must be visible for ExecuteCaseAsync to adopt");

                // Mutual exclusion: a competing path cannot acquire meanwhile
                CaseReentryLockRegistry.TryAcquireRunLock(tcId, EnvId, SuiteId, ProjectId)
                    .Should().BeFalse("the reservation excludes competing dispatchers");
            }
            finally
            {
                // Orchestrator's finally releases (adoption sets lockAcquired=true)
                CaseReentryLockRegistry.ReleaseRunLock(tcId, EnvId, SuiteId);
            }

            // Dispatcher background task's finally releases again — must be a no-op
            CaseReentryLockRegistry.ReleaseRunLock(tcId, EnvId, SuiteId);
            CaseReentryLockRegistry.HasActiveRunLock(tcId, EnvId, SuiteId).Should().BeFalse(
                "double release must be idempotent and leave no lock behind");

            // The next dispatch of the same case must be able to reserve again
            CaseReentryLockRegistry.TryAcquireRunLock(tcId, EnvId, SuiteId, ProjectId)
                .Should().BeTrue("after full release the triple is acquirable again");
            CaseReentryLockRegistry.ReleaseRunLock(tcId, EnvId, SuiteId);
        }

        #endregion

        #region ── Source guard: DirectRun path (TestCaseController) ──

        /// <summary>
        /// TryDirectRunOrchestratorAsync must reserve the run lock at the decision
        /// point (BEFORE the concurrency check and BEFORE the background Task.Run),
        /// re-check the count with the reservation included (<= instead of <),
        /// release on every early-exit path (dispatchLaunched finally), pass
        /// runLockPreAcquired to the engine, and release in the background task's
        /// finally (idempotent belt-and-suspenders).
        /// </summary>
        [Test]
        public void DirectRun_Should_ReserveLockAtDecisionPoint()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            source.Should().Contain("P-Fix-LockForward",
                "fix marker must be present in TestCaseController");

            var methodStart = source.IndexOf("private async Task TryDirectRunOrchestratorAsync(");
            methodStart.Should().BeGreaterOrEqualTo(0, "method must exist");

            var acquireIdx = source.IndexOf(
                "CaseReentryLockRegistry.TryAcquireRunLock(testCaseId, environmentId, suiteId, projectId)",
                methodStart);
            acquireIdx.Should().BeGreaterOrEqualTo(0,
                "DirectRun must acquire the run lock at the decision point");

            var concurrencyCheckIdx = source.IndexOf("bool canDirectRun = activeRunningCount <= maxConcurrent", methodStart);
            concurrencyCheckIdx.Should().BeGreaterThan(acquireIdx,
                "the concurrency check must run AFTER the reservation, and use <= " +
                "because the count now includes DirectRun's own reservation");

            var coreCallIdx = source.IndexOf("TryDirectRunOrchestratorCoreAsync(", methodStart);
            coreCallIdx.Should().BeGreaterThan(acquireIdx,
                "the core decision logic must run AFTER the reservation is acquired");

            // Early-exit release guard in the wrapper's finally
            source.Should().Contain("if (!dispatchLaunched)",
                "the wrapper must track whether the background task was launched");
            source.Should().Contain("CaseReentryLockRegistry.ReleaseRunLock(testCaseId, environmentId, suiteId)",
                "the wrapper's finally must release the reservation on early-exit paths");

            // Background task: adopt + release
            var execCallIdx = source.IndexOf("ExecuteOrchestratorAsync(testCaseId, suiteId, environmentId, runMode", methodStart);
            execCallIdx.Should().BeGreaterOrEqualTo(0, "background execution call must exist");
            var execCallBlock = source.Substring(execCallIdx, Math.Min(300, source.Length - execCallIdx));
            execCallBlock.Should().Contain("runLockPreAcquired: true",
                "the background task must tell the engine the lock was pre-acquired so " +
                "ExecuteCaseAsync adopts it instead of failing a second acquire");

            source.Should().Contain("Background Task finally ReleaseRunLock failed",
                "the background task's finally must release the reservation (idempotent " +
                "with ExecuteCaseAsync's own finally) with non-fatal error handling");
        }

        #endregion

        #region ── Source guard: AutoJob path (PostTestCaseToAIAgentJob) ──

        /// <summary>
        /// The AutoJob dispatch loop must ACQUIRE the run lock at the decision
        /// point (replacing the old non-acquiring HasActiveRunLock peek) BEFORE
        /// launching the background ExecuteViaOrchestrator task, pass
        /// runLockPreAcquired, and re-check the memory lock count in the while
        /// gate (DirectRun reservations are now decision-accurate).
        /// </summary>
        [Test]
        public void AutoJob_Should_ReserveLockAtDecisionPoint()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            source.Should().Contain("P-Fix-LockForward",
                "fix marker must be present in PostTestCaseToAIAgentJob");

            // The acquire (not peek) must exist...
            var acquireIdx = source.IndexOf("!CaseReentryLockRegistry.TryAcquireRunLock(");
            acquireIdx.Should().BeGreaterOrEqualTo(0,
                "AutoJob must ACQUIRE (not peek) the run lock at the dispatch decision point");

            // ...before the background launch that executes the case
            var taskRunIdx = source.IndexOf("_ = System.Threading.Tasks.Task.Run(async () =>", acquireIdx);
            taskRunIdx.Should().BeGreaterThan(acquireIdx,
                "the run lock must be reserved BEFORE the background ExecuteViaOrchestrator " +
                "task is scheduled, otherwise the reservation closes no race window");

            // The engine must be told the lock was pre-acquired
            source.Should().Contain("ExecuteViaOrchestrator(capturedContext, capturedRunHistory, runLockPreAcquired: true)",
                "the background task must pass runLockPreAcquired so ExecuteCaseAsync " +
                "adopts the reservation instead of failing a second acquire");

            // The while gate must re-check the authoritative memory lock count
            source.Should().Contain("CaseReentryLockRegistry.GetActiveRunCount(project.Id.Value) < maxConcurrentSlots",
                "the scheduler while-gate must re-check the memory run-lock count every " +
                "iteration — DirectRun reservations are decision-accurate since " +
                "P-Fix-LockForward, and tracker counts alone cannot see them before " +
                "the orchestrator registers the case");
        }

        #endregion

        #region ── Source guard: OrchestratorEngine flag forwarding ──

        /// <summary>
        /// OrchestratorEngine.ExecuteAsync must accept runLockPreAcquired and
        /// forward it into the inputs dictionary so ExecuteCaseAsync can adopt
        /// the dispatcher's reservation.
        /// </summary>
        [Test]
        public void Engine_Should_Forward_PreAcquiredFlag_Into_Inputs()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            source.Should().Contain("bool runLockPreAcquired = false",
                "ExecuteAsync must accept the runLockPreAcquired flag (default false " +
                "keeps non-dispatch callers like ExecuteTestCaseDirect on the normal " +
                "acquire path)");

            source.Should().Contain("inputs[\"_runLockPreAcquired\"] = \"1\";",
                "the flag must be forwarded into the inputs dictionary that reaches " +
                "CaseExecutionOrchestrator.ExecuteCaseAsync");
        }

        #endregion

        #region ── Source guard: ExecuteCaseAsync idempotent adoption ──

        /// <summary>
        /// ExecuteCaseAsync must ADOPT the pre-acquired lock (when the flag is set
        /// and the lock is still held) instead of re-acquiring — a second acquire
        /// would fail against the dispatcher's own reservation and wrongly abort
        /// the execution. The fallback acquire must remain for non-dispatch
        /// callers and for reservation-loss edge cases.
        /// </summary>
        [Test]
        public void ExecuteCaseAsync_Should_Adopt_PreAcquiredLock()
        {
            File.Exists(CaseExecutionOrchestratorPath).Should().BeTrue();
            var source = File.ReadAllText(CaseExecutionOrchestratorPath);

            source.Should().Contain("P-Fix-LockForward",
                "fix marker must be present in CaseExecutionOrchestrator");

            var methodStart = source.IndexOf("public virtual async Task<CaseExecutionResult> ExecuteCaseAsync(");
            methodStart.Should().BeGreaterOrEqualTo(0, "ExecuteCaseAsync must exist");

            // Adoption branch: flag + fresh-lock precondition, before the fallback acquire
            var flagIdx = source.IndexOf("inputs.GetValueOrDefault(\"_runLockPreAcquired\", \"0\") == \"1\"", methodStart);
            flagIdx.Should().BeGreaterOrEqualTo(methodStart,
                "ExecuteCaseAsync must read the _runLockPreAcquired flag from inputs");

            var adoptCheckIdx = source.IndexOf("CaseReentryLockRegistry.HasActiveRunLock(testCaseId, environmentId, suiteId)", flagIdx);
            adoptCheckIdx.Should().BeGreaterThan(flagIdx,
                "adoption must verify the pre-acquired lock is still held (fresh) before " +
                "taking ownership — this also preserves mutual exclusion for callers " +
                "that did NOT pre-acquire");

            var fallbackAcquireIdx = source.IndexOf("CaseReentryLockRegistry.TryAcquireRunLock(testCaseId, environmentId, suiteId, projectIdForLock)", methodStart);
            fallbackAcquireIdx.Should().BeGreaterThan(adoptCheckIdx,
                "the normal acquire must remain as the fallback AFTER the adoption branch " +
                "(covers non-dispatch callers and reservation-loss edge cases)");

            // The adoption branch must set lockAcquired so the finally releases it
            var adoptBranch = source.Substring(flagIdx, fallbackAcquireIdx - flagIdx);
            adoptBranch.Should().Contain("lockAcquired = true",
                "adopting the reservation must set lockAcquired so the finally block " +
                "releases the lock at execution end");
        }

        #endregion
    }
}
