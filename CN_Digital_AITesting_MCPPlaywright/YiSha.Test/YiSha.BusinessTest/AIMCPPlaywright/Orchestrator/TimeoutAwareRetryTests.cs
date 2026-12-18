using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P3-TimeoutAwareRetry: Unit tests for time-budget-aware 429 backoff retry.
    ///
    /// Prevents 429 backoff from cascading into step timeout failure.
    /// Before retry, compute remaining step time. If insufficient (&lt; 15s),
    /// skip retry and fail fast. If 429 backoff exceeds remaining time, cap it.
    ///
    /// Two test layers:
    ///   1. Pure computation tests for ComputeCappedBackoff (deterministic, instant)
    ///   2. Behavioral tests for ChatCompletionWithRetry (verify actual retry flow)
    ///
    /// Spec: harness-pipeline-gap-closure Phase P3
    /// </summary>
    [TestFixture]
    public class TimeoutAwareRetryTests
    {
        // ============================================================
        // Layer 1: Pure computation tests for ComputeCappedBackoff
        // (deterministic, instant — no HTTP, no delays)
        // ============================================================

        /// <summary>
        /// Required test: remaining=10s (< MIN_RETRY_TIME=15s) → retry skipped.
        /// Even a small Retry-After should be rejected because there's not enough
        /// time for the LLM call to complete after the backoff.
        /// </summary>
        [Test]
        public void test_retry_skipped_when_remaining_below_15s()
        {
            double result = OrchestratorOpenAiService.ComputeCappedBackoff(
                retryAfterSeconds: 5,
                remainingSeconds: 10,
                defaultBackoffSeconds: 30);

            result.Should().Be(-1,
                "remaining=10s < MIN_RETRY_TIME=15s → retry must be skipped (return -1)");
        }

        /// <summary>
        /// Required test: remaining=30s, Retry-After=25s → backoff capped to 20s.
        /// maxBackoff = remaining - LLM_CALL_RESERVE = 30 - 10 = 20s.
        /// Since 25 > 20, the backoff is capped to 20s.
        /// </summary>
        [Test]
        public void test_backoff_capped_to_remaining_minus_10s()
        {
            double result = OrchestratorOpenAiService.ComputeCappedBackoff(
                retryAfterSeconds: 25,
                remainingSeconds: 30,
                defaultBackoffSeconds: 30);

            result.Should().Be(20,
                "backoff should be capped to remaining - LLM_CALL_RESERVE = 30 - 10 = 20s");
        }

        /// <summary>
        /// Required test: remaining=60s, Retry-After=10s → retry proceeds with 10s backoff.
        /// maxBackoff = 60 - 10 = 50s. Since 10 < 50, no capping needed.
        /// </summary>
        [Test]
        public void test_retry_proceeds_when_remaining_sufficient()
        {
            double result = OrchestratorOpenAiService.ComputeCappedBackoff(
                retryAfterSeconds: 10,
                remainingSeconds: 60,
                defaultBackoffSeconds: 30);

            result.Should().Be(10,
                "backoff (10s) is within budget (maxBackoff=50s), no cap needed → proceed with 10s");
        }

        // ============================================================
        // Edge case tests for ComputeCappedBackoff
        // ============================================================

        /// <summary>
        /// Boundary: remaining exactly 15.0 should NOT skip (15 is not < 15).
        /// But maxBackoff = 15 - 10 = 5. If Retry-After > 5, it gets capped to 5.
        /// </summary>
        [Test]
        public void ComputeCappedBackoff_Boundary_RemainingExactly15_Proceeds()
        {
            double result = OrchestratorOpenAiService.ComputeCappedBackoff(
                retryAfterSeconds: 3,
                remainingSeconds: 15.0,
                defaultBackoffSeconds: 30);

            result.Should().Be(3,
                "remaining=15.0 is NOT < 15 → retry proceeds; 3 < 5 (maxBackoff) → no cap");
        }

        /// <summary>
        /// Boundary: remaining = 14.999 → skip retry (just below threshold).
        /// </summary>
        [Test]
        public void ComputeCappedBackoff_Boundary_Remaining14_999_Skips()
        {
            double result = OrchestratorOpenAiService.ComputeCappedBackoff(
                retryAfterSeconds: 1,
                remainingSeconds: 14.999,
                defaultBackoffSeconds: 30);

            result.Should().Be(-1,
                "remaining=14.999 < 15 → retry skipped");
        }

        /// <summary>
        /// When Retry-After header is missing (0 or negative), fall back to
        /// default backoff sequence, but still apply the cap.
        /// remaining=30, default=30 → maxBackoff=20 → capped to 20.
        /// </summary>
        [Test]
        public void ComputeCappedBackoff_NoRetryAfterHeader_UsesDefaultThenCaps()
        {
            double result = OrchestratorOpenAiService.ComputeCappedBackoff(
                retryAfterSeconds: 0,
                remainingSeconds: 30,
                defaultBackoffSeconds: 30);

            result.Should().Be(20,
                "no Retry-After → use default 30s, then cap to 30-10=20s");
        }

        /// <summary>
        /// When cap leaves no room for LLM call (maxBackoff <= 0), skip retry.
        /// remaining=12 (>= 15? No, 12 < 15) → skip anyway.
        /// But also test: remaining=15, default=30 → maxBackoff=5 > 0 → proceed with 5.
        /// And: remaining=10, default=30 → skip (remaining < 15).
        /// </summary>
        [Test]
        public void ComputeCappedBackoff_RemainingAtLLMCallReserve_Skips()
        {
            // remaining=10 = LLM_CALL_RESERVE → maxBackoff = 0 → skip
            // But 10 < 15 → skip anyway (caught by first check)
            double result = OrchestratorOpenAiService.ComputeCappedBackoff(
                retryAfterSeconds: 1,
                remainingSeconds: 10,
                defaultBackoffSeconds: 30);

            result.Should().Be(-1, "remaining=10 < 15 → skip (maxBackoff would also be 0)");
        }

        /// <summary>
        /// Constants verification: MIN_RETRY_TIME=15.0, LLM_CALL_RESERVE=10.0.
        /// Guards against accidental changes to the threshold values.
        /// </summary>
        [Test]
        public void Constants_HaveCorrectValues()
        {
            OrchestratorOpenAiService.MIN_RETRY_TIME.Should().Be(15.0,
                "spec requires minimum 15s remaining to attempt retry");
            OrchestratorOpenAiService.LLM_CALL_RESERVE.Should().Be(10.0,
                "spec requires 10s reserve for the LLM call itself");
        }

        // ============================================================
        // Layer 2: Behavioral tests for ChatCompletionWithRetry
        // (verify actual retry flow with mock HTTP handlers)
        // ============================================================

        /// <summary>
        /// HTTP handler that always returns 429 Too Many Requests with a
        /// configurable Retry-After header. Tracks call count.
        /// </summary>
        private class Always429Handler : HttpMessageHandler
        {
            public int CallCount;
            private readonly int _retryAfterSeconds;

            public Always429Handler(int retryAfterSeconds = 5)
            {
                _retryAfterSeconds = retryAfterSeconds;
            }

            protected override Task<HttpResponseMessage> SendAsync(
                HttpRequestMessage request, CancellationToken cancellationToken)
            {
                Interlocked.Increment(ref CallCount);
                var response = new HttpResponseMessage(HttpStatusCode.TooManyRequests)
                {
                    Content = new StringContent("{\"error\":{\"message\":\"rate limited\"}}")
                };
                response.Headers.Add("Retry-After", _retryAfterSeconds.ToString());
                return Task.FromResult(response);
            }
        }

        /// <summary>
        /// HTTP handler that returns 429 on the first call (with configurable
        /// Retry-After), then 200 OK on subsequent calls. Tracks call count
        /// and records timestamps for delay verification.
        /// </summary>
        private class RetryThenSuccessHandler : HttpMessageHandler
        {
            public int CallCount;
            public readonly List<DateTime> CallTimestamps = new();
            private readonly int _retryAfterSeconds;

            public RetryThenSuccessHandler(int retryAfterSeconds = 1)
            {
                _retryAfterSeconds = retryAfterSeconds;
            }

            protected override Task<HttpResponseMessage> SendAsync(
                HttpRequestMessage request, CancellationToken cancellationToken)
            {
                var count = Interlocked.Increment(ref CallCount);
                lock (CallTimestamps)
                {
                    CallTimestamps.Add(DateTime.UtcNow);
                }

                if (count == 1)
                {
                    var response = new HttpResponseMessage(HttpStatusCode.TooManyRequests)
                    {
                        Content = new StringContent("{\"error\":{\"message\":\"rate limited\"}}")
                    };
                    response.Headers.Add("Retry-After", _retryAfterSeconds.ToString());
                    return Task.FromResult(response);
                }

                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        "{\"choices\":[{\"message\":{\"content\":\"test response\"}}]}")
                });
            }
        }

        private static OrchestratorOpenAiService CreateService(HttpMessageHandler handler)
        {
            var client = new HttpClient(handler)
            {
                BaseAddress = new Uri("https://test.openai.azure.com/")
            };
            return new OrchestratorOpenAiService(
                client, "test-key", "azure", "2025-04-01-preview", "gpt-5.2",
                // Private high-quota rate limiter: the process-wide singleton
                // (10 RPM sliding window) is shared across fixtures — without
                // this, quota exhausted by earlier tests makes the first HTTP
                // attempt throw before reaching the handler (CallCount=0).
                new LlmRateLimitCoordinator(rpmQuota: 10000));
        }

        /// <summary>
        /// Behavioral test: When remainingSeconds < 15s and HTTP returns 429,
        /// the LLM call should fail fast (no retry). The handler should be
        /// called exactly once (no second attempt after backoff).
        /// </summary>
        [Test]
        public async Task Behavior_RetrySkipped_When_RemainingBelow15s()
        {
            var handler = new Always429Handler(retryAfterSeconds: 5);
            var service = CreateService(handler);

            // remaining=10s → ComputeCappedBackoff returns -1 → break out of retry loop
            Func<Task> act = async () => await service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "test" } },
                0.7, 100, CancellationToken.None,
                remainingSeconds: 10);

            await act.Should().ThrowAsync<InvalidOperationException>(
                "retry was skipped due to insufficient remaining time");

            handler.CallCount.Should().Be(1,
                "only the first attempt was made; retry was skipped (no backoff delay)");
        }

        /// <summary>
        /// Behavioral test: When remainingSeconds is sufficient and Retry-After
        /// is small, the LLM call should retry and succeed on the second attempt.
        /// Uses Retry-After=1 to keep the test fast (~1s delay).
        /// </summary>
        [Test]
        public async Task Behavior_RetryProceeds_When_RemainingSufficient()
        {
            var handler = new RetryThenSuccessHandler(retryAfterSeconds: 1);
            var service = CreateService(handler);

            // remaining=60s → ComputeCappedBackoff(1, 60, 30) = 1 (no cap, 1 < 50)
            var result = await service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "test" } },
                0.7, 100, CancellationToken.None,
                remainingSeconds: 60);

            result.Should().Be("test response",
                "second attempt should succeed after 1s backoff");
            handler.CallCount.Should().Be(2,
                "first call got 429, retry succeeded on second call");
        }

        /// <summary>
        /// Behavioral test: When remaining is just above threshold and
        /// Retry-After is large, the backoff should be capped. Uses small
        /// values to keep the test fast.
        /// remaining=16s, Retry-After=10 → maxBackoff=6 → capped to 6s.
        /// Verifies the actual delay is ~6s (capped), not 10s (uncapped).
        /// </summary>
        [Test]
        public async Task Behavior_BackoffCapped_When_RetryAfterExceedsRemaining()
        {
            // Use Retry-After=10, remaining=16 → maxBackoff=6 → capped to 6s
            var handler = new RetryThenSuccessHandler(retryAfterSeconds: 10);
            var service = CreateService(handler);

            var sw = Stopwatch.StartNew();
            var result = await service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "test" } },
                0.7, 100, CancellationToken.None,
                remainingSeconds: 16);
            sw.Stop();

            result.Should().Be("test response", "retry should succeed after capped backoff");
            handler.CallCount.Should().Be(2, "first 429, second succeeds");

            // The actual delay should be ~6s (capped), not 10s (uncapped).
            // Allow 4.5-9s range for timing tolerance (CI may be slow).
            sw.Elapsed.TotalSeconds.Should().BeInRange(4.5, 9.0,
                "backoff should be capped to ~6s (remaining=16 - reserve=10), not 10s");
        }

        /// <summary>
        /// Behavioral test: Default remainingSeconds (double.MaxValue) means
        /// no time-budget capping. This verifies backward compatibility —
        /// existing callers that don't pass remainingSeconds still get the
        /// old behavior (Retry-After capped to 60s max, not time-budget-aware).
        /// </summary>
        [Test]
        public async Task Behavior_DefaultRemainingSeconds_NoTimeBudgetCapping()
        {
            // remaining=double.MaxValue → ComputeCappedBackoff won't skip or cap
            var handler = new RetryThenSuccessHandler(retryAfterSeconds: 1);
            var service = CreateService(handler);

            // Don't pass remainingSeconds → uses default double.MaxValue
            var result = await service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "test" } },
                0.7, 100, CancellationToken.None);

            result.Should().Be("test response");
            handler.CallCount.Should().Be(2, "retry proceeds with default (no cap)");
        }
    }
}
