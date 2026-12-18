using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Sliding-window token bucket rate limiter for LLM API calls.
    /// Keyed by deployment name. When the quota for the current window is
    /// exhausted, TryAcquire returns false and the caller should defer the case
    /// to the next AutoJob tick.
    ///
    /// P6 (AutoJob Concurrency + Rate Limit Coordinator):
    ///   Raised AutoJob per-project concurrency from 1 to 2. The coordinator
    ///   staggers LLM calls to stay under the gpt-5.2 RPM quota. When quota is
    ///   exhausted, the case is deferred (RunStatus=Deferred) and retried on the
    ///   next AutoJob tick.
    /// </summary>
    public class LlmRateLimitCoordinator
    {
        // Default RPM quota for gpt-5.2 reasoning model (conservative).
        // Azure reasoning models often have lower RPM than chat models.
        // P-Fix-429-PerCall: lowered from 30 to 10 after observing 429 errors
        // with only 8-10 calls/min (runGuid=85093b9f/8a618596 batch run 2026-08-10).
        // Override via LLM_RPM_QUOTA env var if the deployment has a higher quota.
        private static readonly int DEFAULT_RPM_QUOTA =
            int.TryParse(Environment.GetEnvironmentVariable("LLM_RPM_QUOTA"), out var envQuota) && envQuota > 0
                ? envQuota
                : 10;

        // Sliding window in seconds (60s = 1 minute)
        private const int DEFAULT_WINDOW_SECONDS = 60;

        // Per-deployment list of timestamps (when LLM calls were made)
        private readonly ConcurrentDictionary<string, List<DateTime>> _callTimestamps
            = new ConcurrentDictionary<string, List<DateTime>>();

        private readonly int _rpmQuota;
        private readonly int _windowSeconds;
        private readonly Func<DateTime> _timeProvider;
        private readonly object _lock = new object();

        /// <summary>
        /// Singleton instance for shared access without DI.
        /// Uses RPM quota from LLM_RPM_QUOTA env var (default 10) and 60s sliding window.
        /// Mirrors the BuiltinVariableManager.Instance pattern.
        ///
        /// P-Fix-429-PerCall: the singleton is now consumed at per-LLM-call level
        /// by OrchestratorOpenAiService (not just per-case-launch by AutoJob).
        /// This ensures the sliding-window quota is shared across all in-flight
        /// LLM calls, preventing 429 errors when multiple cases run in parallel.
        /// </summary>
        public static readonly LlmRateLimitCoordinator Instance = new LlmRateLimitCoordinator();

        /// <summary>
        /// Public constructor with optional RPM quota override.
        /// Pass 0 or negative to use the env-var/default quota.
        /// Used by the singleton initializer and production callers.
        /// </summary>
        public LlmRateLimitCoordinator(int rpmQuota = 0)
            : this(rpmQuota, DEFAULT_WINDOW_SECONDS, null)
        {
        }

        /// <summary>
        /// Internal constructor for unit testing: allows injecting a time
        /// provider and a configurable window size so the sliding-window
        /// refill can be tested without waiting 60 seconds.
        /// </summary>
        /// <param name="rpmQuota">Max calls allowed per window (0 = use default)</param>
        /// <param name="windowSeconds">Sliding window size in seconds</param>
        /// <param name="timeProvider">Func returning current UTC time (injectable for tests)</param>
        internal LlmRateLimitCoordinator(int rpmQuota, int windowSeconds, Func<DateTime> timeProvider)
        {
            _rpmQuota = rpmQuota > 0 ? rpmQuota : DEFAULT_RPM_QUOTA;
            _windowSeconds = windowSeconds > 0 ? windowSeconds : DEFAULT_WINDOW_SECONDS;
            _timeProvider = timeProvider ?? (() => DateTime.UtcNow);
        }

        /// <summary>
        /// Try to acquire a rate limit slot for the given deployment.
        /// Returns true if a slot is available (and records the call timestamp).
        /// Returns false if the quota is exhausted (caller should defer).
        /// </summary>
        public bool TryAcquire(string deploymentName)
        {
            if (string.IsNullOrEmpty(deploymentName))
                deploymentName = "default";

            lock (_lock)
            {
                var now = _timeProvider();
                var cutoff = now.AddSeconds(-_windowSeconds);

                var timestamps = _callTimestamps.GetOrAdd(deploymentName, _ => new List<DateTime>());

                // Remove timestamps outside the sliding window
                timestamps.RemoveAll(t => t < cutoff);

                if (timestamps.Count >= _rpmQuota)
                {
                    LogHelper.Warn(
                        $"[LlmRateLimit] Quota exhausted for deployment '{deploymentName}': " +
                        $"{timestamps.Count}/{_rpmQuota} calls in last {_windowSeconds}s");
                    return false;
                }

                timestamps.Add(now);
                return true;
            }
        }

        /// <summary>
        /// Get remaining calls in the current window for the given deployment.
        /// </summary>
        public int GetRemainingQuota(string deploymentName)
        {
            if (string.IsNullOrEmpty(deploymentName))
                deploymentName = "default";

            lock (_lock)
            {
                var now = _timeProvider();
                var cutoff = now.AddSeconds(-_windowSeconds);

                var timestamps = _callTimestamps.GetOrAdd(deploymentName, _ => new List<DateTime>());
                timestamps.RemoveAll(t => t < cutoff);

                return Math.Max(0, _rpmQuota - timestamps.Count);
            }
        }

        /// <summary>
        /// Release a previously acquired slot (e.g., if the LLM call was not
        /// actually made). This removes the most recent timestamp for the
        /// deployment, restoring one slot of quota.
        /// </summary>
        public void Release(string deploymentName)
        {
            if (string.IsNullOrEmpty(deploymentName))
                deploymentName = "default";

            lock (_lock)
            {
                if (_callTimestamps.TryGetValue(deploymentName, out var timestamps) && timestamps.Count > 0)
                {
                    timestamps.RemoveAt(timestamps.Count - 1);
                }
            }
        }

        /// <summary>
        /// P-Fix-429-PerCall: Try to acquire a rate limit slot, waiting up to
        /// maxWaitSeconds for a slot to become available.
        ///
        /// Used by OrchestratorOpenAiService before each LLM HTTP call to ensure
        /// the sliding-window RPM quota is respected at the per-call level (not
        /// just per-case-launch). When the quota is exhausted, this method polls
        /// every 1s until a slot frees up (old timestamps expire out of the window)
        /// or the max wait time is exceeded.
        ///
        /// Returns true if a slot was acquired (and the timestamp is recorded).
        /// Returns false if the wait timed out before a slot became available —
        /// the caller should defer the LLM call (throw to trigger retry/defer).
        /// </summary>
        /// <param name="deploymentName">Deployment name (rate limit bucket key)</param>
        /// <param name="maxWaitSeconds">Max wait time in seconds (default 30s)</param>
        /// <param name="cancellationToken">Cancellation token (step timeout)</param>
        /// <returns>True if slot acquired, false if timed out</returns>
        public async Task<bool> TryAcquireWithWaitAsync(
            string deploymentName,
            int maxWaitSeconds = 30,
            CancellationToken cancellationToken = default)
        {
            if (string.IsNullOrEmpty(deploymentName))
                deploymentName = "default";

            var deadline = DateTime.UtcNow.AddSeconds(maxWaitSeconds);
            int pollCount = 0;

            while (!cancellationToken.IsCancellationRequested)
            {
                if (TryAcquire(deploymentName))
                {
                    if (pollCount > 0)
                    {
                        LogHelper.Info(
                            $"[LlmRateLimit] Acquired slot for '{deploymentName}' after {pollCount} poll(s) " +
                            $"(quota was exhausted, waited for timestamps to expire)");
                    }
                    return true;
                }

                if (DateTime.UtcNow >= deadline)
                {
                    LogHelper.Warn(
                        $"[LlmRateLimit] Timed out waiting for slot for '{deploymentName}' " +
                        $"after {maxWaitSeconds}s (quota still exhausted, {GetRemainingQuota(deploymentName)}/{_rpmQuota} remaining)");
                    return false;
                }

                pollCount++;
                try
                {
                    await Task.Delay(1000, cancellationToken);
                }
                catch (OperationCanceledException)
                {
                    return false;
                }
            }

            return false;
        }
    }
}
