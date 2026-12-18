using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-QueueListSilentFinalize (2026-09-01):
    /// Static-source assertions enforcing that GetTestCaseQueueList — a READ/display
    /// API polled by the frontend every few seconds — never writes terminal state
    /// (RunStatus=Finished / EndRunTime) to TestCaseRunHistoryEntity.
    ///
    /// DB evidence (runGuid=779a4477, 2026-09-01 00:25): the old "auto-correct"
    /// block finalized a LIVE run as Failure 4s after start, because the orchestrator
    /// marks the row Running ~25s before CurrentRunning is written (harness standardize
    /// window). All subsequent per-step heartbeats were rejected by the Finished guard
    /// → LastStepTime=epoch-0 on the final row, EndRunTime later overwritten by the
    /// real completion.
    ///
    /// Ownership contract: zombie Running rows (no CurrentRunning) are cleaned ONLY by
    ///   - PostTestCaseToAIAgentJob.ZombieCleanup (started+timeout)
    ///   - UpdateTestCaseRunResultToBatchDetailJob zombie path (CurrentRunning >5min)
    ///   - StartupConsistencyCheckService (restart orphans)
    /// A display API filters them out of the queue list but must not touch the DB.
    ///
    /// Source-scan pattern (same as LastStepTimeOverwriteTests) because the controller
    /// depends on DB/DI and cannot be exercised without a live environment.
    /// </summary>
    [TestFixture]
    public class QueueListDisplayReadonlyTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string ControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        private const string QueueListSignature =
            "public async Task<TData<List<TestCaseModel>>> GetTestCaseQueueList(string projectId)";

        [Test]
        public void QueueList_Must_Not_Write_Terminal_State()
        {
            File.Exists(ControllerPath).Should().BeTrue();
            var body = ExtractMethodBody(File.ReadAllText(ControllerPath), QueueListSignature);

            body.Should().NotContain("RunStatus = TestCaseRunStatus.Finished",
                "a display API must never finalize a run — terminal state belongs to " +
                "the execution chain (Orchestrator/closed-loop/zombie owners)");
            body.Should().NotContain("RunResult = TestCaseRunResult.Failure",
                "a display API must never mark a run as Failure");
            body.Should().NotContain("EndRunTime = now",
                "a display API must never stamp EndRunTime — this produced the premature " +
                "Finished rows (evidence: runGuid=779a4477, finalized 4s after start)");
            body.Should().NotContain("EndRunTime = DateTime.Now",
                "a display API must never stamp EndRunTime (any variant)");
        }

        [Test]
        public void QueueList_Must_Not_Save_RunHistory()
        {
            var body = ExtractMethodBody(File.ReadAllText(ControllerPath), QueueListSignature);

            body.Should().NotContain("SaveForm",
                "GetTestCaseQueueList must be read-only: no RunHistory persistence. " +
                "Zombie cleanup is owned by dedicated jobs, not by a polling GET.");
        }

        [Test]
        public void QueueList_Should_Keep_Display_Only_Filter_For_Stale_Running()
        {
            var body = ExtractMethodBody(File.ReadAllText(ControllerPath), QueueListSignature);

            // Stale Running rows (no CurrentRunning) are hidden from display only.
            body.Should().Contain("currentRunningSet.Contains((h.TestCaseId, h.EnvironmentId))",
                "stale Running rows must still be filtered OUT of the display list " +
                "(without any DB write)");
        }

        [Test]
        public void QueueList_Should_Document_The_Readonly_Contract()
        {
            var body = ExtractMethodBody(File.ReadAllText(ControllerPath), QueueListSignature);

            body.Should().Contain("P-Fix-QueueListSilentFinalize",
                "the fix marker must remain so future readers know why the write was removed");
            body.Should().Contain("display API must never write terminal state",
                "the ownership contract comment must remain in place");
        }

        #region helpers

        private static string ExtractMethodBody(string source, string methodSignature)
        {
            int methodIdx = source.IndexOf(methodSignature, StringComparison.Ordinal);
            methodIdx.Should().BeGreaterThan(-1,
                $"method {methodSignature} must exist in the source file");

            int braceStart = source.IndexOf('{', methodIdx);
            braceStart.Should().BeGreaterThan(-1, "the method must have a body");

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            return source.Substring(methodIdx, i - methodIdx);
        }

        #endregion
    }
}
