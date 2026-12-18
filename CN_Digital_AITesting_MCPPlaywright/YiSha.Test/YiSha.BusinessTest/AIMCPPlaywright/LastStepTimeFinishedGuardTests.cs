using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-LastStepTimeFinishedGuard (2026-08-31): Unit tests for the Finished-state guard
    /// on the LastStepTime heartbeat update.
    ///
    /// Root cause: the per-step heartbeat (OrchestratorStepExecutor → BLL.UpdateLastStepTimeAsync
    /// → Service.UpdateLastStepTimeAsync) fires concurrently with the case-completion save and can
    /// land AFTER the row was already persisted as Finished (RunStatus=3). The old raw UPDATE
    /// matched by RunGuid only, so a late heartbeat wrote LastStepTime > EndRunTime into a
    /// terminal row.
    ///
    /// Test approach (mirrors LiveBatchSweepTests / GhostCleanupSessionReleaseTests):
    ///   - The service method hits a real DB via RepositoryFactory (no mockable seam), so the
    ///     WHERE-clause contract is verified via source-scan tests on the method body.
    ///   - An enum-level test pins TestCaseRunStatus.Finished = 3, the value the guard's SQL
    ///     semantics assume.
    /// </summary>
    [TestFixture]
    public class LastStepTimeFinishedGuardTests
    {
        // Repo root: .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0 -> 5 levels up
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string ServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service",
                "AIMCPPlaywright", "TestCaseRunHistoryEntityService.cs");

        #region Source-scan — guard in the UPDATE WHERE clause

        [Test]
        public void UpdateLastStepTimeAsync_Should_Refuse_Update_On_Finished_Rows()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var methodBody = ExtractUpdateLastStepTimeMethodBody(File.ReadAllText(ServicePath));

            // Single atomic guarded UPDATE: RunGuid must still be the row selector ...
            methodBody.Should().Contain("WHERE RunGuid = @RunGuid AND RunStatus <> @FinishedStatus",
                "the heartbeat UPDATE must refuse rows already persisted as Finished (RunStatus=3) " +
                "so a late heartbeat cannot leave LastStepTime > EndRunTime on a terminal row");

            // ... and the Finished status must be bound from the enum, not a magic number
            methodBody.Should().Contain("new SqlParameter(\"@FinishedStatus\", (int)TestCaseRunStatus.Finished)",
                "the guard value must come from TestCaseRunStatus.Finished so enum changes stay in sync");
        }

        [Test]
        public void UpdateLastStepTimeAsync_Should_Keep_Original_Heartbeat_Update_Shape()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var methodBody = ExtractUpdateLastStepTimeMethodBody(File.ReadAllText(ServicePath));

            methodBody.Should().Contain("SET LastStepTime = @LastStepTime",
                "the guard must not change the partial-update shape (only LastStepTime is written)");
            methodBody.Should().Contain("new SqlParameter(\"@RunGuid\", runGuid)",
                "the RunGuid binding must be preserved");
        }

        [Test]
        public void UpdateLastStepTimeAsync_Should_Log_Rejected_Heartbeat_At_Debug_Level()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var methodBody = ExtractUpdateLastStepTimeMethodBody(File.ReadAllText(ServicePath));

            // Rejection must be observable but not noisy → Debug level, includes runGuid
            methodBody.Should().Contain("LogHelper.Debug",
                "a rejected late heartbeat must be logged at Debug level (observable, not noisy)");
            methodBody.Should().Contain("late heartbeat rejected",
                "the rejection log message must state what happened");
            methodBody.Should().Contain("runGuid={runGuid}",
                "the rejection log must include the runGuid for traceability");
            methodBody.Should().NotContain("LogHelper.Warn",
                "a rejected heartbeat is an expected race outcome, not a warning-level condition");
        }

        [Test]
        public void Service_Raw_Sql_LastStepTime_Writers_Must_All_Be_Guarded()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var source = File.ReadAllText(ServicePath);

            // Every raw SQL that writes LastStepTime must carry the Finished guard.
            int searchFrom = 0;
            int writes = 0;
            while (true)
            {
                int idx = source.IndexOf("SET LastStepTime", searchFrom, StringComparison.Ordinal);
                if (idx < 0) break;
                writes++;

                string statement = source.Substring(idx, Math.Min(400, source.Length - idx));
                statement.Should().Contain("RunStatus <> @FinishedStatus",
                    "every raw SQL writer of LastStepTime must refuse Finished rows " +
                    "(P-Fix-LastStepTimeFinishedGuard)");

                searchFrom = idx + 1;
            }
            writes.Should().BeGreaterOrEqualTo(1,
                "the guarded heartbeat UPDATE must exist in the service source");
        }

        #endregion

        #region Enum-level — guard value contract

        [Test]
        public void TestCaseRunStatus_Finished_Should_Be_Value_3()
        {
            ((int)TestCaseRunStatus.Finished).Should().Be(3,
                "the guard SQL excludes RunStatus=3; renumbering the enum would silently " +
                "change which rows the heartbeat refuses to touch");
        }

        #endregion

        #region Helpers

        private static string ExtractUpdateLastStepTimeMethodBody(string source)
        {
            int methodIdx = source.IndexOf(
                "public async Task<int> UpdateLastStepTimeAsync(",
                StringComparison.Ordinal);
            methodIdx.Should().BeGreaterThan(-1,
                "UpdateLastStepTimeAsync method must exist in TestCaseRunHistoryEntityService.cs");

            int braceStart = source.IndexOf('{', methodIdx);
            braceStart.Should().BeGreaterThan(-1,
                "UpdateLastStepTimeAsync must have a body");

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
