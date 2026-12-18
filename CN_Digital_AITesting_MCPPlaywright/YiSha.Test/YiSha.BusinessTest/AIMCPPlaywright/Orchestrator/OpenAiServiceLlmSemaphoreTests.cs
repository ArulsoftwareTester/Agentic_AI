using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for LLM concurrency limiter (SemaphoreSlim) in OrchestratorOpenAiService.
    ///
    /// The semaphore caps concurrent LLM HTTP calls to avoid OpenAI 429 (Too Many Requests)
    /// when multiple test cases run in parallel. Default = 1 concurrent call
    /// (P-Fix-429: Azure OpenAI 429 is a RATE limit — with gpt-5.2 at ~30s/call,
    /// N=1 serializes LLM calls to ~2 RPM, safely under any quota tier).
    /// Override via LLM_MAX_CONCURRENCY env var.
    ///
    /// Design: a TrackingHttpMessageHandler blocks all HTTP requests at a gate
    /// so tests can observe how many requests are executing concurrently
    /// (i.e. how many passed the semaphore). The gate is released to drain.
    ///
    /// P-Fix-StaleSemaphoreTests (2026-09-03): tests previously hardcoded limit=3
    /// (the old default). They now derive the expected limit from the same
    /// env var the production semaphore reads, so they stay correct under any
    /// configuration. All assertions are made AFTER the gate is released and
    /// tasks drained (values captured first) so a failed assertion cannot leak
    /// the STATIC semaphore and cascade failures into subsequent tests.
    /// </summary>
    [TestFixture]
    public class OpenAiServiceLlmSemaphoreTests
    {
        /// <summary>
        /// The concurrency limit the production semaphore was initialized with
        /// (LLM_MAX_CONCURRENCY env var, default 1). Mirrors
        /// OrchestratorOpenAiService._llmConcurrencyGate initialization.
        /// </summary>
        private static int ExpectedLimit =>
            int.TryParse(Environment.GetEnvironmentVariable("LLM_MAX_CONCURRENCY"), out var c) && c > 0 ? c : 1;

        /// <summary>
        /// HttpMessageHandler that tracks concurrent request count and blocks
        /// on a TaskCompletionSource gate so tests can control timing.
        /// </summary>
        private class TrackingHandler : HttpMessageHandler
        {
            private int _currentConcurrent;
            private int _maxConcurrent;
            private int _totalCallCount;
            private readonly TaskCompletionSource<bool> _gate =
                new(TaskCreationOptions.RunContinuationsAsynchronously);
            private readonly object _lock = new();

            /// <summary>
            /// Max concurrent requests observed so far (i.e. max simultaneous
            /// callers that passed the semaphore).
            /// </summary>
            public int MaxConcurrentObserved
            {
                get { lock (_lock) { return _maxConcurrent; } }
            }

            /// <summary>
            /// Current number of requests in-flight (blocked at the gate).
            /// </summary>
            public int CurrentConcurrent
            {
                get { lock (_lock) { return _currentConcurrent; } }
            }

            /// <summary>
            /// Total number of requests that entered SendAsync (passed the semaphore).
            /// </summary>
            public int TotalCallCount
            {
                get { lock (_lock) { return _totalCallCount; } }
            }

            /// <summary>
            /// Release the gate so all blocked requests can proceed.
            /// </summary>
            public void ReleaseGate() => _gate.TrySetResult(true);

            protected override async Task<HttpResponseMessage> SendAsync(
                HttpRequestMessage request, CancellationToken cancellationToken)
            {
                lock (_lock)
                {
                    _totalCallCount++;
                    _currentConcurrent++;
                    if (_currentConcurrent > _maxConcurrent)
                        _maxConcurrent = _currentConcurrent;
                }

                try
                {
                    await _gate.Task.WaitAsync(cancellationToken);
                }
                finally
                {
                    lock (_lock)
                    {
                        _currentConcurrent--;
                    }
                }

                return new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        "{\"choices\":[{\"message\":{\"content\":\"test response\"}}]}")
                };
            }
        }

        /// <summary>
        /// Handler that always returns a 500 error, used to test semaphore
        /// release on exception paths.
        /// </summary>
        private class ErrorHandler : HttpMessageHandler
        {
            public int CallCount;

            protected override Task<HttpResponseMessage> SendAsync(
                HttpRequestMessage request, CancellationToken cancellationToken)
            {
                Interlocked.Increment(ref CallCount);
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.InternalServerError)
                {
                    Content = new StringContent("{\"error\":{\"message\":\"server error\"}}")
                });
            }
        }

        private static OrchestratorOpenAiService CreateService(HttpMessageHandler handler)
        {
            var client = new HttpClient(handler)
            {
                BaseAddress = new Uri("https://test.openai.azure.com/")
            };
            // Inject a dedicated high-quota rate limiter: the process-wide
            // singleton (10 RPM sliding window) would be exhausted by the
            // cumulative test calls, stalling later calls up to 30s at
            // TryAcquireWithWaitAsync and masking the semaphore behavior.
            return new OrchestratorOpenAiService(
                client, "test-key", "azure", "2025-04-01-preview", "gpt-5.2",
                new LlmRateLimitCoordinator(rpmQuota: 10000));
        }

        /// <summary>
        /// Test: (limit+2) concurrent ChatCompletionWithRetry calls — only
        /// `limit` may execute simultaneously; the rest queue on the semaphore.
        /// </summary>
        [Test]
        public async Task Semaphore_LimitsConcurrentCallsToConfiguredLimit()
        {
            var handler = new TrackingHandler();
            var service = CreateService(handler);
            int limit = ExpectedLimit;

            var tasks = new List<Task>();
            for (int i = 0; i < limit + 2; i++)
            {
                tasks.Add(service.ChatCompletionWithRetry(
                    new object[] { new { role = "user", content = "test" } },
                    0.7, 100, CancellationToken.None));
            }

            // Wait for all tasks to reach the semaphore/gate.
            await Task.Delay(1000);

            // Capture BEFORE releasing the gate, then drain — a failed
            // assertion must not leave calls blocked at the gate holding
            // the STATIC semaphore (that polluted subsequent tests).
            int maxObserved = handler.MaxConcurrentObserved;
            int currentInFlight = handler.CurrentConcurrent;
            handler.ReleaseGate();
            await Task.WhenAll(tasks);
            int maxObservedAfterDrain = handler.MaxConcurrentObserved;
            int totalCalls = handler.TotalCallCount;

            maxObserved.Should().Be(limit,
                $"semaphore caps concurrent LLM calls to {limit} (LLM_MAX_CONCURRENCY or default 1)");
            currentInFlight.Should().Be(limit,
                $"{limit} calls passed the semaphore, 2 are queued");
            // After completion, all calls should have executed (limit in-flight + 2 queued)
            maxObservedAfterDrain.Should().Be(limit,
                $"max concurrent never exceeded {limit} even though {limit + 2} calls were made");
            totalCalls.Should().Be(limit + 2, "queued calls executed after slots freed");
        }

        /// <summary>
        /// Test: After all calls complete, the semaphore is fully released
        /// (next call can pass through immediately without waiting).
        /// </summary>
        [Test]
        public async Task Semaphore_FullyReleasedAfterCompletion()
        {
            var handler = new TrackingHandler();
            var service = CreateService(handler);
            int limit = ExpectedLimit;

            var tasks = new List<Task>();
            for (int i = 0; i < limit; i++)
            {
                tasks.Add(service.ChatCompletionWithRetry(
                    new object[] { new { role = "user", content = "test" } },
                    0.7, 100, CancellationToken.None));
            }

            await Task.Delay(500);
            int inFlightWhileGated = handler.CurrentConcurrent;
            handler.ReleaseGate();
            await Task.WhenAll(tasks);

            int currentAfterDrain = handler.CurrentConcurrent;
            int totalAfterDrain = handler.TotalCallCount;

            inFlightWhileGated.Should().Be(limit,
                $"{limit} call(s) passed the semaphore and are blocked at the gate");
            currentAfterDrain.Should().Be(0,
                "all in-flight calls completed, semaphore fully released");
            totalAfterDrain.Should().Be(limit, $"{limit} call(s) passed through");

            // Next call should pass the semaphore immediately (not block).
            // Since the gate is already released, the call completes instantly.
            // We verify via TotalCallCount that the call entered SendAsync.
            var nextTask = service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "next" } },
                0.7, 100, CancellationToken.None);
            await nextTask;

            handler.TotalCallCount.Should().Be(limit + 1,
                "next call passed the semaphore immediately because it was released");
        }

        /// <summary>
        /// Test: Semaphore is released even when LLM call throws (HTTP 500).
        /// After failed calls exhaust retries, the semaphore should be free
        /// for the next caller.
        /// </summary>
        [Test]
        public async Task Semaphore_ReleasedOnException()
        {
            var handler = new ErrorHandler();
            var service = CreateService(handler);

            // First call: will fail after all retries (HTTP 500)
            Func<Task> act = async () => await service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "fail" } },
                0.7, 100, CancellationToken.None);

            await act.Should().ThrowAsync<InvalidOperationException>(
                "LLM call fails after retries on HTTP 500");

            // Semaphore should be released. Next call should proceed immediately.
            handler.CallCount.Should().BeGreaterThan(0, "at least one attempt was made");

            // Second call should also fail but semaphore must not be stuck
            Func<Task> act2 = async () => await service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "fail2" } },
                0.7, 100, CancellationToken.None);

            await act2.Should().ThrowAsync<InvalidOperationException>(
                "second call also fails but semaphore was released by first call's finally block");
        }

        /// <summary>
        /// Test: Semaphore is released when CancellationToken is cancelled.
        /// </summary>
        [Test]
        public async Task Semaphore_ReleasedOnCancellation()
        {
            var handler = new TrackingHandler();
            var service = CreateService(handler);

            using var cts = new CancellationTokenSource();
            var task = service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "test" } },
                0.7, 100, cts.Token);

            await Task.Delay(300);
            int inFlightAtGate = handler.CurrentConcurrent;

            // Cancel the call
            cts.Cancel();

            // Should throw OperationCanceledException
            Func<Task> act = async () => await task;
            await act.Should().ThrowAsync<OperationCanceledException>();

            // Give a moment for finally block to release semaphore
            await Task.Delay(200);

            // Semaphore should be released. Next call should start immediately.
            var nextTask = service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "next" } },
                0.7, 100, CancellationToken.None);
            await Task.Delay(200);
            int nextInFlight = handler.CurrentConcurrent;

            // Drain in finally-equivalent: release gate so nothing leaks
            handler.ReleaseGate();
            await nextTask;

            inFlightAtGate.Should().Be(1, "call is blocked at the gate");
            nextInFlight.Should().Be(1,
                "next call started because semaphore was released after cancellation");
        }

        /// <summary>
        /// Test: ChatCompletionRawAsync (Function Calling path) is also throttled
        /// by the same semaphore.
        /// </summary>
        [Test]
        public async Task Semaphore_RawCallAlsoThrottled()
        {
            var handler = new TrackingHandler();
            var service = CreateService(handler);
            int limit = ExpectedLimit;

            // Start `limit` ChatCompletionWithRetry calls (fill the semaphore)
            var retryTasks = new List<Task>();
            for (int i = 0; i < limit; i++)
            {
                retryTasks.Add(service.ChatCompletionWithRetry(
                    new object[] { new { role = "user", content = "test" } },
                    0.7, 100, CancellationToken.None));
            }

            await Task.Delay(500);
            int inFlightWithRetryOnly = handler.CurrentConcurrent;

            // Now start a Raw call - it should be queued (not executing)
            var rawTask = service.ChatCompletionRawAsync(
                new { messages = new object[] { new { role = "user", content = "raw" } } },
                CancellationToken.None);

            await Task.Delay(500);
            int inFlightAfterRawQueued = handler.CurrentConcurrent;

            // Release gate: all tasks complete because the gate is one-shot
            // (once released, all waiters proceed).
            handler.ReleaseGate();
            await Task.WhenAll(retryTasks);
            await rawTask;

            int maxObserved = handler.MaxConcurrentObserved;

            inFlightWithRetryOnly.Should().Be(limit,
                $"semaphore is full with {limit} retry call(s)");
            inFlightAfterRawQueued.Should().Be(limit,
                "Raw call is queued; in-flight count unchanged");
            maxObserved.Should().Be(limit,
                "Raw call did not exceed the semaphore limit");
        }

        /// <summary>
        /// Test: When the semaphore is at capacity, a further call waits. When
        /// an in-flight call completes, the queued call proceeds.
        /// This verifies the queueing behavior (not just rejection).
        /// </summary>
        [Test]
        public async Task Semaphore_QueuesCallUntilSlotFrees()
        {
            var handler = new TrackingHandler();
            var service = CreateService(handler);
            int limit = ExpectedLimit;

            // Start `limit` calls (fill semaphore)
            var firstBatch = new List<Task>();
            for (int i = 0; i < limit; i++)
            {
                firstBatch.Add(service.ChatCompletionWithRetry(
                    new object[] { new { role = "user", content = $"batch1-{i}" } },
                    0.7, 100, CancellationToken.None));
            }

            await Task.Delay(300);
            int firstBatchInFlight = handler.CurrentConcurrent;

            // Start one more call - should be queued
            var queuedCall = service.ChatCompletionWithRetry(
                new object[] { new { role = "user", content = "queued" } },
                0.7, 100, CancellationToken.None);

            await Task.Delay(300);
            int afterQueuedInFlight = handler.CurrentConcurrent;

            // Release gate: first batch completes, queued call starts
            handler.ReleaseGate();
            await Task.WhenAll(firstBatch);

            // Queued call should now be in-flight (gate already released)
            await Task.Delay(200);
            int maxObserved = handler.MaxConcurrentObserved;

            await queuedCall;
            int finalInFlight = handler.CurrentConcurrent;

            firstBatchInFlight.Should().Be(limit, "first batch filled the semaphore");
            afterQueuedInFlight.Should().Be(limit,
                "extra call is queued; still only limit in-flight");
            maxObserved.Should().Be(limit,
                "queued call started but did not increase max beyond the limit");
            finalInFlight.Should().Be(0, "all calls completed");
        }
    }
}
