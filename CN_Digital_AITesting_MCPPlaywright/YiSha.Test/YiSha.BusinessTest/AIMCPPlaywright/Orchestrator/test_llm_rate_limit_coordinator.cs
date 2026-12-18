using System;
using System.Threading;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P6 (AutoJob Concurrency + Rate Limit Coordinator): Unit tests for
    /// LlmRateLimitCoordinator — the sliding-window token bucket that gates
    /// LLM calls to stay under the gpt-5.2 RPM quota.
    ///
    /// Context:
    ///   AutoJob per-project concurrency was raised from 1 to 2. To prevent
    ///   HTTP 429 rate limiting, LlmRateLimitCoordinator.TryAcquire is called
    ///   before launching ExecuteViaOrchestrator. When the quota is exhausted,
    ///   the case is deferred (RunStatus=Deferred) to the next AutoJob tick.
    ///
    /// Test approach:
    ///   The internal constructor accepts a Func&lt;DateTime&gt; time provider
    ///   and configurable window size, so the sliding-window refill can be
    ///   tested without waiting 60 seconds. Tests create fresh coordinator
    ///   instances (not the singleton) to avoid cross-test contamination.
    ///
    /// Coverage:
    ///   - Quota available → TryAcquire succeeds
    ///   - Quota exhausted → TryAcquire returns false (case deferred)
    ///   - Sliding window refills after window passes
    ///   - Release restores one slot of quota
    ///   - GetRemainingQuota reports correct count
    ///   - Different deployments have independent quotas
    /// </summary>
    [TestFixture]
    public class LlmRateLimitCoordinatorTests
    {
        /// <summary>
        /// test_quota_available_proceeds — quota=5, acquire 3 times, all succeed.
        /// Verifies that under-quota calls are allowed and recorded.
        /// </summary>
        [Test]
        public void test_quota_available_proceeds()
        {
            // Arrange — fresh coordinator with quota=5, real clock
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 5);

            // Act — acquire 3 slots
            var r1 = coordinator.TryAcquire("gpt-5.2");
            var r2 = coordinator.TryAcquire("gpt-5.2");
            var r3 = coordinator.TryAcquire("gpt-5.2");

            // Assert — all succeed (3 < 5)
            r1.Should().BeTrue("first call under quota");
            r2.Should().BeTrue("second call under quota");
            r3.Should().BeTrue("third call under quota");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(2, "3 of 5 used");
        }

        /// <summary>
        /// test_quota_exhausted_defers_case — quota=3, acquire 4 times,
        /// 4th returns false. Verifies that over-quota calls are rejected,
        /// signaling the caller to defer the case.
        /// </summary>
        [Test]
        public void test_quota_exhausted_defers_case()
        {
            // Arrange — fresh coordinator with quota=3
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 3);

            // Act — exhaust the quota, then try one more
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("1st call");
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("2nd call");
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("3rd call (quota now full)");
            var fourth = coordinator.TryAcquire("gpt-5.2");

            // Assert — 4th call rejected (quota exhausted)
            fourth.Should().BeFalse("quota exhausted — caller should defer the case");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(0, "all 3 slots used");
        }

        /// <summary>
        /// test_sliding_window_refills_after_window — quota=3, acquire 3,
        /// advance the clock past the window, acquire again succeeds.
        /// Uses an injectable time provider to simulate time passing without
        /// actually sleeping. This verifies the sliding-window eviction logic.
        /// </summary>
        [Test]
        public void test_sliding_window_refills_after_window()
        {
            // Arrange — injectable clock starting at a fixed time
            var currentTime = new DateTime(2026, 8, 3, 12, 0, 0, DateTimeKind.Utc);
            // Window=10s, quota=3 — short window for fast test
            var coordinator = new LlmRateLimitCoordinator(
                rpmQuota: 3, windowSeconds: 10, timeProvider: () => currentTime);

            // Act — exhaust quota at t=0
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("1st at t=0");
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("2nd at t=0");
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("3rd at t=0");
            coordinator.TryAcquire("gpt-5.2").Should().BeFalse("quota full at t=0");

            // Advance clock past the window (t=11s, window=10s → old timestamps evicted)
            currentTime = currentTime.AddSeconds(11);

            // Assert — quota refilled after window passed
            var afterWindow = coordinator.TryAcquire("gpt-5.2");
            afterWindow.Should().BeTrue("sliding window evicted old timestamps — quota refilled");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(2, "1 of 3 used after refill");
        }

        /// <summary>
        /// test_release_restores_quota — quota=3, acquire 3, release 1,
        /// acquire again succeeds. Verifies that Release removes the most
        /// recent timestamp, restoring one slot.
        /// </summary>
        [Test]
        public void test_release_restores_quota()
        {
            // Arrange — fresh coordinator with quota=3
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 3);

            // Act — exhaust quota
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("1st");
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("2nd");
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("3rd");
            coordinator.TryAcquire("gpt-5.2").Should().BeFalse("quota full");

            // Release one slot
            coordinator.Release("gpt-5.2");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(1, "release restored 1 slot");

            // Assert — can acquire again after release
            var afterRelease = coordinator.TryAcquire("gpt-5.2");
            afterRelease.Should().BeTrue("release restored quota — acquire succeeds");
        }

        /// <summary>
        /// test_get_remaining_quota — acquire 2 of 5, verify remaining=3.
        /// Also verifies that GetRemainingQuota evicts stale timestamps
        /// (acts as a read that prunes the window).
        /// </summary>
        [Test]
        public void test_get_remaining_quota()
        {
            // Arrange — fresh coordinator with quota=5
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 5);

            // Act — acquire 2 slots
            coordinator.TryAcquire("gpt-5.2");
            coordinator.TryAcquire("gpt-5.2");

            // Assert — 2 used, 3 remaining
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(3, "5 - 2 = 3 remaining");

            // Acquire one more
            coordinator.TryAcquire("gpt-5.2");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(2, "5 - 3 = 2 remaining");
        }

        /// <summary>
        /// test_different_deployments_independent — acquire 3 for "dep1"
        /// (quota=3), acquire 3 for "dep2" (quota=3), both succeed
        /// independently. Verifies per-deployment keying.
        /// </summary>
        [Test]
        public void test_different_deployments_independent()
        {
            // Arrange — fresh coordinator with quota=3
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 3);

            // Act — exhaust quota for dep1
            coordinator.TryAcquire("dep1").Should().BeTrue("dep1 1st");
            coordinator.TryAcquire("dep1").Should().BeTrue("dep1 2nd");
            coordinator.TryAcquire("dep1").Should().BeTrue("dep1 3rd");
            coordinator.TryAcquire("dep1").Should().BeFalse("dep1 quota full");

            // dep2 has its own independent quota
            coordinator.TryAcquire("dep2").Should().BeTrue("dep2 1st — independent of dep1");
            coordinator.TryAcquire("dep2").Should().BeTrue("dep2 2nd");
            coordinator.TryAcquire("dep2").Should().BeTrue("dep2 3rd");

            // Assert — dep1 still exhausted, dep2 now exhausted
            coordinator.GetRemainingQuota("dep1").Should().Be(0, "dep1 quota still full");
            coordinator.GetRemainingQuota("dep2").Should().Be(0, "dep2 quota now full");
        }

        // ----------------------------------------------------------------
        // Edge cases — null/empty deployment name, default singleton
        // ----------------------------------------------------------------

        [Test]
        public void TryAcquire_NullDeploymentName_FallsBackToDefault()
        {
            // Arrange
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 2);

            // Act — null deployment name should not throw
            var r1 = coordinator.TryAcquire(null);
            var r2 = coordinator.TryAcquire("");

            // Assert — both mapped to "default" bucket
            r1.Should().BeTrue("null maps to default bucket");
            r2.Should().BeTrue("empty maps to default bucket");
            coordinator.GetRemainingQuota("default").Should().Be(0, "both calls went to default bucket");
        }

        [Test]
        public void Release_WhenNoTimestampsExists_DoesNotThrow()
        {
            // Arrange — fresh coordinator, no calls made yet
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 5);

            // Act — release on empty bucket
            Action act = () => coordinator.Release("gpt-5.2");

            // Assert — no exception (defensive)
            act.Should().NotThrow("release on empty bucket is a no-op");
        }

        [Test]
        public void SlidingWindow_PartialRefill_EvictsOnlyStaleTimestamps()
        {
            /* Verify that only timestamps older than the window are evicted,
             * while recent ones stay. This is the core sliding-window invariant.
             *
             * Timeline (window=10s, quota=3):
             *   t=0:  acquire 2 (timestamps: [0, 0])
             *   t=5:  acquire 1 (timestamps: [0, 0, 5]) — quota full
             *   t=11: t=0 timestamps are stale (11-10=1 > 0), t=5 is fresh
             *         → evict [0, 0], keep [5] → remaining = 2
             *   t=11: acquire succeeds (1 of 3 used) */

            var currentTime = new DateTime(2026, 8, 3, 12, 0, 0, DateTimeKind.Utc);
            var coordinator = new LlmRateLimitCoordinator(
                rpmQuota: 3, windowSeconds: 10, timeProvider: () => currentTime);

            // t=0: acquire 2
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue();
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue();

            // t=5: acquire 1 (quota full)
            currentTime = currentTime.AddSeconds(5);
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue();
            coordinator.TryAcquire("gpt-5.2").Should().BeFalse("quota full at t=5");

            // t=11: t=0 timestamps evicted (11 - 10 = 1 > 0), t=5 stays
            currentTime = currentTime.AddSeconds(6); // now t=11
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(2,
                "only the t=5 timestamp is fresh (11-10=1 > 0 evicts t=0, but 11-5=6 < 10 keeps t=5)");

            // t=11: acquire succeeds
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("partial refill — 1 fresh + 1 new = 2 of 3");
        }

        [Test]
        public void Singleton_Instance_IsNotNull()
        {
            // Verify the production singleton is accessible
            LlmRateLimitCoordinator.Instance.Should().NotBeNull(
                "singleton instance must be available for PostTestCaseToAIAgentJob");
        }
    }
}
