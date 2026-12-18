using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-StartRunTimeEpoch0 (2026-08-31): tests for the StartRunTime epoch-0 bug.
    ///
    /// Root cause (DB evidence, AIMCPPlaywrightV2_prod): roughly half of Finished rows
    /// (RunStatus=3) had StartRunTime='1970-01-01' while EndRunTime was a real 2026
    /// timestamp. The epoch sentinel originates from the enqueue INSERT: EF's
    /// DbContextExtension.SetEntityDefaultValue fills null DateTime? properties with
    /// GlobalConstant.DefaultTime (1970-01-01) for EntityState.Added entities. Launch
    /// paths that persisted RunStatus=Running without writing StartRunTime then kept
    /// that sentinel in the DB, and the AutoJob's stale in-memory copy (epoch loaded
    /// before launch) was saved back by guard/failure paths — overwriting the real
    /// StartRunTime the engine had already written.
    ///
    /// Fix under test: every persistence that flips RunStatus to Running must also
    /// carry a real StartRunTime (set DateTime.Now only when null or epoch — never
    /// overwrite a real start time; heartbeat-style saves stay untouched).
    ///
    /// Test approach (mirrors LiveBatchSweepTests): source-scan assertions verify the
    /// wiring in the real production files; an entity-level test validates the
    /// epoch-sentinel detection predicate used by the guards.
    /// </summary>
    [TestFixture]
    public class StartRunTimeEpoch0Tests
    {
        // Repo root: .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0 -> 5 levels up
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string PostTestCaseToAIAgentJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob",
                "AIMCPPlaywright", "PostTestCaseToAIAgentJob.cs");

        private static string OrchestratorEnginePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "Orchestrator", "OrchestratorEngine.cs");

        private static string OrchestratorResultServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "Orchestrator", "OrchestratorResultService.cs");

        private static string TestCaseControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi",
                "Controllers", "TestCaseController.cs");

        private static readonly DateTime RealStartTime =
            new DateTime(2026, 8, 31, 10, 30, 0);

        #region Epoch-sentinel detection — behavior

        [Test]
        public void EpochSentinel_Null_StartRunTime_MatchesGuardPredicate()
        {
            var entity = new TestCaseRunHistoryEntity
            {
                RunStatus = TestCaseRunStatus.Running,
                StartRunTime = null
            };

            // The guard predicate used by all fixed paths: null counts as "not really started".
            bool needsRepair = !entity.StartRunTime.HasValue
                || entity.StartRunTime == GlobalConstant.DefaultTime;

            needsRepair.Should().BeTrue("null StartRunTime must be treated as not-started and repaired at launch");
        }

        [Test]
        public void EpochSentinel_1970_StartRunTime_MatchesGuardPredicate()
        {
            // The exact value EF's SetEntityDefaultValue writes on Insert for null DateTime?.
            var entity = new TestCaseRunHistoryEntity
            {
                RunStatus = TestCaseRunStatus.Running,
                StartRunTime = new DateTime(1970, 1, 1, 0, 0, 0)
            };

            bool needsRepair = !entity.StartRunTime.HasValue
                || entity.StartRunTime == GlobalConstant.DefaultTime;

            needsRepair.Should().BeTrue("the 1970-01-01 sentinel must be detected (HasValue==true, so a null-only guard misses it)");
        }

        [Test]
        public void EpochSentinel_RealStartTime_DoesNotMatchGuardPredicate()
        {
            var entity = new TestCaseRunHistoryEntity
            {
                RunStatus = TestCaseRunStatus.Running,
                StartRunTime = RealStartTime
            };

            bool needsRepair = !entity.StartRunTime.HasValue
                || entity.StartRunTime == GlobalConstant.DefaultTime;

            needsRepair.Should().BeFalse("a real start time must never be overwritten by heartbeat-style saves");
        }

        [Test]
        public void GlobalConstant_DefaultTime_IsEpochMidnight()
        {
            GlobalConstant.DefaultTime.Should().Be(new DateTime(1970, 1, 1, 0, 0, 0),
                "the sentinel written by DbContextExtension.SetEntityDefaultValue must stay detectable");
        }

        #endregion

        #region AutoJob guard paths — source scan

        [Test]
        public void AutoJob_GuardSaves_WithRunning_MustAlsoWriteStartRunTime()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            // Both "skip duplicate execution" guards flip RunStatus to Running on the
            // stale AutoJob object and persist it via SaveForm — each must repair the
            // epoch/null StartRunTime in the SAME persistence, otherwise the DB keeps
            // StartRunTime=1970-01-01 together with Running.
            const string runningAssign = "needToRunTestCase.Data.RunStatus = TestCaseRunStatus.Running;";
            const string saveCall = "await testCaseRunHistoryEntityBLL.SaveForm(needToRunTestCase.Data);";

            int occurrences = CountOccurrences(source, runningAssign);
            occurrences.Should().Be(2, "exactly the two duplicate-execution guards set Running on the AutoJob object");

            int searchFrom = 0;
            for (int i = 0; i < occurrences; i++)
            {
                int runningIdx = source.IndexOf(runningAssign, searchFrom, StringComparison.Ordinal);
                int saveIdx = source.IndexOf(saveCall, runningIdx, StringComparison.Ordinal);

                runningIdx.Should().BeGreaterThan(-1);
                saveIdx.Should().BeGreaterThan(runningIdx, "each guard persists via SaveForm right after setting Running");

                string guardWindow = source.Substring(runningIdx, saveIdx - runningIdx);
                guardWindow.Should().Contain("needToRunTestCase.Data.StartRunTime = DateTime.Now;",
                    "guard #{0} must set a real StartRunTime before persisting Running", i + 1);
                guardWindow.Should().Contain("needToRunTestCase.Data.StartRunTime == GlobalConstant.DefaultTime",
                    "guard #{0} must treat the epoch sentinel as not-started", i + 1);
                guardWindow.Should().Contain("!needToRunTestCase.Data.StartRunTime.HasValue",
                    "guard #{0} must also cover the null case (re-enqueued rows)", i + 1);

                searchFrom = saveIdx + saveCall.Length;
            }
        }

        [Test]
        public void ExecuteViaOrchestrator_PreLaunchGuard_MustCoverEpochSentinel()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            // The P-Fix-StartRunTime pre-launch guard previously only checked !HasValue,
            // so the epoch sentinel (HasValue==true) slipped through and the failure-path
            // SaveForm later wrote the stale epoch back over the engine's real value.
            // This is the root cause of Finished rows with StartRunTime=1970-01-01
            // but a real EndRunTime.
            source.Should().Contain("runHistory.StartRunTime == GlobalConstant.DefaultTime",
                "the pre-launch guard must treat the epoch sentinel as not-started");
            source.Should().Contain("P-Fix-StartRunTimeEpoch0 (2026-08-31)",
                "the fix must be annotated with the P-Fix marker");
        }

        #endregion

        #region Recording -> Running reset — source scan

        [Test]
        public void ResultService_RecordingReset_MustAlsoWriteStartRunTime()
        {
            File.Exists(OrchestratorResultServicePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorResultServicePath);

            const string runningAssign = "runHistory.Data.RunStatus = TestCaseRunStatus.Running;";
            const string saveCall = "await _runHistoryBll.SaveForm(runHistory.Data);";

            // ResetRecordingStatusAsync flips Recording back to Running — the only
            // Running transition in this file.
            int runningIdx = source.IndexOf(runningAssign, StringComparison.Ordinal);
            runningIdx.Should().BeGreaterThan(-1, "ResetRecordingStatusAsync must reset Recording to Running");
            int saveIdx = source.IndexOf(saveCall, runningIdx, StringComparison.Ordinal);
            saveIdx.Should().BeGreaterThan(runningIdx, "the reset must be persisted via SaveForm");

            string guardWindow = source.Substring(runningIdx, saveIdx - runningIdx);
            guardWindow.Should().Contain("runHistory.Data.StartRunTime = DateTime.Now;",
                "the Recording->Running persistence must also carry a real StartRunTime");
            guardWindow.Should().Contain("runHistory.Data.StartRunTime == GlobalConstant.DefaultTime",
                "the epoch sentinel must be repaired here too (legacy rows)");
            guardWindow.Should().Contain("!runHistory.Data.StartRunTime.HasValue",
                "the null case must be covered as well");
        }

        #endregion

        #region Launch paths regression — source scan

        [Test]
        public void OrchestratorEngine_ReusePath_MustSetStartRunWithRunning()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            const string runningAssign = "runHistory.RunStatus = TestCaseRunStatus.Running;";

            int runningIdx = source.IndexOf(runningAssign, StringComparison.Ordinal);
            runningIdx.Should().BeGreaterThan(-1, "engine reuse path must transition to Running");

            // The StartRunTime write must be adjacent (same persistence block).
            string window = source.Substring(runningIdx, 200);
            window.Should().Contain("runHistory.StartRunTime = DateTime.Now;",
                "engine reuse path must set StartRunTime together with Running (regression guard)");
        }

        [Test]
        public void OrchestratorEngine_NewRowPath_MustSetStartRunWithRunning()
        {
            File.Exists(OrchestratorEnginePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorEnginePath);

            // Object-initializer path for new rows: both fields must be initialized.
            source.Should().Contain("StartRunTime = DateTime.Now,",
                "new RunHistory rows must be created with a real StartRunTime");
            int startIdx = source.IndexOf("StartRunTime = DateTime.Now,", StringComparison.Ordinal);
            int runningIdx = source.IndexOf("RunStatus = TestCaseRunStatus.Running,", startIdx, StringComparison.Ordinal);
            runningIdx.Should().BeGreaterThan(-1,
                "RunStatus=Running and StartRunTime must be set in the same object initializer");
        }

        [Test]
        public void DirectRun_Path_MustSetStartRunWithRunning()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseControllerPath);

            const string runningAssign = "runHistory.Data.RunStatus = TestCaseRunStatus.Running;";

            int runningIdx = source.IndexOf(runningAssign, StringComparison.Ordinal);
            runningIdx.Should().BeGreaterThan(-1, "DirectRun path must transition to Running");

            string window = source.Substring(runningIdx, 200);
            window.Should().Contain("runHistory.Data.StartRunTime = DateTime.Now;",
                "DirectRun launch must set StartRunTime together with Running (P0 regression guard)");
        }

        #endregion

        private static int CountOccurrences(string source, string value)
        {
            int count = 0, idx = 0;
            while ((idx = source.IndexOf(value, idx, StringComparison.Ordinal)) >= 0)
            {
                count++;
                idx += value.Length;
            }
            return count;
        }
    }
}
