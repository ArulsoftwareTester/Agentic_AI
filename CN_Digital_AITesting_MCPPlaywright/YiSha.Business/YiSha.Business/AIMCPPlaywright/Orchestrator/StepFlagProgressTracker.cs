using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// CaseSlotState — tracks the phase of a Running case for intent-aware scheduling.
    /// - Holding: case is in login/navigation phase (browser-intensive, holds a Holding slot)
    /// - Released: case passed all Login+Navigate steps (slot available for next case)
    /// - Finishing: case is in final teardown (set by EndRunAsync, NOT by step classification)
    /// </summary>
    public enum CaseSlotState
    {
        Holding = 0,
        Released = 1,
        Finishing = 2
    }

    /// <summary>
    /// Intent-Aware Concurrent Scheduling (spec: intent-aware-concurrent-scheduling/spec.md):
    /// In-memory registry tracking each Running case's slot state + flag progress.
    /// Updated by OrchestratorStepExecutor after each step completes.
    /// Queried by PostTestCaseToAIAgentJob for two-tier concurrency check:
    ///   Tier 1: holdingCount &lt; MaxHoldingSlots
    ///   Tier 2: (holdingCount + releasedCount) &lt; MaxConcurrentSlots
    ///
    /// Thread-safe via ConcurrentDictionary (same pattern as CaseReentryLockRegistry).
    /// Key: $"{testCaseId}_{environmentId}_{suiteId}"
    /// 10-minute stale entry cleanup matches lock timeout.
    /// </summary>
    public static class StepFlagProgressTracker
    {
        /// <summary>
        /// 10-minute stale timeout — matches CaseReentryLockRegistry.RunLockStaleMinutes.
        /// Entries older than this are considered orphaned (Orchestrator crashed without
        /// calling ReleaseCase) and are evicted by CleanupStaleEntries.
        /// </summary>
        public static readonly TimeSpan DefaultStaleAge = TimeSpan.FromMinutes(10.0);

        /// <summary>
        /// In-memory registry of slot state per Running case.
        /// Key format: $"{testCaseId}_{environmentId}_{suiteId}" (matches the task spec).
        /// Value: SlotEntry (mutable, guarded by SlotEntry.Sync lock during mutations).
        /// </summary>
        private static readonly ConcurrentDictionary<string, SlotEntry> _entries
            = new ConcurrentDictionary<string, SlotEntry>();

        /// <summary>
        /// Build the registry key. Matches the format documented in the spec:
        ///   "{testCaseId}_{environmentId}_{suiteId}"
        /// </summary>
        private static string BuildKey(long testCaseId, long environmentId, long suiteId)
        {
            return $"{testCaseId}_{environmentId}_{suiteId}";
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — RegisterCase.
        /// Called by the orchestrator when a case transitions NoStart → Running.
        /// Initializes the slot entry in Holding state with the full set of
        /// Login+Navigate step numbers that must complete before the slot releases.
        ///
        /// AddOrUpdate ensures that if a stale entry from a previous run still exists
        /// for the same triple, it is replaced with a fresh Holding entry.
        /// </summary>
        public static void RegisterCase(
            long testCaseId,
            long environmentId,
            long suiteId,
            long projectId,
            int totalSteps,
            IEnumerable<int> loginNavigateStepNos)
        {
            string key = BuildKey(testCaseId, environmentId, suiteId);
            var entry = new SlotEntry
            {
                TestCaseId = testCaseId,
                ProjectId = projectId,
                State = CaseSlotState.Holding,
                TotalSteps = totalSteps,
                LoginNavigateStepNos = new HashSet<int>(loginNavigateStepNos ?? Enumerable.Empty<int>()),
                CompletedLoginNavigateStepNos = new HashSet<int>(),
                LastCompletedStepNo = 0,
                LastUpdateUtc = DateTime.UtcNow
            };

            _entries[key] = entry;

            LogHelper.Info(
                $"[FlagTracker] TestCaseId={testCaseId} registered " +
                $"(projectId={projectId}, totalSteps={totalSteps}, " +
                $"loginNavigateStepCount={entry.LoginNavigateStepNos.Count}, state=Holding)");
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — UpdateStepCompleted.
        /// Called by OrchestratorStepExecutor after each step completes successfully.
        ///
        /// Updates LastCompletedStepNo and, when flag is Login or Navigate, records the
        /// step in CompletedLoginNavigateStepNos. When ALL LoginNavigateStepNos are
        /// completed AND the slot is still Holding, transitions the slot to Released.
        ///
        /// Returns true if the entry was found and updated; false if no entry exists
        /// for the triple (case was never registered, or already released/cleaned up).
        /// </summary>
        public static bool UpdateStepCompleted(
            long testCaseId,
            long environmentId,
            long suiteId,
            int stepNo,
            StepFlag flag)
        {
            string key = BuildKey(testCaseId, environmentId, suiteId);
            if (!_entries.TryGetValue(key, out SlotEntry entry))
                return false;

            lock (entry.Sync)
            {
                entry.LastCompletedStepNo = stepNo;
                entry.LastUpdateUtc = DateTime.UtcNow;

                if (flag == StepFlag.Login || flag == StepFlag.Navigate)
                {
                    entry.CompletedLoginNavigateStepNos.Add(stepNo);
                }

                // Holding → Released: all Login+Navigate steps done AND still Holding.
                // (Guarded by state check so we don't re-log the transition if already Released.)
                if (entry.State == CaseSlotState.Holding &&
                    entry.LoginNavigateStepNos.Count > 0 &&
                    entry.LoginNavigateStepNos.All(n => entry.CompletedLoginNavigateStepNos.Contains(n)))
                {
                    entry.State = CaseSlotState.Released;
                    LogHelper.Info(
                        $"[FlagTracker] TestCaseId={testCaseId} transitioned Holding → Released at step {stepNo}");
                }
            }

            return true;
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — MarkFinishing.
        /// Called by CaseExecutionOrchestrator.EndRunAsync (the ONLY place Finishing
        /// state is set — never by step-level classification).
        ///
        /// Transitions the slot to Finishing regardless of current state (Holding or
        /// Released). This signals the scheduler that the case is in teardown and its
        /// slot will be freed imminently by ReleaseCase.
        /// </summary>
        public static void MarkFinishing(long testCaseId, long environmentId, long suiteId)
        {
            string key = BuildKey(testCaseId, environmentId, suiteId);
            if (_entries.TryGetValue(key, out SlotEntry entry))
            {
                lock (entry.Sync)
                {
                    if (entry.State != CaseSlotState.Finishing)
                    {
                        entry.State = CaseSlotState.Finishing;
                        entry.LastUpdateUtc = DateTime.UtcNow;
                        LogHelper.Info(
                            $"[FlagTracker] TestCaseId={testCaseId} transitioned to Finishing");
                    }
                }
            }
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — ReleaseCase.
        /// Called when a case transitions Running → Finished (success or failure).
        /// Removes the entry entirely, freeing the slot for the next case.
        ///
        /// Returns true if an entry was removed; false if no entry existed.
        /// </summary>
        public static bool ReleaseCase(long testCaseId, long environmentId, long suiteId)
        {
            string key = BuildKey(testCaseId, environmentId, suiteId);
            bool removed = _entries.TryRemove(key, out SlotEntry entry);
            if (removed)
            {
                LogHelper.Info(
                    $"[FlagTracker] TestCaseId={testCaseId} released " +
                    $"(state={entry.State}, lastStep={entry.LastCompletedStepNo})");
            }
            return removed;
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — Tier 1 concurrency check.
        /// Returns the number of cases in the Holding state for the given project.
        /// Holding = case is in login/navigation phase, browser-intensive, holds a Holding slot.
        /// </summary>
        public static int GetHoldingCount(long projectId)
        {
            int count = 0;
            foreach (var kvp in _entries)
            {
                var entry = kvp.Value;
                lock (entry.Sync)
                {
                    if (entry.ProjectId == projectId && entry.State == CaseSlotState.Holding)
                        count++;
                }
            }
            return count;
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — Tier 2 concurrency check.
        /// Returns the number of cases in the Released state for the given project.
        /// Released = case passed all Login+Navigate steps, slot available for next case.
        /// </summary>
        public static int GetReleasedCount(long projectId)
        {
            int count = 0;
            foreach (var kvp in _entries)
            {
                var entry = kvp.Value;
                lock (entry.Sync)
                {
                    if (entry.ProjectId == projectId && entry.State == CaseSlotState.Released)
                        count++;
                }
            }
            return count;
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — Total active count.
        /// Returns the number of cases in any active state (Holding, Released, or Finishing)
        /// for the given project. This is the total in-flight count for diagnostics.
        /// </summary>
        public static int GetTotalActiveCount(long projectId)
        {
            int count = 0;
            foreach (var kvp in _entries)
            {
                var entry = kvp.Value;
                lock (entry.Sync)
                {
                    if (entry.ProjectId == projectId &&
                        (entry.State == CaseSlotState.Holding ||
                         entry.State == CaseSlotState.Released ||
                         entry.State == CaseSlotState.Finishing))
                    {
                        count++;
                    }
                }
            }
            return count;
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — CleanupStaleEntries.
        /// Garbage-collects orphaned entries whose LastUpdateUtc is older than maxAge.
        /// Default maxAge = 10 minutes (matches CaseReentryLockRegistry.RunLockStaleMinutes).
        ///
        /// Called periodically (e.g., by the AutoJob tick) to evict entries left behind
        /// when the Orchestrator crashes without calling ReleaseCase.
        ///
        /// Returns the number of entries removed.
        /// </summary>
        public static int CleanupStaleEntries(TimeSpan? maxAge = null)
        {
            TimeSpan age = maxAge ?? DefaultStaleAge;
            DateTime cutoff = DateTime.UtcNow - age;
            int removed = 0;

            // Snapshot keys to avoid mutating the dictionary during enumeration.
            var keys = _entries.Keys.ToList();
            foreach (string key in keys)
            {
                if (_entries.TryGetValue(key, out SlotEntry entry))
                {
                    bool isStale;
                    lock (entry.Sync)
                    {
                        isStale = entry.LastUpdateUtc < cutoff;
                    }

                    if (isStale && _entries.TryRemove(key, out _))
                    {
                        removed++;
                    }
                }
            }

            if (removed > 0)
            {
                LogHelper.Info(
                    $"[FlagTracker] CleanupStaleEntries removed {removed} stale entries " +
                    $"(maxAge={age.TotalMinutes:F1}min)");
            }

            return removed;
        }

        /// <summary>
        /// Spec: intent-aware-concurrent-scheduling Task 2 — GetEntry (testing helper).
        /// Returns the SlotEntry for the given triple, or null if not registered.
        /// Exposed for unit tests to verify state transitions.
        /// </summary>
        internal static SlotEntry GetEntry(long testCaseId, long environmentId, long suiteId)
        {
            string key = BuildKey(testCaseId, environmentId, suiteId);
            _entries.TryGetValue(key, out SlotEntry entry);
            return entry;
        }

        /// <summary>
        /// Per-case slot state. Mutable — all mutations are guarded by Sync lock.
        /// Internal so the test assembly (via InternalsVisibleTo) can read fields.
        /// </summary>
        internal sealed class SlotEntry
        {
            public CaseSlotState State;
            public int TotalSteps;
            public HashSet<int> LoginNavigateStepNos;
            public HashSet<int> CompletedLoginNavigateStepNos;
            public int LastCompletedStepNo;
            public DateTime LastUpdateUtc;
            public long TestCaseId;
            public long ProjectId;

            /// <summary>
            /// Lock object guarding all field mutations on this entry.
            /// ConcurrentDictionary protects the registry structure; this lock
            /// protects the mutable fields inside a single SlotEntry.
            /// </summary>
            public readonly object Sync = new object();
        }
    }
}
