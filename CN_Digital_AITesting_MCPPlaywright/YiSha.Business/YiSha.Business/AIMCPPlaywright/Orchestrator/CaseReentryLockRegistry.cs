using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
    ///
    /// Shared static registry that prevents concurrent execution of the same case
    /// (testCaseId + environmentId + suiteId). Both AutoJob (PostTestCaseToAIAgentJob)
    /// and Orchestrator (CaseExecutionOrchestrator) call into this registry.
    ///
    /// Why this lives in YiSha.Business (not YiSha.Business.AutoJob):
    ///   YiSha.Business.AutoJob references YiSha.Business, but NOT vice versa.
    ///   CaseExecutionOrchestrator is in YiSha.Business and cannot call methods in
    ///   YiSha.Business.AutoJob (circular dependency). Placing the registry here lets
    ///   both assemblies share the same ConcurrentDictionary instance.
    ///
    /// Lock lifecycle:
    ///   - Acquired at ExecuteCaseAsync entry (before Phase 1)
    ///   - Released in ExecuteCaseAsync finally block (covers success/failure/exception)
    ///   - 10-minute stale timeout: if Orchestrator crashes without releasing,
    ///     the lock auto-expires and AutoJob can re-dispatch
    /// </summary>
    public static class CaseReentryLockRegistry
    {
        /* Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
         * Prevents AutoJob from dispatching the same case (testCaseId + environmentId + suiteId)
         * twice concurrently. Lock has 10-minute stale timeout — if Orchestrator crashed
         * without releasing, the lock auto-expires and AutoJob can re-dispatch.
         *
         * Key format: $"tc{testCaseId}_env{environmentId}_suite{suiteId}"
         * Value: DateTime when lock was acquired (UTC) */
        internal static readonly ConcurrentDictionary<string, DateTime> _activeRunLocks
            = new ConcurrentDictionary<string, DateTime>();

        /* P-Fix-SmoothBatchRun: Side index testCaseId → projectId for per-project
         * concurrency counting. Updated atomically with _activeRunLocks in
         * TryAcquireRunLock / ReleaseRunLock so GetActiveRunCount(projectId) can
         * filter without parsing key strings. */
        private static readonly ConcurrentDictionary<long, long> _testCaseProjectIndex
            = new ConcurrentDictionary<long, long>();

        /// <summary>
        /// 10-minute stale timeout. Single LLM step + verify takes ~60s;
        /// 9 steps ~9 min; 1 min margin. Exceeding 10 min = truly stuck.
        /// </summary>
        public const double RunLockStaleMinutes = 10.0;

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
        /// Try to acquire a run lock for the (testCaseId, environmentId, suiteId) triple.
        /// Returns true if acquired (or stale lock was force-removed). Returns false if
        /// another active lock exists (case is currently being executed by another path).
        /// </summary>
        public static bool TryAcquireRunLock(long testCaseId, long environmentId, long suiteId, long projectId = 0)
        {
            string key = $"tc{testCaseId}_env{environmentId}_suite{suiteId}";
            DateTime now = DateTime.Now;

            if (_activeRunLocks.TryGetValue(key, out DateTime acquiredTime))
            {
                if ((now - acquiredTime).TotalMinutes < RunLockStaleMinutes)
                {
                    LogHelper.Info(
                        $"[Orchestrator] TestCaseId={testCaseId} has active run lock " +
                        $"(acquired {(now - acquiredTime).TotalSeconds:F0}s ago), will not re-acquire");
                    return false;
                }

                LogHelper.Warn(
                    $"[Orchestrator] TestCaseId={testCaseId} stale lock removed " +
                    $"({RunLockStaleMinutes}min timeout, was acquired {(now - acquiredTime).TotalMinutes:F1}min ago)");
                _activeRunLocks.TryRemove(key, out _);
                _testCaseProjectIndex.TryRemove(testCaseId, out _);
            }

            // TryAdd returns false if another thread inserted between our check and add —
            // that's fine, it means another path just acquired it; we'll skip this one.
            bool acquired = _activeRunLocks.TryAdd(key, now);
            if (acquired)
            {
                // P-Fix-SmoothBatchRun: maintain side index for per-project counting
                if (projectId > 0)
                {
                    _testCaseProjectIndex[testCaseId] = projectId;
                }
                LogHelper.Info(
                    $"[Orchestrator] TestCaseId={testCaseId} run lock acquired (explicit, projectId={projectId})");
            }
            return acquired;
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
        /// Release the run lock for the (testCaseId, environmentId, suiteId) triple.
        /// Called by Orchestrator in ExecuteCaseAsync finally block.
        /// </summary>
        public static void ReleaseRunLock(long testCaseId, long environmentId, long suiteId)
        {
            string key = $"tc{testCaseId}_env{environmentId}_suite{suiteId}";
            if (_activeRunLocks.TryRemove(key, out DateTime acquiredTime))
            {
                _testCaseProjectIndex.TryRemove(testCaseId, out _);
                LogHelper.Info(
                    $"[Orchestrator] TestCaseId={testCaseId} run lock released " +
                    $"(held for {(DateTime.Now - acquiredTime).TotalSeconds:F0}s)");
            }
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
        /// Peek (non-acquiring) check used by AutoJob dispatch as a belt-and-suspenders
        /// guard before dispatching a case. Returns true if a fresh (non-stale) lock
        /// exists for this triple.
        ///
        /// This does NOT acquire the lock — the real acquire happens in
        /// CaseExecutionOrchestrator.ExecuteCaseAsync. AutoJob uses this peek to avoid
        /// wasting time dispatching a case that is already running.
        /// </summary>
        public static bool HasActiveRunLock(long testCaseId, long environmentId, long suiteId)
        {
            string key = $"tc{testCaseId}_env{environmentId}_suite{suiteId}";
            if (_activeRunLocks.TryGetValue(key, out DateTime acquiredTime))
            {
                return (DateTime.Now - acquiredTime).TotalMinutes < RunLockStaleMinutes;
            }
            return false;
        }

        /// <summary>
        /// P-Fix-SmoothBatchRun: Authoritative active concurrency count source.
        ///
        /// Returns the number of fresh (non-stale) run locks currently held in this process.
        /// This is the SINGLE SOURCE OF TRUTH for "how many cases are actually running right now".
        ///
        /// Why memory-locks beat DB queries for concurrency decisions:
        ///   1. DB queries (TestCaseCurrentRunning + RunHistory.Running) suffer from race conditions:
        ///      AutoJob tick sees 5 ghost records, 3 seconds later ClosedLoop deletes them —
        ///      but AutoJob has already blocked scheduling based on stale count.
        ///   2. Memory locks are updated synchronously by CaseExecutionOrchestrator.ExecuteCaseAsync
        ///      (acquire on entry, release in finally) — no race window.
        ///   3. Stale locks (>10min) are auto-evicted here, so dead Orchestrator processes
        ///      don't permanently occupy slots.
        ///
        /// Used by:
        ///   - PostTestCaseToAIAgentJob.PostTestCaseToAI (AutoJob concurrency check)
        ///   - TestCaseController.GetActiveRunningCountAsync (DirectRun concurrency check)
        ///
        /// DB queries (TestCaseCurrentRunning / RunHistory.Running) are still used for:
        ///   - Cleanup (CleanupZombieCasesAsync / CleanGhostRunningAsync)
        ///   - Diagnostics (logging)
        /// But NOT for concurrency limit enforcement.
        /// </summary>
        /// <param name="projectId">Optional filter — if set, only counts locks for cases in this project.
        /// Pass null to count all projects (used by AutoJob for per-project scheduling).</param>
        /// <returns>Number of fresh (non-stale) active run locks</returns>
        public static int GetActiveRunCount(long? projectId = null)
        {
            var now = DateTime.Now;
            int count = 0;
            foreach (var kvp in _activeRunLocks)
            {
                // Skip stale locks (auto-expire)
                if ((now - kvp.Value).TotalMinutes >= RunLockStaleMinutes)
                    continue;

                // P-Fix-SmoothBatchRun: filter by projectId if specified.
                // Parse testCaseId from key ("tc{id}_env{...}_suite{...}") then look up _testCaseProjectIndex.
                if (projectId.HasValue && projectId.Value > 0)
                {
                    // Key format: "tc{testCaseId}_env{envId}_suite{suiteId}"
                    // Extract testCaseId by parsing the prefix until first "_env"
                    string key = kvp.Key;
                    if (key.StartsWith("tc"))
                    {
                        int envIdx = key.IndexOf("_env");
                        if (envIdx > 2)
                        {
                            string tcIdStr = key.Substring(2, envIdx - 2);
                            if (long.TryParse(tcIdStr, out long tcId))
                            {
                                if (_testCaseProjectIndex.TryGetValue(tcId, out long lockProjectId))
                                {
                                    if (lockProjectId == projectId.Value)
                                        count++;
                                }
                                // If testCaseId not in index (legacy lock without projectId),
                                // don't count — we can't verify it belongs to this project.
                            }
                        }
                    }
                    continue;
                }

                count++;
            }
            return count;
        }

        /// <summary>
        /// P-Fix-SmoothBatchRun: Debug snapshot of all active run locks.
        /// Returns a list of (key, acquiredTime) for diagnostic logging.
        /// Used by AutoJob to print which cases are currently holding locks.
        /// </summary>
        public static List<(string Key, DateTime AcquiredTime)> SnapshotActiveLocks()
        {
            return _activeRunLocks
                .Where(kvp => (DateTime.Now - kvp.Value).TotalMinutes < RunLockStaleMinutes)
                .Select(kvp => (kvp.Key, kvp.Value))
                .ToList();
        }
    }
}
