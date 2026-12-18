using System;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AutoJob.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-ZombieRace (2026-08-30): regression tests for the zombie Type B grace window.
    ///
    /// Root cause (evidence: concurrent batch 2026-08-30 14:06):
    ///   - Reset/retried RunHistory rows keep their ORIGINAL BaseCreateTime (hours old).
    ///   - When such a row transiently appeared Running+StartRunTime=null (scheduler skip
    ///     paths, pre-SubmitWorkflow gap, or a concurrent writer's stale entity copy),
    ///     Type B measured from BaseCreateTime → fired INSTANTLY (zero grace) → wrote
    ///     Cancelled over a LIVE execution and cascade-blocked downstream dependents.
    ///   - Victims: 1013725209422860288 / 1013725210643402752 (zombie log 14:06:00 claimed
    ///     "never-started" while the rows' StartRunTime was 14:05:32/34).
    ///
    /// Fix under test: Type B now measures from `markedRunningAt` = BaseModifyTime
    /// (bumped on every transition to Running) with BaseCreateTime as fallback.
    /// </summary>
    [TestFixture]
    public class ZombieRaceClassificationTests
    {
        private const int TimeoutSeconds = 600;
        private const int EnqueueThresholdSeconds = 120;

        [Test]
        public void TypeB_StaleBaseCreateTime_RecentMarkedRunning_NotZombie()
        {
            // Exact regression shape of the 14:06 incident: row created at 09:02,
            // re-entered Running 30s ago, StartRunTime transiently null.
            var now = DateTime.Now;
            var markedRunningAt = now.AddSeconds(-30);

            var (shouldClean, isTypeB) = PostTestCaseToAIAgentJob.ClassifyZombieForCleanup(
                startRunTime: null, markedRunningAt: markedRunningAt, now: now,
                timeoutSeconds: TimeoutSeconds, enqueueThresholdSeconds: EnqueueThresholdSeconds);

            shouldClean.Should().BeFalse("recently marked Running must get the full 120s grace");
            isTypeB.Should().BeFalse();
        }

        [Test]
        public void TypeB_MarkedRunningBeyondGrace_IsZombie()
        {
            var now = DateTime.Now;
            var markedRunningAt = now.AddSeconds(-200);

            var (shouldClean, isTypeB) = PostTestCaseToAIAgentJob.ClassifyZombieForCleanup(
                startRunTime: null, markedRunningAt: markedRunningAt, now: now,
                timeoutSeconds: TimeoutSeconds, enqueueThresholdSeconds: EnqueueThresholdSeconds);

            shouldClean.Should().BeTrue("a case Running+never-started beyond the grace window is a true Type B zombie");
            isTypeB.Should().BeTrue();
        }

        [Test]
        public void TypeB_ExactlyAtGraceBoundary_NotZombie()
        {
            // Boundary: exactly 120s old is NOT beyond the threshold (strict <).
            var now = DateTime.Now;
            var markedRunningAt = now.AddSeconds(-120);

            var (shouldClean, _) = PostTestCaseToAIAgentJob.ClassifyZombieForCleanup(
                startRunTime: null, markedRunningAt: markedRunningAt, now: now,
                timeoutSeconds: TimeoutSeconds, enqueueThresholdSeconds: EnqueueThresholdSeconds);

            shouldClean.Should().BeFalse("at-boundary must not fire; only strictly-beyond does");
        }

        [Test]
        public void TypeA_StartedBeyondTimeout_IsZombie()
        {
            var now = DateTime.Now;

            var (shouldClean, isTypeB) = PostTestCaseToAIAgentJob.ClassifyZombieForCleanup(
                startRunTime: now.AddSeconds(-(TimeoutSeconds + 60)),
                markedRunningAt: now.AddSeconds(-(TimeoutSeconds + 90)), now: now,
                timeoutSeconds: TimeoutSeconds, enqueueThresholdSeconds: EnqueueThresholdSeconds);

            shouldClean.Should().BeTrue();
            isTypeB.Should().BeFalse("Type A takes precedence when StartRunTime is set");
        }

        [Test]
        public void StartedRecently_NotZombie()
        {
            var now = DateTime.Now;

            var (shouldClean, _) = PostTestCaseToAIAgentJob.ClassifyZombieForCleanup(
                startRunTime: now.AddSeconds(-60),
                markedRunningAt: now.AddSeconds(-70), now: now,
                timeoutSeconds: TimeoutSeconds, enqueueThresholdSeconds: EnqueueThresholdSeconds);

            shouldClean.Should().BeFalse("a case executing within its runtime budget is not a zombie");
        }

        [Test]
        public void TypeB_NullMarkedRunningAt_SkippedDefensively()
        {
            var now = DateTime.Now;

            var (shouldClean, _) = PostTestCaseToAIAgentJob.ClassifyZombieForCleanup(
                startRunTime: null, markedRunningAt: null, now: now,
                timeoutSeconds: TimeoutSeconds, enqueueThresholdSeconds: EnqueueThresholdSeconds);

            shouldClean.Should().BeFalse("rows without a usable timestamp are never cleaned (defensive)");
        }

        [Test]
        public void TypeB_LegacyRow_FallbackCreateTimeBeyondGrace_IsZombie()
        {
            // Legacy rows without BaseModifyTime: caller falls back to BaseCreateTime.
            // A genuinely orphaned old row must still be cleaned (original Type B purpose).
            var now = DateTime.Now;

            var (shouldClean, isTypeB) = PostTestCaseToAIAgentJob.ClassifyZombieForCleanup(
                startRunTime: null, markedRunningAt: now.AddHours(-1), now: now,
                timeoutSeconds: TimeoutSeconds, enqueueThresholdSeconds: EnqueueThresholdSeconds);

            shouldClean.Should().BeTrue("true orphans (Running+never-started for an hour) stay cleanable");
            isTypeB.Should().BeTrue();
        }
    }
}
