using System;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-DirectRunCTS: Stop button CTS consistency tests.
    ///
    /// Root cause: DirectRun path (TryDirectRunOrchestratorAsync) did NOT register
    /// a CancellationTokenSource with RunCancellationRegistry, so Stop button
    /// always returned "no CTS found" for DirectRun cases. CTS was only registered
    /// in PostTestCaseToAIAgentJob (AutoJob path).
    ///
    /// Fix: TryDirectRunOrchestratorAsync now registers CTS before launching the
    /// background Task.Run, passes the token to ExecuteOrchestratorAsync →
    /// engine.ExecuteAsync, and releases CTS in the finally block.
    ///
    /// These tests use source-file scanning (same pattern as LogicalRunGuidClosureTests)
    /// because TestCaseController has hard-coded dependencies not injectable via Moq.
    /// </summary>
    [TestFixture]
    public class DirectRunCtsConsistencyTests
    {
        // TestContext.CurrentContext.TestDirectory = .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0
        // Up 5 levels to repo root CN_Digital_AITesting_MCPPlaywright/
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string TestCaseControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        private static string PostTestCaseToAIAgentJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob",
                "AIMCPPlaywright", "PostTestCaseToAIAgentJob.cs");

        // ============================================================
        // Test A: TryDirectRunOrchestratorAsync must register CTS
        //   The fix marker P-Fix-DirectRunCTS must be present, and
        //   RunCancellationRegistry.Register must be called before Task.Run.
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Should_Register_CTS()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // Fix marker must be present
            source.Should().Contain("P-Fix-DirectRunCTS",
                "fix marker must be present in source");

            // Register call must exist
            source.Should().Contain("RunCancellationRegistry.Register(runGuidForCancel)",
                "DirectRun must register CTS so Stop button can cancel the background task");
        }

        // ============================================================
        // Test B: DirectRun must capture RunGuid from RunHistory before registering CTS
        //   Without this, runGuidForCancel would be null and Register returns
        //   CancellationToken.None (no cancellation possible).
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Should_Capture_RunGuid_From_RunHistory()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // runGuidForCancel must be assigned from RunHistory
            source.Should().Contain("runGuidForCancel = runHistory.Data.RunGuid",
                "RunGuid must be captured from RunHistory for CTS registration");
        }

        // ============================================================
        // Test C: DirectRun must release CTS in finally block
        //   Without release, CTS leaks accumulate in the static dictionary.
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Should_Release_CTS_In_Finally()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            source.Should().Contain("RunCancellationRegistry.Release(runGuidForCancel)",
                "DirectRun must release CTS in finally block to avoid leak");

            // Locate the TryDirectRunOrchestratorAsync method body
            var methodStart = source.IndexOf("TryDirectRunOrchestratorAsync");
            methodStart.Should().BeGreaterOrEqualTo(0, "method must exist");

            // The Release call must be inside a finally block
            var releaseIdx = source.IndexOf("RunCancellationRegistry.Release(runGuidForCancel)", methodStart);
            releaseIdx.Should().BeGreaterOrEqualTo(0, "Release must be inside TryDirectRunOrchestratorAsync");

            var finallyIdx = source.IndexOf("finally", methodStart);
            finallyIdx.Should().BeGreaterOrEqualTo(0, "finally block must exist in TryDirectRunOrchestratorAsync");

            releaseIdx.Should().BeGreaterThan(finallyIdx,
                "Release must be inside the finally block (not before it)");
        }

        // ============================================================
        // Test D: ExecuteOrchestratorAsync must accept CancellationToken
        //   and pass it to engine.ExecuteAsync.
        // ============================================================

        [Test]
        public void ExecuteOrchestratorAsync_Source_Should_Accept_And_Pass_CancellationToken()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // Method signature must accept CancellationToken
            source.Should().Contain("CancellationToken cancellationToken = default",
                "ExecuteOrchestratorAsync must accept CancellationToken parameter");

            // Must pass cancellationToken to engine.ExecuteAsync
            source.Should().Contain("cancellationToken: cancellationToken",
                "ExecuteOrchestratorAsync must pass cancellationToken to engine.ExecuteAsync");
        }

        // ============================================================
        // Test E: DirectRun must pass the registered token to ExecuteOrchestratorAsync
        //   If the token is registered but not passed, Stop button cancels the CTS
        //   but the Orchestrator never checks it → no effect.
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Should_Pass_Token_To_ExecuteOrchestratorAsync()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            source.Should().Contain("directRunCancelToken",
                "DirectRun must capture the registered token in a variable");

            // The token must be passed to ExecuteOrchestratorAsync call
            var directRunCallIdx = source.IndexOf("ExecuteOrchestratorAsync(testCaseId, suiteId, environmentId, runMode");
            directRunCallIdx.Should().BeGreaterOrEqualTo(0,
                "ExecuteOrchestratorAsync call must exist in TryDirectRunOrchestratorAsync");

            var callBlock = source.Substring(directRunCallIdx, Math.Min(300, source.Length - directRunCallIdx));
            callBlock.Should().Contain("directRunCancelToken",
                "the registered token must be passed to ExecuteOrchestratorAsync");
        }

        // ============================================================
        // Test F: AutoJob path must still register CTS (regression guard)
        //   Ensures the existing AutoJob CTS registration is not accidentally removed.
        // ============================================================

        [Test]
        public void PostTestCaseToAIAgentJob_Source_Should_Still_Register_CTS()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            source.Should().Contain("RunCancellationRegistry.Register(runGuidForCancel)",
                "AutoJob path must still register CTS (regression guard)");
            source.Should().Contain("RunCancellationRegistry.Release(runGuidForCancel)",
                "AutoJob path must still release CTS in finally (regression guard)");
        }

        // ============================================================
        // Test G: Both paths use the same RunGuid source (RunHistory.RunGuid)
        //   DirectRun: runGuidForCancel = runHistory.Data.RunGuid
        //   AutoJob: runGuidForCancel = runHistory.RunGuid
        //   Both read from RunHistory entity loaded from DB.
        // ============================================================

        [Test]
        public void Both_Paths_Should_Use_RunHistory_RunGuid_For_CTS()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();

            var controllerSource = File.ReadAllText(TestCaseControllerPath);
            var jobSource = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            // DirectRun reads RunGuid from RunHistory loaded by Id
            controllerSource.Should().Contain("runGuidForCancel = runHistory.Data.RunGuid",
                "DirectRun must read RunGuid from RunHistory.Data");

            // AutoJob reads RunGuid from RunHistory passed in
            jobSource.Should().Contain("runGuidForCancel = runHistory.RunGuid",
                "AutoJob must read RunGuid from RunHistory");
        }

        // ============================================================
        // Test H: CTS must NOT regenerate RunGuid
        //   CTS is a pure in-memory cancellation signal, it must use the
        //   existing RunGuid from DB, never generate a new one. Otherwise
        //   RunHistory.RunGuid in DB would diverge from frontend's cached RunGuid.
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Must_Not_Regenerate_RunGuid()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // Locate TryDirectRunOrchestratorAsync method body
            var methodStart = source.IndexOf("private async Task TryDirectRunOrchestratorAsync(");
            methodStart.Should().BeGreaterOrEqualTo(0, "method must exist");

            // Find the next method boundary to limit scope
            var nextMethodStart = source.IndexOf("private async Task", methodStart + 50);
            if (nextMethodStart < 0)
                nextMethodStart = source.Length;

            var methodBody = source.Substring(methodStart, nextMethodStart - methodStart);

            // Must NOT regenerate RunGuid inside TryDirectRunOrchestratorAsync
            methodBody.Should().NotContain("runGuidForCancel = Guid.NewGuid()",
                "CTS must use existing RunGuid from DB, not regenerate");
            methodBody.Should().NotContain("runHistory.Data.RunGuid = Guid.NewGuid()",
                "TryDirectRunOrchestratorAsync must not overwrite RunHistory.RunGuid");
        }

        // ============================================================
        // Test I: Register must happen AFTER SaveForm (timing contract)
        //   If Register runs before SaveForm, Cancel might look up a RunGuid
        //   that's not yet in DB, or a stale RunGuid from previous run.
        //   Contract: SaveForm(runHistory.Data) → capture runGuidForCancel → Register.
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Register_Must_Be_After_SaveForm()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            var methodStart = source.IndexOf("private async Task TryDirectRunOrchestratorAsync(");
            methodStart.Should().BeGreaterOrEqualTo(0);

            var saveFormIdx = source.IndexOf("testCaseRunHistoryBLL.SaveForm(runHistory.Data)", methodStart);
            saveFormIdx.Should().BeGreaterOrEqualTo(0,
                "SaveForm must be called to persist RunStatus=Running");

            var captureIdx = source.IndexOf("runGuidForCancel = runHistory.Data.RunGuid", methodStart);
            captureIdx.Should().BeGreaterThan(saveFormIdx,
                "RunGuid capture must happen AFTER SaveForm (so DB has the latest RunGuid)");

            var registerIdx = source.IndexOf("RunCancellationRegistry.Register(runGuidForCancel)", methodStart);
            registerIdx.Should().BeGreaterThan(captureIdx,
                "Register must happen AFTER RunGuid capture (timing contract)");
        }

        // ============================================================
        // Test J: Deferred and Finished states must skip DirectRun entirely
        //   (and thus not register CTS). Registering CTS for a case that
        //   never runs would leave orphan CTS entries in the dictionary.
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Deferred_And_Finished_Must_Return_Early()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            var methodStart = source.IndexOf("private async Task TryDirectRunOrchestratorAsync(");
            methodStart.Should().BeGreaterOrEqualTo(0);

            // Deferred must return early
            source.Should().Contain("TestCaseRunStatus.Deferred",
                "Deferred state check must exist");
            // Finished must return early
            source.Should().Contain("TestCaseRunStatus.Finished",
                "Finished state check must exist");

            // Both early returns must happen BEFORE the Register call
            var registerIdx = source.IndexOf("RunCancellationRegistry.Register(runGuidForCancel)", methodStart);
            var deferredReturnIdx = source.IndexOf("TestCaseRunStatus.Deferred", methodStart);
            var finishedReturnIdx = source.IndexOf("TestCaseRunStatus.Finished", methodStart);

            registerIdx.Should().BeGreaterThan(deferredReturnIdx,
                "Deferred early-return must be before Register (no orphan CTS)");
            registerIdx.Should().BeGreaterThan(finishedReturnIdx,
                "Finished early-return must be before Register (no orphan CTS)");
        }

        // ============================================================
        // Test K: CTS is pure in-memory (no DB writes)
        //   RunCancellationRegistry must NOT call any BLL/Service/Repository.
        //   This is the core contract: CTS doesn't affect RunHistory/RunResult.
        // ============================================================

        [Test]
        public void RunCancellationRegistry_Source_Must_Be_Pure_Memory_No_DB_Writes()
        {
            var registryPath = Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "RunCancellationRegistry.cs");
            File.Exists(registryPath).Should().BeTrue();
            var source = File.ReadAllText(registryPath);

            // Must use ConcurrentDictionary (in-memory)
            source.Should().Contain("ConcurrentDictionary<string, CancellationTokenSource>",
                "CTS must be backed by in-memory ConcurrentDictionary");

            // Must NOT reference any BLL/Service/Repository (no DB writes)
            source.Should().NotContain("BLL", "CTS must not touch BLL layer");
            source.Should().NotContain("Repository", "CTS must not touch Repository layer");
            source.Should().NotContain("SaveForm", "CTS must not call SaveForm");
            source.Should().NotContain("Insert", "CTS must not Insert to DB");
            source.Should().NotContain("Update", "CTS must not Update DB records");
            source.Should().NotContain("Delete", "CTS must not Delete from DB");
        }

        // ============================================================
        // Test L: CTS Register/Cancel/Release trio is symmetric
        //   Every Register call must have a matching Release in finally.
        //   Without Release, CTS leaks accumulate in the static dictionary.
        // ============================================================

        [Test]
        public void TryDirectRunOrchestratorAsync_Source_Register_And_Release_Count_Must_Match()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            var methodStart = source.IndexOf("private async Task TryDirectRunOrchestratorAsync(");
            methodStart.Should().BeGreaterOrEqualTo(0);

            // P-Fix-LockForward: the decision logic lives in
            // TryDirectRunOrchestratorCoreAsync (called by the wrapper after the
            // run-lock reservation), so the Register/Release pair must be counted
            // across the wrapper + Core region combined.
            var coreStart = source.IndexOf("private async Task<bool> TryDirectRunOrchestratorCoreAsync(", methodStart);
            coreStart.Should().BeGreaterOrEqualTo(0,
                "TryDirectRunOrchestratorCoreAsync must exist after the wrapper");

            var nextMethodStart = source.IndexOf("private async Task", coreStart + 50);
            if (nextMethodStart < 0)
                nextMethodStart = source.Length;

            var methodBody = source.Substring(methodStart, nextMethodStart - methodStart);

            var registerCount = methodBody.Split(new[] { "RunCancellationRegistry.Register(" }, StringSplitOptions.None).Length - 1;
            var releaseCount = methodBody.Split(new[] { "RunCancellationRegistry.Release(" }, StringSplitOptions.None).Length - 1;

            registerCount.Should().Be(1, "exactly one Register call in TryDirectRunOrchestratorAsync");
            releaseCount.Should().Be(1, "exactly one Release call (in finally) to match Register");
        }

        // ============================================================
        // Test M: CTS token must be passed to engine.ExecuteAsync (not just registered)
        //   If registered but not passed, Cancel signals CTS but Orchestrator
        //   never checks the token → Stop has no effect.
        // ============================================================

        [Test]
        public void ExecuteOrchestratorAsync_Source_Must_Pass_Token_To_Engine_ExecuteAsync()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // engine.ExecuteAsync call must include cancellationToken parameter
            source.Should().Contain("engine.ExecuteAsync(testCaseId, suiteId, environmentId, runMode:",
                "ExecuteOrchestratorAsync must call engine.ExecuteAsync with named parameters");
            source.Should().Contain("cancellationToken: cancellationToken",
                "cancellationToken must be passed to engine.ExecuteAsync");
        }

        // ============================================================
        // Test N: OrchestratorEngine.ExecuteAsync must propagate token to ExecuteCaseAsync
        //   This verifies the token flows all the way to the orchestrator core.
        // ============================================================

        [Test]
        public void OrchestratorEngine_Source_Must_Propagate_CancellationToken_To_Orchestrator()
        {
            var enginePath = Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "Orchestrator", "OrchestratorEngine.cs");
            File.Exists(enginePath).Should().BeTrue();
            var source = File.ReadAllText(enginePath);

            // ExecuteAsync must accept CancellationToken
            source.Should().Contain("CancellationToken cancellationToken = default",
                "ExecuteAsync must accept CancellationToken parameter");

            // Must pass to ExecuteCaseAsync
            source.Should().Contain("ExecuteCaseAsync(inputs, tc.ProjectId, cancellationToken)",
                "ExecuteAsync must propagate token to ExecuteCaseAsync");
        }

        // ============================================================
        // Test O: CancelRunTestcase must use RunHistory.RunGuid for Cancel
        //   This is the Stop button entry point — verifies it reads RunGuid
        //   from DB (same RunGuid that DirectRun registered with).
        // ============================================================

        [Test]
        public void CancelRunTestcase_Source_Must_Use_RunHistory_RunGuid_For_Cancel()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            // CancelRunTestcase must query RunHistory and use its RunGuid
            var cancelMethodIdx = source.IndexOf("CancelRunTestcase");
            cancelMethodIdx.Should().BeGreaterOrEqualTo(0, "CancelRunTestcase method must exist");

            source.Should().Contain("runGuidToCancel = testCaseEntity.Data.RunGuid",
                "Cancel must read RunGuid from RunHistory loaded by triple query");
            source.Should().Contain("RunCancellationRegistry.Cancel(runGuidToCancel)",
                "Cancel must call RunCancellationRegistry.Cancel with RunHistory's RunGuid");
        }
    }
}
