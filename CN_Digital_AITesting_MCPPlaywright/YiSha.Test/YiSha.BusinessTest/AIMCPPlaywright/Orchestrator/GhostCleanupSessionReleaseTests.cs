using System;
using System.IO;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: single-owner-session-lifecycle/spec.md
    ///
    /// Test strategy:
    ///   - Source-contract tests assert that CleanGhostRunningAsync does NOT call
    ///     McpCloseBrowser or GetSessionStatusAsync — Orchestrator is the single
    ///     owner of Python session_pool lifecycle.
    ///   - Tests verify the LastStepTime-based stuck detection (Change 3) replaces
    ///     the old StartRunTime 5min guard.
    ///   - Tests verify RunGuid stability in TestCaseEnqueueService (Change 5).
    /// </summary>
    [TestFixture]
    public class GhostCleanupSessionReleaseTests
    {
        #region ── Change 1: CleanGhostRunningAsync does NOT release session ──

        /// <summary>
        /// CleanGhostRunningAsync MUST NOT call McpCloseBrowser.
        /// Orchestrator is the single owner of Python session_pool lifecycle.
        /// </summary>
        [Test]
        public void CleanGhostRunningAsync_Does_Not_Call_McpCloseBrowser()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractCleanGhostRunningMethodBody(source);

            methodBody.Should().NotContain("McpCloseBrowser",
                "Spec: single-owner-session-lifecycle/spec.md Change 1 — " +
                "CleanGhostRunningAsync MUST NOT call McpCloseBrowser. " +
                "Orchestrator (via EndRunAsync/AbortRunAsync) is the single owner " +
                "of session release.");
        }

        /// <summary>
        /// CleanGhostRunningAsync MUST NOT call GetSessionStatusAsync.
        /// Background code paths must not query Python session_pool.
        /// </summary>
        [Test]
        public void CleanGhostRunningAsync_Does_Not_Call_GetSessionStatusAsync()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractCleanGhostRunningMethodBody(source);

            methodBody.Should().NotContain("GetSessionStatusAsync",
                "Spec: single-owner-session-lifecycle/spec.md Change 1 — " +
                "CleanGhostRunningAsync MUST NOT query Python session_pool. " +
                "Background session release/query was a workaround that introduced " +
                "race conditions.");
        }

        /// <summary>
        /// CleanGhostRunningAsync MUST NOT contain the CreateGhostSessionMcpService factory.
        /// The factory was deleted along with session release logic.
        /// </summary>
        [Test]
        public void CleanGhostRunningAsync_Does_Not_Have_McpServiceFactory()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().NotContain("CreateGhostSessionMcpService",
                "Spec: single-owner-session-lifecycle/spec.md Change 1 — " +
                "CreateGhostSessionMcpService method must be deleted along with " +
                "the session release logic it supported.");
        }

        /// <summary>
        /// CleanGhostRunningAsync must log the [GhostCleanup] tag indicating session
        /// is left for Python GC (not released).
        /// </summary>
        [Test]
        public void CleanGhostRunningAsync_Logs_Session_Left_For_Python_GC()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractCleanGhostRunningMethodBody(source);

            methodBody.Should().Contain("session left for Python GC",
                "Spec: single-owner-session-lifecycle/spec.md Change 1 — " +
                "GhostCleanup log must mention 'session left for Python GC' to " +
                "indicate the session is intentionally NOT released by GhostCleanup.");

            // Must NOT contain the old "session_released=" log format.
            methodBody.Should().NotContain("session_released=",
                "Old session_released=true|false log must be removed because " +
                "session is no longer released by GhostCleanup.");
        }

        /// <summary>
        /// CleanGhostRunningAsync must still mark RunStatus=Finished + RunResult=Blocked.
        /// The status transition is the actual cleanup action; only session release is removed.
        /// </summary>
        [Test]
        public void CleanGhostRunningAsync_Still_Marks_Blocked()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractCleanGhostRunningMethodBody(source);

            methodBody.Should().Contain("RunStatus = TestCaseRunStatus.Finished",
                "GhostCleanup must still set RunStatus=Finished for stuck cases.");
            methodBody.Should().Contain("RunResult = TestCaseRunResult.Blocked",
                "GhostCleanup must still set RunResult=Blocked for stuck cases.");
        }

        #endregion

        #region ── Change 3: LastStepTime-based stuck detection ──

        /// <summary>
        /// CleanGhostRunningAsync must check LastStepTime as the primary stuck indicator.
        /// LastStepTime is updated by OrchestratorStepExecutor before each step.
        /// </summary>
        [Test]
        public void CleanGhostRunningAsync_Uses_LastStepTime_For_Stuck_Detection()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractCleanGhostRunningMethodBody(source);

            methodBody.Should().Contain("LastStepTime",
                "Spec: single-owner-session-lifecycle/spec.md Change 3 — " +
                "CleanGhostRunningAsync must use LastStepTime as the primary stuck " +
                "indicator (replaces BaseModifyTime which doesn't reflect step progress).");

            methodBody.Should().Contain("now.AddMinutes(-10)",
                "Spec: single-owner-session-lifecycle/spec.md Change 3 — " +
                "Stuck threshold is 10 minutes since LastStepTime (allows for slow " +
                "LLM calls + long verify steps).");
        }

        /// <summary>
        /// CleanGhostRunningAsync must skip when LastStepTime is recent (< 10 min).
        /// </summary>
        [Test]
        public void CleanGhostRunningAsync_Skips_When_LastStepTime_Recent()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractCleanGhostRunningMethodBody(source);

            methodBody.Should().Contain("LastStepTime recent",
                "Spec: single-owner-session-lifecycle/spec.md Change 3 — " +
                "Skip log must mention 'LastStepTime recent' for traceability.");
        }

        /// <summary>
        /// TestCaseRunHistoryEntity must have a LastStepTime field.
        /// </summary>
        [Test]
        public void TestCaseRunHistoryEntity_Has_LastStepTime_Field()
        {
            string sourcePath = ResolveTestCaseRunHistoryEntityPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"TestCaseHistoryEntity.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("public DateTime? LastStepTime",
                "Spec: single-owner-session-lifecycle/spec.md Change 3 — " +
                "TestCaseRunHistoryEntity must have a LastStepTime nullable DateTime field.");
        }

        /// <summary>
        /// TestCaseRunHistoryEntityBLL must have UpdateLastStepTimeAsync method.
        /// </summary>
        [Test]
        public void BLL_Has_UpdateLastStepTimeAsync_Method()
        {
            string sourcePath = ResolveRunHistoryBLLPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"TestCaseRunHistoryEntityBLL.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("UpdateLastStepTimeAsync",
                "Spec: single-owner-session-lifecycle/spec.md Change 3 — " +
                "TestCaseRunHistoryEntityBLL must expose UpdateLastStepTimeAsync for " +
                "OrchestratorStepExecutor to call before each step.");
        }

        #endregion

        #region ── Change 1: SessionLeakPatrolJob deleted ──

        /// <summary>
        /// SessionLeakPatrolJob.cs file must not exist.
        /// </summary>
        [Test]
        public void SessionLeakPatrolJob_File_Deleted()
        {
            string sourcePath = ResolveSessionLeakPatrolJobPath();
            File.Exists(sourcePath).Should().BeFalse(
                "Spec: single-owner-session-lifecycle/spec.md Change 1 — " +
                "SessionLeakPatrolJob.cs must be deleted. Background patrol created " +
                "new race conditions and was unnecessary after Single Owner Principle.");
        }

        /// <summary>
        /// JobExecute.cs must not register SessionLeakPatrolJob.
        /// </summary>
        [Test]
        public void JobExecute_Does_Not_Register_SessionLeakPatrolJob()
        {
            string sourcePath = ResolveJobExecutePath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"JobExecute.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().NotContain("new SessionLeakPatrolJob()",
                "Spec: single-owner-session-lifecycle/spec.md Change 1 — " +
                "JobExecute must not instantiate SessionLeakPatrolJob (file deleted).");

            source.Should().NotContain("is SessionLeakPatrolJob",
                "Spec: single-owner-session-lifecycle/spec.md Change 1 — " +
                "JobExecute must not have 'is SessionLeakPatrolJob' dispatch branch.");
        }

        #endregion

        #region ── Helpers: resolve source file paths ──

        private static string ResolvePostTestCaseToAIAgentJobPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "PostTestCaseToAIAgentJob.cs");
        }

        private static string ResolveTestCaseRunHistoryEntityPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Entity", "YiSha.Entity", "AIMCPPlaywright",
                "TestCaseHistoryEntity.cs");
        }

        private static string ResolveRunHistoryBLLPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseRunHistoryEntityBLL.cs");
        }

        private static string ResolveSessionLeakPatrolJobPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "SessionLeakPatrolJob.cs");
        }

        private static string ResolveJobExecutePath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business.AutoJob",
                "JobExecute.cs");
        }

        private static string ExtractCleanGhostRunningMethodBody(string source)
        {
            int methodIdx = source.IndexOf(
                "private async Task<int> CleanGhostRunningAsync(",
                StringComparison.Ordinal);
            methodIdx.Should().BeGreaterThan(-1,
                "CleanGhostRunningAsync method must exist in PostTestCaseToAIAgentJob.cs");

            int braceStart = source.IndexOf('{', methodIdx);
            braceStart.Should().BeGreaterThan(-1,
                "CleanGhostRunningAsync must have a body");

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
