using System;
using System.IO;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: single-owner-session-lifecycle/spec.md — Change 4: Atomic State Machine
    ///
    /// Architectural Invariant: Python session_pool[runGuid] exists IFF
    /// RunHistory.RunStatus == Running. The three atomic methods
    /// (BeginRunAsync / EndRunAsync / AbortRunAsync) guarantee this by binding
    /// session lifecycle (Phase2 create / Phase4 release) to RunStatus transitions
    /// in the same atomic method body.
    ///
    /// Test strategy:
    ///   - Source-contract tests assert that the three atomic methods exist and
    ///     enforce the ordering invariant (session release BEFORE RunStatus=Finished).
    ///     This mirrors GhostCleanupSessionReleaseTests' pattern: when behavior
    ///     depends on private methods that are hard to unit-test without heavy
    ///     DB/MCP mocking, assert the invariant on the source text.
    ///   - Runtime behavioral tests cover the ClosedLoopService signal-mode
    ///     statics (RequestEndRunAsync / HasEndRunSignal / ClearEndRunSignal)
    ///     which operate on an in-memory ConcurrentDictionary and are directly
    ///     testable without mocking.
    /// </summary>
    [TestFixture]
    public class AtomicStateMachineTests
    {
        // Unique runGuid per test to avoid cross-test interference on the
        // static _endRunSignal / _healedStepNosByRunGuid dictionaries.
        private string _runGuid;

        [SetUp]
        public void SetUp()
        {
            _runGuid = "atomic-test-" + Guid.NewGuid().ToString("N").Substring(0, 8);
            // Defensive: ensure no stale signal from a prior test run.
            ClosedLoopService.ClearEndRunSignal(_runGuid);
        }

        [TearDown]
        public void TearDown()
        {
            ClosedLoopService.ClearEndRunSignal(_runGuid);
        }

        #region ── Source-contract: three atomic methods exist ──

        /// <summary>
        /// BeginRunAsync method must exist in CaseExecutionOrchestrator and return
        /// Task&lt;bool&gt; (true = session established + RunStatus=Running; false = rollback).
        /// </summary>
        [Test]
        public void BeginRunAsync_Method_Exists_With_Bool_Return()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            source.Should().Contain("private async Task<bool> BeginRunAsync(",
                "Spec Change 4 — BeginRunAsync is the atomic entry point that binds " +
                "Phase2_Login (session creation) with the Running state. It must return " +
                "bool so ExecuteCaseAsync can skip Phase3 on failure.");
        }

        /// <summary>
        /// EndRunAsync method must exist and return Task (no bool — always completes).
        /// </summary>
        [Test]
        public void EndRunAsync_Method_Exists()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            source.Should().Contain("private async Task EndRunAsync(",
                "Spec Change 4 — EndRunAsync is the atomic exit that releases session " +
                "(Phase4_CloseBrowser) BEFORE setting RunStatus=Finished.");
        }

        /// <summary>
        /// AbortRunAsync method must exist for the exception/cancellation path.
        /// </summary>
        [Test]
        public void AbortRunAsync_Method_Exists()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            source.Should().Contain("private async Task AbortRunAsync(",
                "Spec Change 4 — AbortRunAsync is the atomic abort that releases " +
                "session + sets RunStatus=Finished+Blocked (no AutoLock).");
        }

        #endregion

        #region ── Source-contract: ExecuteCaseAsync uses the three atomic methods ──

        /// <summary>
        /// ExecuteCaseAsync must call BeginRunAsync (Phase 1+2), EndRunAsync (Phase 4),
        /// and AbortRunAsync (catch blocks). This replaces the old inline Phase2/Phase4
        /// logic and guarantees every RunStatus transition goes through an atomic method.
        /// </summary>
        [Test]
        public void ExecuteCaseAsync_Calls_All_Three_Atomic_Methods()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            string execBody = ExtractExecuteCaseAsyncBody(source);

            execBody.Should().Contain("await BeginRunAsync(",
                "ExecuteCaseAsync must delegate Phase2 to BeginRunAsync");
            execBody.Should().Contain("await EndRunAsync(",
                "ExecuteCaseAsync must delegate Phase4 to EndRunAsync on the success path");
            execBody.Should().Contain("await AbortRunAsync(",
                "ExecuteCaseAsync must delegate exception/cancellation handling to AbortRunAsync");
        }

        /// <summary>
        /// BeginRunAsync returning false must cause ExecuteCaseAsync to return early
        /// (no Phase3 step execution). This is the Phase2 Fail-Fast path.
        /// </summary>
        [Test]
        public void ExecuteCaseAsync_BeginsPhase3_Only_When_BeginRunAsync_Returns_True()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            string execBody = ExtractExecuteCaseAsyncBody(source);

            // The if (!await BeginRunAsync(...)) { return; } guard must be present.
            execBody.Should().Contain("if (!await BeginRunAsync(",
                "ExecuteCaseAsync must check BeginRunAsync's return value and skip Phase3 on false. " +
                "Spec scenario: BeginRunAsync_Phase2Fail — Phase2 fails → return false → no Phase3.");
        }

        #endregion

        #region ── Source-contract: ordering invariant (session release BEFORE RunStatus=Finished) ──

        /// <summary>
        /// EndRunAsync MUST call Phase4_CloseBrowser (session release) BEFORE
        /// FinalizeRunStatus (RunStatus=Finished). This is the core invariant:
        /// any concurrent caller seeing RunStatus=Finished knows the session is
        /// already released.
        /// </summary>
        [Test]
        public void EndRunAsync_Releases_Session_Before_Setting_Finished()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            string endRunBody = ExtractMethodBody(source, "private async Task EndRunAsync(");

            int phase4Idx = endRunBody.IndexOf("Phase4_CloseBrowser", StringComparison.Ordinal);
            int finalizeIdx = endRunBody.IndexOf("FinalizeRunStatus", StringComparison.Ordinal);

            phase4Idx.Should().BeGreaterThan(-1,
                "EndRunAsync must call Phase4_CloseBrowser to release the Python session");
            finalizeIdx.Should().BeGreaterThan(-1,
                "EndRunAsync must call FinalizeRunStatus to set RunStatus=Finished");
            phase4Idx.Should().BeLessThan(finalizeIdx,
                "Spec invariant: session release (Phase4_CloseBrowser) MUST appear BEFORE " +
                "RunStatus=Finished (FinalizeRunStatus) in EndRunAsync. If reversed, a " +
                "concurrent caller seeing RunStatus=Finished could still find the session " +
                "alive → drift window → 'Session does not exist' on next run.");
        }

        /// <summary>
        /// AbortRunAsync MUST release the session (TryCloseBrowser) BEFORE setting
        /// RunStatus=Finished. Same invariant as EndRunAsync but for the exception path.
        /// </summary>
        [Test]
        public void AbortRunAsync_Releases_Session_Before_Setting_Finished()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            string abortBody = ExtractMethodBody(source, "private async Task AbortRunAsync(");

            int closeIdx = abortBody.IndexOf("TryCloseBrowser", StringComparison.Ordinal);
            int finishedIdx = abortBody.IndexOf("RunStatus = TestCaseRunStatus.Finished", StringComparison.Ordinal);

            closeIdx.Should().BeGreaterThan(-1,
                "AbortRunAsync must call TryCloseBrowser to release the Python session");
            finishedIdx.Should().BeGreaterThan(-1,
                "AbortRunAsync must set RunStatus=Finished (with RunResult=Blocked)");
            closeIdx.Should().BeLessThan(finishedIdx,
                "Spec invariant: session release MUST appear BEFORE RunStatus=Finished in AbortRunAsync. " +
                "Same ordering guarantee as EndRunAsync — no drift window on the exception path.");
        }

        /// <summary>
        /// AbortRunAsync MUST NOT call AutoLockPassedStepsAsync or AutoLockHealedStepsAsync.
        /// An aborted case didn't complete, so passed steps are not trustworthy for locking.
        /// </summary>
        [Test]
        public void AbortRunAsync_Does_Not_Call_AutoLock()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            string abortBody = ExtractMethodBody(source, "private async Task AbortRunAsync(");

            // Check for method CALLS (with opening paren), not just the name — the name
            // appears in comments like "NO AutoLockPassedStepsAsync" which is intentional
            // documentation of the invariant.
            abortBody.Should().NotContain("AutoLockPassedStepsAsync(",
                "Spec: AbortRunAsync must NOT call AutoLockPassedStepsAsync — an aborted case " +
                "didn't complete, so passed steps are not trustworthy for locking.");
            abortBody.Should().NotContain("AutoLockHealedStepsAsync(",
                "Spec: AbortRunAsync must NOT call AutoLockHealedStepsAsync — same reasoning; " +
                "an aborted case's heal signals are not trustworthy.");
        }

        /// <summary>
        /// EndRunAsync MUST call AutoLockPassedStepsAsync (case completed). This is the
        /// positive counterpart of the AbortRunAsync_NoAutoLock test — EndRunAsync owns
        /// the AutoLock responsibility that was moved out of ClosedLoopService.FinalizeAsync.
        /// </summary>
        [Test]
        public void EndRunAsync_Calls_AutoLockPassedSteps()
        {
            string source = ReadCaseExecutionOrchestratorSource();
            string endRunBody = ExtractMethodBody(source, "private async Task EndRunAsync(");

            endRunBody.Should().Contain("AutoLockPassedStepsAsync",
                "Spec Change 4 — EndRunAsync owns the AutoLock responsibility moved from " +
                "ClosedLoopService.FinalizeAsync. A completed case's passed steps should be " +
                "auto-locked for future runs.");
        }

        #endregion

        #region ── Source-contract: ClosedLoopService signal mode ──

        /// <summary>
        /// ClosedLoopService.TryCloseLoopAsync MUST set the end-run signal
        /// (RequestEndRunAsync) instead of calling FinalizeAsync directly.
        /// This is the signal-mode refactor — ClosedLoop no longer modifies
        /// RunStatus; it signals the Orchestrator to do so atomically.
        /// </summary>
        [Test]
        public void ClosedLoop_TryCloseLoopAsync_Uses_Signal_Not_Finalize()
        {
            string source = ReadClosedLoopServiceSource();
            string tryCloseBody = ExtractMethodBody(source, "public async Task TryCloseLoopAsync(");

            tryCloseBody.Should().Contain("RequestEndRunAsync",
                "Spec Change 4 — TryCloseLoopAsync must set the end-run signal via " +
                "RequestEndRunAsync (signal mode), not call FinalizeAsync directly.");
            tryCloseBody.Should().NotContain("await FinalizeAsync(",
                "TryCloseLoopAsync must NOT call FinalizeAsync directly — that would " +
                "re-introduce the independent RunStatus modification that the atomic " +
                "state machine eliminates. FinalizeAsync is now only called by EndRunAsync " +
                "for sediment flush, before the atomic RunStatus=Finished transition.");
        }

        /// <summary>
        /// ClosedLoopService.FinalizeAsync MUST NOT modify RunStatus, delete
        /// CurrentRunning, or call AutoLock. Those responsibilities moved to
        /// EndRunAsync. FinalizeAsync now only flushes sediments.
        /// </summary>
        [Test]
        public void ClosedLoop_FinalizeAsync_No_Longer_Does_State_Transition()
        {
            string source = ReadClosedLoopServiceSource();
            string finalizeBody = ExtractMethodBody(source, "public async Task FinalizeAsync(");

            finalizeBody.Should().NotContain("RunStatus = TestCaseRunStatus.Finished",
                "Spec Change 4 — FinalizeAsync must NOT set RunStatus=Finished. " +
                "That transition moved to EndRunAsync to guarantee atomicity with session release.");
            // Check for method CALLS (with opening paren), not just the name — the name
            // appears in comments documenting that the calls "have been REMOVED".
            finalizeBody.Should().NotContain("AutoLockPassedStepsAsync(",
                "Spec Change 4 — AutoLockPassedStepsAsync call moved from FinalizeAsync to EndRunAsync.");
            finalizeBody.Should().NotContain("AutoLockHealedStepsAsync(",
                "Spec Change 4 — AutoLockHealedStepsAsync call moved from FinalizeAsync to EndRunAsync.");
        }

        /// <summary>
        /// ClosedLoopService MUST preserve RecordHealedStep / IsHealedStep /
        /// ClearHealedStepNos / GetHealedStepNos. These are consumed by EndRunAsync
        /// (which snapshots healed step numbers before FinalizeAsync clears them).
        /// </summary>
        [Test]
        public void ClosedLoop_Preserves_HealedStep_Cache_API()
        {
            string source = ReadClosedLoopServiceSource();

            source.Should().Contain("public static void RecordHealedStep(",
                "RecordHealedStep must be preserved — EndRunAsync reads healed step numbers " +
                "to call AutoLockHealedStepsAsync.");
            source.Should().Contain("public static bool IsHealedStep(",
                "IsHealedStep must be preserved — used for healed-step detection in retry path.");
            source.Should().Contain("public static void ClearHealedStepNos(",
                "ClearHealedStepNos must be preserved — called by FinalizeAsync's finally block " +
                "and by AbortRunAsync (defensive cleanup).");
            source.Should().Contain("GetHealedStepNos",
                "GetHealedStepNos must be preserved — EndRunAsync snapshots the list before " +
                "FinalizeAsync clears it (P1-B4 ordering fix).");
        }

        #endregion

        #region ── Source-contract: OrchestratorStepExecutor step-loop signal check ──

        /// <summary>
        /// OrchestratorStepExecutor.ExecuteAllStepsAsync MUST check HasEndRunSignal
        /// between steps. When the signal is set, the step loop breaks and remaining
        /// steps are marked skipped. ExecuteCaseAsync then flows into EndRunAsync.
        /// </summary>
        [Test]
        public void StepExecutor_Loop_Checks_EndRun_Signal_Between_Steps()
        {
            string source = ReadOrchestratorStepExecutorSource();
            string loopBody = ExtractMethodBody(source, "public async Task<List<StepExecutionResult>> ExecuteAllStepsAsync(");

            loopBody.Should().Contain("ClosedLoopService.HasEndRunSignal(",
                "Spec Change 4 — ExecuteAllStepsAsync must check HasEndRunSignal between " +
                "steps so that a ClosedLoop-detected failure breaks the loop cleanly. " +
                "Without this check, the step loop would keep executing after ClosedLoop " +
                "signaled end-run, defeating the signal-mode refactor.");
        }

        /// <summary>
        /// When the end-run signal is detected, remaining steps MUST be marked skipped
        /// (not silently dropped). This preserves step-count accounting and makes the
        /// early termination visible in the run result.
        /// </summary>
        [Test]
        public void StepExecutor_Signal_Break_Marks_Remaining_Steps_Skipped()
        {
            string source = ReadOrchestratorStepExecutorSource();
            string loopBody = ExtractMethodBody(source, "public async Task<List<StepExecutionResult>> ExecuteAllStepsAsync(");

            // Locate the HasEndRunSignal check block and verify it adds skipped results.
            int signalIdx = loopBody.IndexOf("HasEndRunSignal", StringComparison.Ordinal);
            signalIdx.Should().BeGreaterThan(-1, "HasEndRunSignal check must exist");

            // Look at the ~600 chars after the signal check — should contain the skipped marking.
            string afterSignal = loopBody.Substring(signalIdx, Math.Min(800, loopBody.Length - signalIdx));
            afterSignal.Should().Contain("\"skipped\"",
                "When the end-run signal fires, remaining steps must be marked skipped " +
                "(Status=\"skipped\") so the step-count accounting is accurate and the " +
                "early termination is visible in the run result.");
        }

        #endregion

        #region ── Runtime: ClosedLoopService signal statics (behavioral) ──

        /// <summary>
        /// RequestEndRunAsync then HasEndRunSignal should return true with the
        /// correct isFailure out parameter. This is the ClosedLoop_TriggersEndRun
        /// scenario at the signal level.
        /// </summary>
        [Test]
        public void RequestEndRun_Then_HasEndRunSignal_Returns_True_With_IsFailure()
        {
            ClosedLoopService.RequestEndRunAsync(_runGuid, isFailure: true);

            bool hasSignal = ClosedLoopService.HasEndRunSignal(_runGuid, out bool isFailure);

            hasSignal.Should().BeTrue("signal was just set via RequestEndRunAsync");
            isFailure.Should().BeTrue("signal was set with isFailure=true");
        }

        /// <summary>
        /// HasEndRunSignal for a runGuid with no signal should return false and
        /// set isFailure=false (default). This is the steady-state check the step
        /// loop performs every iteration.
        /// </summary>
        [Test]
        public void HasEndRunSignal_No_Signal_Returns_False()
        {
            bool hasSignal = ClosedLoopService.HasEndRunSignal(_runGuid, out bool isFailure);

            hasSignal.Should().BeFalse("no signal has been set for this runGuid");
            isFailure.Should().BeFalse("default out parameter when no signal exists");
        }

        /// <summary>
        /// ClearEndRunSignal removes the signal so subsequent HasEndRunSignal calls
        /// return false. This is the EndRunAsync/AbortRunAsync consume step —
        /// prevents stale signals from affecting subsequent runs (RunGuid is stable
        /// across RunHistory lifetime per spec Change 5).
        /// </summary>
        [Test]
        public void ClearEndRunSignal_Removes_Signal()
        {
            ClosedLoopService.RequestEndRunAsync(_runGuid, isFailure: true);
            ClosedLoopService.HasEndRunSignal(_runGuid, out _).Should().BeTrue("signal set");

            ClosedLoopService.ClearEndRunSignal(_runGuid);

            ClosedLoopService.HasEndRunSignal(_runGuid, out bool isFailure).Should().BeFalse(
                "signal was cleared by ClearEndRunSignal");
            isFailure.Should().BeFalse("default out after clear");
        }

        /// <summary>
        /// RequestEndRunAsync is idempotent for the same isFailure value (TryAdd).
        /// Calling it twice with different isFailure does NOT overwrite the first
        /// value — the first signal wins. This is intentional: the first failure
        /// detection is the root cause; subsequent detections are cascaded.
        /// </summary>
        [Test]
        public void RequestEndRun_First_Signal_Wins_On_Duplicate()
        {
            ClosedLoopService.RequestEndRunAsync(_runGuid, isFailure: true);
            ClosedLoopService.RequestEndRunAsync(_runGuid, isFailure: false); // should not overwrite

            ClosedLoopService.HasEndRunSignal(_runGuid, out bool isFailure).Should().BeTrue();
            isFailure.Should().BeTrue(
                "first signal (isFailure=true) must win — ConcurrentDictionary.TryAdd " +
                "does not overwrite. This preserves the first-failure root cause.");
        }

        /// <summary>
        /// ClosedLoop_TriggersEndRun scenario: RequestEndRunAsync (simulating
        /// ClosedLoop detecting step failure) → HasEndRunSignal returns true →
        /// step loop would break → EndRunAsync is called → ClearEndRunSignal
        /// consumes the signal. This test verifies the full signal lifecycle.
        /// </summary>
        [Test]
        public void ClosedLoop_TriggersEndRun_Signal_Lifecycle()
        {
            // 1. ClosedLoop detects failure → sets signal
            ClosedLoopService.RequestEndRunAsync(_runGuid, isFailure: true);

            // 2. Step loop checks signal → detects it
            ClosedLoopService.HasEndRunSignal(_runGuid, out bool isFailure).Should().BeTrue();
            isFailure.Should().BeTrue("ClosedLoop set isFailure=true for step failure");

            // 3. EndRunAsync runs (simulated) → consumes signal
            ClosedLoopService.ClearEndRunSignal(_runGuid);

            // 4. Signal is gone — subsequent step loop iteration (if any) won't re-trigger
            ClosedLoopService.HasEndRunSignal(_runGuid, out _).Should().BeFalse(
                "signal was consumed by ClearEndRunSignal — no stale signal for next run " +
                "(RunGuid is stable across RunHistory lifetime per spec Change 5).");
        }

        #endregion

        #region ── Helpers: resolve source file paths and extract method bodies ──

        private static string ReadCaseExecutionOrchestratorSource()
        {
            string path = ResolveSourcePath(
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "CaseExecutionOrchestrator.cs");
            if (!File.Exists(path))
                Assert.Ignore($"CaseExecutionOrchestrator.cs not found at {path}");
            return File.ReadAllText(path);
        }

        private static string ReadOrchestratorStepExecutorSource()
        {
            string path = ResolveSourcePath(
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "OrchestratorStepExecutor.cs");
            if (!File.Exists(path))
                Assert.Ignore($"OrchestratorStepExecutor.cs not found at {path}");
            return File.ReadAllText(path);
        }

        private static string ReadClosedLoopServiceSource()
        {
            string path = ResolveSourcePath(
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "ClosedLoopService.cs");
            if (!File.Exists(path))
                Assert.Ignore($"ClosedLoopService.cs not found at {path}");
            return File.ReadAllText(path);
        }

        private static string ResolveSourcePath(params string[] relativeParts)
        {
            string binDir = AppContext.BaseDirectory;
            // Test bin dir: .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0
            // Repo root:    .../CN_Digital_AITesting_MCPPlaywright  (5 levels up)
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(repoRoot, Path.Combine(relativeParts));
        }

        /// <summary>
        /// Extracts the body of a method (between matching braces) from source text.
        /// Finds the method signature, then walks braces to find the closing brace.
        /// </summary>
        private static string ExtractMethodBody(string source, string methodSignature)
        {
            int methodIdx = source.IndexOf(methodSignature, StringComparison.Ordinal);
            methodIdx.Should().BeGreaterThan(-1,
                $"Method signature '{methodSignature}' must exist in source");

            int braceStart = source.IndexOf('{', methodIdx);
            braceStart.Should().BeGreaterThan(-1,
                $"Method '{methodSignature}' must have a body");

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            return source.Substring(braceStart, i - braceStart);
        }

        private static string ExtractExecuteCaseAsyncBody(string source)
        {
            return ExtractMethodBody(source, "public virtual async Task<CaseExecutionResult> ExecuteCaseAsync(");
        }

        #endregion
    }
}
