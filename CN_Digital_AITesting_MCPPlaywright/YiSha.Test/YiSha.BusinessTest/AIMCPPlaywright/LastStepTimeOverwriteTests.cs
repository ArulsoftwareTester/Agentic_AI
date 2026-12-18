using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-LastStepTimeOverwrite (root fix, 2026-08-31): unit tests for the
    /// single choke-point heartbeat guard.
    ///
    /// Root cause: CommitTrans -> DbContextExtension.SetEntityDefaultValue fills
    /// unset DateTime? properties with epoch-0 (GlobalConstant.DefaultTime =
    /// 1970-01-01) on INSERT and mutates the in-memory instance. SaveForm persists
    /// updates via UpdateAllField (full-row overwrite), so any later save of that
    /// instance clobbers the live per-step heartbeat written by
    /// UpdateLastStepTimeAsync. The first fix attempt backfilled the entity at
    /// every completion-save call site (5 patches) — but the workflow/harness
    /// path finalizes through UpdateTestCaseRunResultToBatchDetailJob (4+ more
    /// SaveForm sites), proving per-caller patches never converge.
    ///
    /// Unified fix (2 changes, no per-caller patches):
    /// 1. Service.SaveForm update path calls ProtectHeartbeatBeforeUpdateAsync:
    ///    epoch-0 incoming value never overwrites the DB heartbeat; null (explicit
    ///    rerun reset) passes through; a real timestamp passes through.
    /// 2. UpdateTestCaseRunResultToBatchDetailJob derives the heartbeat for the
    ///    workflow path from the latest TestCaseRunResult row, so both execution
    ///    paths maintain the same progress signal.
    ///
    /// Test approach (mirrors LastStepTimeFinishedGuardTests): the service hits a
    /// real DB via RepositoryFactory (no mockable seam), so the contract is verified
    /// via source-scan tests on the method bodies and call sites.
    /// </summary>
    [TestFixture]
    public class LastStepTimeOverwriteTests
    {
        // Repo root: .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0 -> 5 levels up
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string ServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service",
                "AIMCPPlaywright", "TestCaseRunHistoryEntityService.cs");

        private static string BLLPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "TestCaseRunHistoryEntityBLL.cs");

        private static string ClosedLoopJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob",
                "AIMCPPlaywright", "UpdateTestCaseRunResultToBatchDetailJob.cs");

        private static string ResultServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "Orchestrator", "OrchestratorResultService.cs");

        private static string OrchestratorPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "Orchestrator", "CaseExecutionOrchestrator.cs");

        private static string EnginePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "Orchestrator", "OrchestratorEngine.cs");

        #region Service — choke-point guard contract

        [Test]
        public void SaveForm_Update_Path_Should_Invoke_The_Guard()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var saveBody = ExtractMethodBody(File.ReadAllText(ServicePath),
                "public async Task SaveForm(TestCaseRunHistoryEntity entity)");

            saveBody.Should().Contain("ProtectHeartbeatBeforeUpdateAsync",
                "the update branch of SaveForm must guard the heartbeat before " +
                "UpdateAllField overwrites the whole row");
            saveBody.Should().Contain("UpdateAllField",
                "SaveForm persists updates via full-row overwrite — this is what " +
                "makes the guard necessary");
        }

        [Test]
        public void Guard_Should_Protect_Null_Like_Epoch0()
        {
            var guardBody = ExtractMethodBody(File.ReadAllText(ServicePath),
                "private async Task ProtectHeartbeatBeforeUpdateAsync(");

            // P-Fix-NullHeartbeat (2026-09-01): NULL must be protected exactly like
            // epoch-0. Evidence: batch run 2026-09-01 05:46, the closed-loop job wrote
            // the heartbeat via UpdateLastStepTimeAsync then finalized via SaveForm with
            // a stale entity carrying LastStepTime=NULL — 10/10 finished rows lost the
            // live heartbeat to a NULL full-row overwrite. The guard must therefore NOT
            // return early on NULL; the only early return is for a real timestamp.
            guardBody.Should().NotContain("if (!entity.LastStepTime.HasValue) return;",
                "an early return on NULL let the closed-loop job's stale finalize entity " +
                "clobber the live heartbeat to NULL on 10/10 finished rows (2026-09-01)");
            guardBody.Should().Contain(
                "if (entity.LastStepTime.HasValue && entity.LastStepTime.Value > GlobalConstant.DefaultTime) return;",
                "only a real timestamp may pass through unchanged — NULL and epoch-0 both " +
                "mean 'never set' and must be backfilled from the DB heartbeat");
        }

        [Test]
        public void Guard_Should_Pass_Through_Real_Timestamps()
        {
            var guardBody = ExtractMethodBody(File.ReadAllText(ServicePath),
                "private async Task ProtectHeartbeatBeforeUpdateAsync(");

            guardBody.Should().Contain("GlobalConstant.DefaultTime",
                "the epoch-0 sentinel written by SetEntityDefaultValue must be the " +
                "only blocked incoming value; anything newer is a real heartbeat/timestamp");
        }

        [Test]
        public void Guard_Should_Backfill_Only_Plausible_Db_Heartbeats()
        {
            var guardBody = ExtractMethodBody(File.ReadAllText(ServicePath),
                "private async Task ProtectHeartbeatBeforeUpdateAsync(");

            guardBody.Should().Contain("GetLastStepTimeAsync",
                "the guard must read the persisted heartbeat from the service layer");
            guardBody.Should().Contain("dbHeartbeat.Value > GlobalConstant.DefaultTime",
                "only a plausible DB heartbeat may be backfilled — an epoch-0 DB row " +
                "must not replace the (equally empty) incoming value");
        }

        [Test]
        public void Service_Should_Expose_GetLastStepTimeAsync()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var source = File.ReadAllText(ServicePath);

            source.Should().Contain("public async Task<DateTime?> GetLastStepTimeAsync(string runGuid)",
                "the service must expose the heartbeat read used by the guard");
        }

        #endregion

        #region Workflow path — heartbeat consistency

        [Test]
        public void ClosedLoopJob_Should_Derive_Heartbeat_From_Latest_RunResult()
        {
            File.Exists(ClosedLoopJobPath).Should().BeTrue();
            var source = File.ReadAllText(ClosedLoopJobPath);

            source.Should().Contain("P-Fix-WorkflowHeartbeat",
                "the workflow/harness path must maintain the LastStepTime heartbeat, " +
                "not only the orchestrator direct-run path");
            source.Should().Contain("UpdateLastStepTimeAsync(item.RunGuid, latestStepTime)",
                "the job must write the derived heartbeat through the guarded " +
                "UpdateLastStepTimeAsync (Finished rows are refused atomically)");
        }

        #endregion

        #region No per-caller patches remain

        [Test]
        public void No_SyncLastStepTimeFromDbAsync_Patches_Should_Remain()
        {
            // The per-caller backfill approach was replaced by the single
            // choke-point guard — no patched call sites may remain in any
            // completion-save path.
            foreach (var path in new[] { BLLPath, ResultServicePath, OrchestratorPath, EnginePath })
            {
                File.Exists(path).Should().BeTrue();
                File.ReadAllText(path).Should().NotContain("SyncLastStepTimeFromDbAsync",
                    $"per-caller heartbeat patches were replaced by the SaveForm choke-point " +
                    $"guard — {Path.GetFileName(path)} must not keep the old patch");
            }
        }

        #endregion

        #region Helpers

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
