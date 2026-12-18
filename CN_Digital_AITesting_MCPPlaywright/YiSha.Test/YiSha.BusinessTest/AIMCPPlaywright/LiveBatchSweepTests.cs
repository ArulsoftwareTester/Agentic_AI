using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-LiveBatchSweep (2026-08-31): Unit tests for batch-liveness-aware sweeping.
    ///
    /// Root cause (DB evidence, batch 8d794698): MarkStaleNoStartAsBlockedAsync used an
    /// absolute 60-min NoStart timeout to detect "interrupted enqueue orphans". In a large
    /// batch (800+ cases, 3 slots, ~2min/case) the queue tail structurally waits 8+ hours
    /// with nothing refreshing its BaseModifyTime — indistinguishable from an orphan by
    /// timeout alone. Result: 598 healthy queued NoStart cases were Blocked at 15:42 while
    /// the batch was actively draining (59 completions, 2-3 Running at sweep time).
    ///
    /// Fix: group stale candidates by RunBatchGuid; only sweep cases in DEAD batches.
    /// Liveness is decided by the pure function PostTestCaseToAIAgentJob.IsBatchAlive.
    ///
    /// Test approach (mirrors test_preflight_check.cs):
    ///   - PostTestCaseToAIAgentJob uses field-injected BLLs (no DI), so the sweeper itself
    ///     cannot be unit tested via mocks. The liveness decision is extracted into the
    ///     pure static IsBatchAlive — behavior tests below.
    ///   - Source-scan tests (mirrors LogicalRunGuidClosureTests pattern) verify the wiring:
    ///     the sweeper actually groups by RunBatchGuid, queries batch rows, and consults
    ///     IsBatchAlive before blocking.
    /// </summary>
    [TestFixture]
    public class LiveBatchSweepTests
    {
        // Repo root: .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0 -> 5 levels up
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string PostTestCaseToAIAgentJobPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business.AutoJob",
                "AIMCPPlaywright", "PostTestCaseToAIAgentJob.cs");

        private static string TestCaseEnqueueServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business",
                "AIMCPPlaywright", "TestCaseEnqueueService.cs");

        private static DateTime UtcNow => new DateTime(2026, 8, 31, 7, 42, 0, DateTimeKind.Utc);
        private static DateTime ActivityCutoff => UtcNow.AddMinutes(-15);

        private static TestCaseRunHistoryEntity MakeRow(
            TestCaseRunStatus status,
            DateTime? baseModifyTime = null,
            string batchGuid = "batch-1")
        {
            return new TestCaseRunHistoryEntity
            {
                RunStatus = status,
                BaseModifyTime = baseModifyTime,
                RunBatchGuid = batchGuid,
                TestCaseId = 1001
            };
        }

        #region IsBatchAlive — behavior

        [Test]
        public void IsBatchAlive_NullOrEmptyRows_IsDead()
        {
            PostTestCaseToAIAgentJob.IsBatchAlive(null, ActivityCutoff).Should().BeFalse("no rows means no liveness signal");
            PostTestCaseToAIAgentJob.IsBatchAlive(new List<TestCaseRunHistoryEntity>(), ActivityCutoff).Should().BeFalse();
        }

        /// <summary>
        /// Regression for the 8d794698 incident: a batch with 598 old queued NoStart
        /// cases, 59 old Finished completions, 2 Running rows and one completion saved
        /// 5 minutes ago must be ALIVE — the old code swept exactly this shape.
        /// </summary>
        [Test]
        public void IsBatchAlive_LargeDrainingBatch_IsAlive()
        {
            var rows = new List<TestCaseRunHistoryEntity>();

            // 598 queued NoStart, BaseModifyTime = enqueue time (>60min ago — that's why they're stale candidates)
            for (int i = 0; i < 598; i++)
                rows.Add(MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2)));

            // 59 historical completions (terminal, old)
            for (int i = 0; i < 59; i++)
                rows.Add(MakeRow(TestCaseRunStatus.Finished, UtcNow.AddHours(-1)));

            // 2 currently executing
            rows.Add(MakeRow(TestCaseRunStatus.Running, UtcNow.AddMinutes(-3)));
            rows.Add(MakeRow(TestCaseRunStatus.Running, UtcNow.AddMinutes(-4)));

            // One completion saved 5 minutes ago (recent terminal activity)
            rows.Add(MakeRow(TestCaseRunStatus.Finished, UtcNow.AddMinutes(-5)));

            PostTestCaseToAIAgentJob.IsBatchAlive(rows, ActivityCutoff)
                .Should().BeTrue("batch is actively draining (Running rows + recent completion)");
        }

        [Test]
        public void IsBatchAlive_RunningRowOnly_IsAlive_Signal1()
        {
            var rows = new List<TestCaseRunHistoryEntity>
            {
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2)),
                MakeRow(TestCaseRunStatus.Running, UtcNow.AddHours(-1)) // long-running case, no recent save
            };

            // Signal 2 alone would be false (1h old > 15min window) — must be rescued by Signal 1
            PostTestCaseToAIAgentJob.IsBatchAlive(rows, ActivityCutoff)
                .Should().BeTrue("a Running row proves the scheduler is executing this batch, even mid-long-case");
        }

        [Test]
        public void IsBatchAlive_RecordingRow_IsAlive_Signal1()
        {
            var rows = new List<TestCaseRunHistoryEntity>
            {
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2)),
                MakeRow(TestCaseRunStatus.Recording, UtcNow.AddHours(-1))
            };

            PostTestCaseToAIAgentJob.IsBatchAlive(rows, ActivityCutoff)
                .Should().BeTrue("Recording is an active execution state");
        }

        [Test]
        public void IsBatchAlive_RecentCompletionOnly_IsAlive_Signal2()
        {
            // Gap moment: nothing Running (between launch ticks), but a case completed 3 min ago
            var rows = new List<TestCaseRunHistoryEntity>
            {
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2)),
                MakeRow(TestCaseRunStatus.Finished, UtcNow.AddMinutes(-3))
            };

            PostTestCaseToAIAgentJob.IsBatchAlive(rows, ActivityCutoff)
                .Should().BeTrue("a completion saved within the activity window proves the batch is draining");
        }

        [Test]
        public void IsBatchAlive_CompletionExactlyAtCutoff_IsAlive_InclusiveBoundary()
        {
            var rows = new List<TestCaseRunHistoryEntity>
            {
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2)),
                MakeRow(TestCaseRunStatus.Finished, ActivityCutoff) // exactly on the boundary
            };

            PostTestCaseToAIAgentJob.IsBatchAlive(rows, ActivityCutoff)
                .Should().BeTrue("boundary activity (>= cutoff) counts as alive");
        }

        [Test]
        public void IsBatchAlive_DeadBatch_AllSignalsAbsent_IsDead()
        {
            // Interrupted enqueue: queued rows, nothing Running, nothing updated for 2 hours
            var rows = new List<TestCaseRunHistoryEntity>
            {
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2)),
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2).AddMinutes(5)),
                MakeRow(TestCaseRunStatus.Finished, UtcNow.AddHours(-2)) // old completion, outside window
            };

            PostTestCaseToAIAgentJob.IsBatchAlive(rows, ActivityCutoff)
                .Should().BeFalse("no Running rows and no recent updates — this is a true orphan batch");
        }

        [Test]
        public void IsBatchAlive_RecentNoStartRefresh_CausesFalseAlive_Tolerated()
        {
            // A NoStart row refreshed 5 min ago (e.g. re-enqueue/reset) counts as recent
            // activity. This is deliberately tolerated: a batch that just re-enqueued is
            // starting a new drain cycle, so skipping one sweep round is correct.
            var rows = new List<TestCaseRunHistoryEntity>
            {
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddMinutes(-5)),
                MakeRow(TestCaseRunStatus.NoStart, UtcNow.AddHours(-2))
            };

            PostTestCaseToAIAgentJob.IsBatchAlive(rows, ActivityCutoff)
                .Should().BeTrue("recent row update (any status) counts as batch activity");
        }

        #endregion

        #region Sweeper wiring — source scan

        [Test]
        public void MarkStaleNoStartAsBlocked_Should_GroupByRunBatchGuid_And_ConsultIsBatchAlive()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            // The sweeper groups stale candidates by batch identity
            source.Should().Contain("staleToBlock.GroupBy(h => h.RunBatchGuid)",
                "liveness must be assessed per batch, not per row");

            // The sweeper queries batch rows via the new light query
            source.Should().Contain("GetLightListByBatchGuidsAsync",
                "batch rows must come from the dedicated light projection query");

            // The sweeper consults the pure liveness function before blocking
            source.Should().Contain("IsBatchAlive(rows, activityCutoff)",
                "the blocking decision must go through IsBatchAlive");

            // Live batches are skipped, not swept
            source.Should().Contain("skippedLiveBatches",
                "live batches must be skipped with a log entry for observability");

            // Activity window constant exists and is 15 minutes
            source.Should().Contain("BatchActivityWindowMinutes = 15",
                "activity window must be a named constant (15min) for tunability");
        }

        [Test]
        public void MarkStaleNoStartAsBlocked_EmptyBatchGuid_KeepsLegacyBehavior()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            // Rows without a batch identity cannot be assessed for liveness and must
            // keep the old sweep behavior — verify the guard checks for empty guid.
            source.Should().Contain("!string.IsNullOrEmpty(batchGuid)",
                "empty-RunBatchGuid rows must fall through to the legacy sweep path");
        }

        [Test]
        public void IsBatchAlive_Should_Not_Treat_StaleQueuedRows_As_Activity()
        {
            File.Exists(PostTestCaseToAIAgentJobPath).Should().BeTrue();
            var source = File.ReadAllText(PostTestCaseToAIAgentJobPath);

            // Signal 2 must compare against the activity cutoff (recent updates only).
            // The stale NoStart rows themselves are >60min old so they never satisfy it —
            // this source assertion guards against accidentally comparing against the
            // 60-min stale cutoff instead of the 15-min activity window.
            source.Should().Contain("r.BaseModifyTime.Value >= activityCutoff",
                "Signal 2 must use the activity cutoff, not the stale cutoff");
        }

        #endregion

        #region P-Fix-DeferredReasonResidue — source scan

        [Test]
        public void UpdateExistingRunHistory_Should_Clear_DeferredReason_On_ForceReset()
        {
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // The force-reset block (non-idempotent path) wipes run-state fields.
            // DeferredReason must be cleared there too — otherwise a reused RunHistory
            // previously enqueued as Deferred(LoginMutex) keeps a stale reason that
            // ReleaseDeferredLoginMutexCaseAsync matches on (false release).
            source.Should().Contain("item.DeferredReason = null;",
                "DeferredReason must be cleared together with PostResult/StartRunTime/EndRunTime on re-enqueue");

            // And it must be inside the non-idempotent reset block (not the idempotent path)
            int resetIdx = source.IndexOf("item.RunResult = TestCaseRunResult.NotRun;");
            int deferredIdx = source.IndexOf("item.DeferredReason = null;");
            int idempotentElseIdx = source.IndexOf("Idempotent NoStart→NoStart: TestCaseId", deferredIdx >= 0 ? deferredIdx : 0);

            resetIdx.Should().BeGreaterThan(-1, "reset block must exist");
            deferredIdx.Should().BeGreaterThan(-1, "DeferredReason clear must exist");
            deferredIdx.Should().BeGreaterThan(resetIdx, "DeferredReason clear must come after the reset block starts");
            if (idempotentElseIdx > -1)
            {
                deferredIdx.Should().BeLessThan(idempotentElseIdx,
                    "DeferredReason clear must be inside the non-idempotent force-reset block, before the idempotent else branch");
            }
        }

        #endregion
    }
}
