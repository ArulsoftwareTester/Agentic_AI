using System;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P-Fix-429-PerCall: unit tests for LlmRateLimitCoordinator.TryAcquireWithWaitAsync.
    ///
    /// Root cause (runGuid=85093b9f / 8a618596 batch run 2026-08-10): concurrent cases
    /// exceeded the gpt-5.2 RPM quota (Azure returned HTTP 429). The previous per-case-
    /// launch gate in PostTestCaseToAIAgentJob consumed a slot per case launch, but the
    /// slot was not always used for an actual LLM call (double-counting). Worse, when the
    /// quota was exhausted, the case was deferred — no waiting for a slot to free up.
    ///
    /// Fix: OrchestratorOpenAiService now calls TryAcquireWithWaitAsync before EACH LLM
    /// HTTP call. When the quota is exhausted, this method polls every 1s until a slot
    /// frees up (old timestamps expire out of the sliding window) or maxWaitSeconds is
    /// exceeded. This converts hard 429 failures into graceful waits.
    ///
    /// Coverage:
    ///   1. Quota available → returns true immediately (no wait)
    ///   2. Quota exhausted + maxWait=0 → returns false immediately
    ///   3. Quota exhausted + window refills → returns true after waiting
    ///   4. Cancellation token cancelled → returns false
    ///   5. Null/empty deployment name → falls back to "default" bucket
    ///   6. Default maxWaitSeconds is 30 (contract test)
    ///   7. After successful wait, quota is decremented (timestamp recorded)
    /// </summary>
    [TestFixture]
    public class LlmRateLimitCoordinatorWaitTests
    {
        // ── Quota available: returns true immediately ──

        [Test]
        public async Task TryAcquireWithWaitAsync_QuotaAvailable_ReturnsTrueImmediately()
        {
            // Arrange — fresh coordinator with quota=5
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 5);

            // Act — no prior calls, quota fully available
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var result = await coordinator.TryAcquireWithWaitAsync("gpt-5.2", maxWaitSeconds: 5);
            sw.Stop();

            // Assert — true, and returned in well under 1s (no polling needed)
            result.Should().BeTrue("quota was available — no wait needed");
            sw.ElapsedMilliseconds.Should().BeLessThan(1000,
                "quota available means TryAcquire succeeds on first try — no 1s poll loop");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(4, "1 of 5 used");
        }

        // ── Quota exhausted + maxWait=0: returns false immediately ──

        [Test]
        public async Task TryAcquireWithWaitAsync_QuotaExhaustedMaxWait0_ReturnsFalseImmediately()
        {
            // Arrange — quota=1, exhaust it first
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 1);
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("exhaust the quota");

            // Act — maxWait=0 means no polling, just one shot
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var result = await coordinator.TryAcquireWithWaitAsync("gpt-5.2", maxWaitSeconds: 0);
            sw.Stop();

            // Assert — false, returned in under 1s (no polling)
            result.Should().BeFalse("quota exhausted and maxWait=0 → no time to wait for refill");
            sw.ElapsedMilliseconds.Should().BeLessThan(1000,
                "maxWait=0 should not enter the polling loop");
        }

        // ── Quota exhausted + window refills: returns true after waiting ──

        [Test]
        public async Task TryAcquireWithWaitAsync_QuotaExhaustedWindowRefills_ReturnsTrueAfterWait()
        {
            // Arrange — short 2s window, quota=1
            // Use an injectable time provider so TryAcquire's window cutoff advances
            // in sync with the real clock (TryAcquireWithWaitAsync uses DateTime.UtcNow
            // for its deadline, so we need real time to pass).
            var startTime = DateTime.UtcNow;
            var coordinator = new LlmRateLimitCoordinator(
                rpmQuota: 1, windowSeconds: 2, timeProvider: () => DateTime.UtcNow);

            // Exhaust the quota at t=0
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("exhaust quota at t=0");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(0, "quota full at t=0");

            // Act — wait up to 5s; the 2s window should evict the old timestamp at t≈2s
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var result = await coordinator.TryAcquireWithWaitAsync("gpt-5.2", maxWaitSeconds: 5);
            sw.Stop();

            // Assert — true, and waited at least ~2s (for the window to roll over)
            result.Should().BeTrue(
                "after the 2s sliding window passes, the old timestamp is evicted and quota refills");
            sw.ElapsedMilliseconds.Should().BeGreaterThanOrEqualTo(1500,
                "must have waited at least ~2s for the window to roll over (allow 500ms tolerance)");
            sw.ElapsedMilliseconds.Should().BeLessThan(6000,
                "should not have taken the full 5s maxWait — window refills first");
            coordinator.GetRemainingQuota("gpt-5.2").Should().Be(0,
                "after successful acquire, quota is back to 0 (1 of 1 used)");
        }

        // ── Quota exhausted + maxWait too short: returns false ──

        [Test]
        public async Task TryAcquireWithWaitAsync_QuotaExhaustedMaxWaitTooShort_ReturnsFalse()
        {
            // Arrange — 10s window (longer than maxWait), quota=1
            var coordinator = new LlmRateLimitCoordinator(
                rpmQuota: 1, windowSeconds: 10, timeProvider: () => DateTime.UtcNow);

            // Exhaust the quota at t=0
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("exhaust quota");

            // Act — maxWait=2s, but window=10s → no refill possible in 2s
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var result = await coordinator.TryAcquireWithWaitAsync("gpt-5.2", maxWaitSeconds: 2);
            sw.Stop();

            // Assert — false, took ~2s (the maxWait)
            result.Should().BeFalse(
                "window=10s means no refill within maxWait=2s → timed out");
            sw.ElapsedMilliseconds.Should().BeGreaterThanOrEqualTo(1500,
                "must have polled for at least ~2s before giving up");
            sw.ElapsedMilliseconds.Should().BeLessThan(4000,
                "should not significantly exceed maxWait=2s");
        }

        // ── Cancellation token: returns false when cancelled ──

        [Test]
        public async Task TryAcquireWithWaitAsync_CancellationTokenCancelled_ReturnsFalse()
        {
            // Arrange — 10s window, quota=1 (exhausted)
            var coordinator = new LlmRateLimitCoordinator(
                rpmQuota: 1, windowSeconds: 10, timeProvider: () => DateTime.UtcNow);
            coordinator.TryAcquire("gpt-5.2").Should().BeTrue("exhaust quota");

            using var cts = new CancellationTokenSource();
            cts.CancelAfter(TimeSpan.FromMilliseconds(500));

            // Act — wait with a cancelled token
            var result = await coordinator.TryAcquireWithWaitAsync(
                "gpt-5.2", maxWaitSeconds: 10, cancellationToken: cts.Token);

            // Assert — false, returned promptly after cancellation
            result.Should().BeFalse("cancellation token was cancelled → stop waiting");
        }

        [Test]
        public async Task TryAcquireWithWaitAsync_PreCancelledToken_ReturnsFalseImmediately()
        {
            // Arrange — quota available, but token is already cancelled
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 5);

            using var cts = new CancellationTokenSource();
            cts.Cancel();

            // Act — pre-cancelled token
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var result = await coordinator.TryAcquireWithWaitAsync(
                "gpt-5.2", maxWaitSeconds: 5, cancellationToken: cts.Token);
            sw.Stop();

            // Assert — false, returned immediately (quota was available but token was cancelled)
            result.Should().BeFalse("pre-cancelled token → no acquire attempted");
            sw.ElapsedMilliseconds.Should().BeLessThan(500,
                "pre-cancelled token should return promptly");
        }

        // ── Null/empty deployment name: falls back to "default" ──

        [Test]
        public async Task TryAcquireWithWaitAsync_NullDeploymentName_FallsBackToDefault()
        {
            // Arrange — fresh coordinator
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 3);

            // Act — null deployment name
            var result = await coordinator.TryAcquireWithWaitAsync(null, maxWaitSeconds: 1);

            // Assert — succeeds, recorded under "default" bucket
            result.Should().BeTrue("null maps to default bucket — quota available");
            coordinator.GetRemainingQuota("default").Should().Be(2, "1 of 3 used in default bucket");
        }

        [Test]
        public async Task TryAcquireWithWaitAsync_EmptyDeploymentName_FallsBackToDefault()
        {
            // Arrange
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 3);

            // Act — empty deployment name
            var result = await coordinator.TryAcquireWithWaitAsync("", maxWaitSeconds: 1);

            // Assert — succeeds, recorded under "default" bucket
            result.Should().BeTrue("empty maps to default bucket");
            coordinator.GetRemainingQuota("default").Should().Be(2, "1 of 3 used");
        }

        // ── After successful wait, timestamp is recorded ──

        [Test]
        public async Task TryAcquireWithWaitAsync_AfterSuccessfulAcquire_TimestampRecorded()
        {
            // Arrange — quota=2
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 2);

            // Act — acquire twice (both should succeed, no waiting)
            var r1 = await coordinator.TryAcquireWithWaitAsync("dep", maxWaitSeconds: 1);
            var r2 = await coordinator.TryAcquireWithWaitAsync("dep", maxWaitSeconds: 1);

            // Assert — both succeed, quota now 0
            r1.Should().BeTrue();
            r2.Should().BeTrue();
            coordinator.GetRemainingQuota("dep").Should().Be(0, "2 of 2 used");

            // Third call would need to wait, but with maxWait=0 it fails immediately
            var r3 = await coordinator.TryAcquireWithWaitAsync("dep", maxWaitSeconds: 0);
            r3.Should().BeFalse("quota exhausted — TryAcquireWithWaitAsync recorded the timestamp");
        }

        // ── Default maxWaitSeconds is 30 (contract) ──

        [Test]
        public void TryAcquireWithWaitAsync_DefaultMaxWaitSeconds_Is30()
        {
            // Contract test: the default value of maxWaitSeconds is 30.
            // This is verified by reading the default parameter via reflection.
            // We don't actually wait 30s — just verify the parameter default.

            var method = typeof(LlmRateLimitCoordinator).GetMethod(
                "TryAcquireWithWaitAsync");

            method.Should().NotBeNull("TryAcquireWithWaitAsync must exist on LlmRateLimitCoordinator");

            var parameters = method.GetParameters();
            // Parameters: deploymentName, maxWaitSeconds, cancellationToken
            parameters.Length.Should().Be(3);

            var maxWaitParam = parameters[1];
            maxWaitParam.Name.Should().Be("maxWaitSeconds");
            maxWaitParam.DefaultValue.Should().Be(30,
                "default maxWaitSeconds is 30s — OrchestratorOpenAiService relies on this default " +
                "to wait for a slot when the gpt-5.2 RPM quota is temporarily exhausted");
        }

        // ── Per-deployment isolation: waiting on one doesn't affect another ──

        [Test]
        public async Task TryAcquireWithWaitAsync_DifferentDeploymentsAreIndependent()
        {
            // Arrange — quota=1 per deployment
            var coordinator = new LlmRateLimitCoordinator(rpmQuota: 1);

            // Exhaust dep1
            coordinator.TryAcquire("dep1").Should().BeTrue();

            // Act — dep2 should still have quota available, no waiting needed
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var result = await coordinator.TryAcquireWithWaitAsync("dep2", maxWaitSeconds: 3);
            sw.Stop();

            // Assert — dep2 succeeds immediately (independent of dep1)
            result.Should().BeTrue("dep2 quota is independent of dep1");
            sw.ElapsedMilliseconds.Should().BeLessThan(1000,
                "dep2 had quota available — no waiting needed");
        }
    }
}
